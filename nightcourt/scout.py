"""Scout: broad sampling of the whole suite.

Scout is the only role that runs the full suite. It reruns the suite N times
with different seeds and collection orders, records every run, and produces the
per-test table that everything downstream depends on.

A candidate is a test that is neither consistently passing nor consistently
failing across those samples. Tests that fail every single time are reported
separately as "consistently failing": that is a broken build, not flakiness, and
fixing it is a different job.
"""

from __future__ import annotations

from .config import Config
from .models import KIND_SCOUT_SAMPLE, RunResult
from .parser import summarise_outcomes
from .record import record_run


class Scout:
    def __init__(self, runner, store, logger, config: Config):
        self.runner = runner
        self.store = store
        self.log = logger
        self.config = config

    # ------------------------------------------------------------------ queue
    def enqueue_samples(self, job_id: str) -> int:
        n = int(self.config.raw["sample_runs"])
        seeds = self.config.raw["seed_variants"]
        added = 0
        for i in range(1, n + 1):
            seed = seeds[(i - 1) % len(seeds)]
            order = "random" if i > 1 else "as-is"
            if self.store.enqueue(
                job_id,
                KIND_SCOUT_SAMPLE,
                dedupe_key=f"scout-sample-{i}",
                payload={"run_number": i, "seed": seed, "order_mode": order},
            ):
                added += 1
        self.log.info(
            "scout.enqueue", phase="scout", outcome="ok",
            detail={"queued": added, "sample_runs": n, "seeds": seeds},
        )
        return added

    # ------------------------------------------------------------------ work
    def handle(self, job_id: str, item: dict) -> dict:
        payload = item.get("payload_json")
        import json

        payload = json.loads(payload or "{}")
        run_number = payload.get("run_number")
        seed = payload.get("seed")
        order = payload.get("order_mode") or "as-is"

        self.log.info(
            "scout.run.start", phase="scout", item_id=item["id"], outcome="started",
            detail={"run_number": run_number, "seed": seed, "order_mode": order},
        )
        result: RunResult = self.runner.run(seed=seed, order_mode=order, run_number=run_number)
        run_id = record_run(self.store, job_id, item["id"], result, run_number=run_number)

        summary = {
            "run_id": run_id,
            "run_number": run_number,
            "seed": seed,
            "order_mode": order,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "collected": result.collected,
            "pass_count": len(result.passed),
            "failure_count": len(result.failed),
            "duration_s": round(result.duration_s, 3),
            "failures": [o.test_id for o in result.failed],
        }
        self.log.info(
            "scout.run.finish", phase="scout", item_id=item["id"],
            outcome="timed_out" if result.timed_out else ("failures" if result.failed else "clean"),
            detail=summary,
        )
        if result.timed_out:
            raise RuntimeError(
                f"whole-suite run exceeded {self.config.raw['whole_run_timeout_s']}s "
                f"(run_id={run_id})"
            )
        return summary

    # ------------------------------------------------------------- aggregation
    def suite_runs(self, job_id: str) -> list[dict]:
        runs: list[dict] = []
        for item in self.store.items(job_id, kind=KIND_SCOUT_SAMPLE, status="done"):
            runs.extend(self.store.runs(job_id, item_id=item["id"]))
        return runs

    def aggregate(self, job_id: str) -> dict[str, dict]:
        runs = self.suite_runs(job_id)
        all_outcomes = []
        for run in runs:
            from .models import TestOutcome

            for raw in run["outcomes"]:
                all_outcomes.append(TestOutcome.from_dict(raw))
        return summarise_outcomes(all_outcomes)

    def candidates(self, job_id: str) -> tuple[list[dict], list[dict]]:
        """Return (candidates, consistently_failing) from the sample runs."""
        table = self.aggregate(job_id)
        candidates = []
        always_failing = []
        for test_id, row in sorted(table.items()):
            if row["runs"] < 2:
                continue
            fails = row["failed"] + row["error"]
            if fails == 0:
                continue
            if fails == row["runs"]:
                always_failing.append({"test_id": test_id, **row})
            else:
                candidates.append({"test_id": test_id, **row})
        return candidates, always_failing

    def enqueue_judge_items(self, job_id: str) -> int:
        candidates, always_failing = self.candidates(job_id)
        added = 0
        for cand in candidates:
            if self.store.enqueue(
                job_id,
                "judge_probe",
                dedupe_key=f"judge-{cand['test_id']}",
                test_id=cand["test_id"],
                payload={"samples": {k: v for k, v in cand.items() if k != "failure_samples"}},
            ):
                added += 1
        self.log.info(
            "scout.classify.queue", phase="scout", outcome="ok",
            detail={
                "candidates": [c["test_id"] for c in candidates],
                "consistently_failing": [c["test_id"] for c in always_failing],
                "queued": added,
            },
        )
        return added
