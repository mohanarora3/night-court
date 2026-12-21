"""Job controller: the queue, the phase machine and the time budget.

A job moves through scout -> judge -> fix -> verify -> report -> done. Every unit
of work is a row in the durable queue, claimed in a transaction, and its result
is written before the next item starts. Kill the process at any point and
`resume` picks up: completed items stay done, the in-flight item is marked
interrupted and retried.

The six-hour requirement is met by `max_duration_s` (default 21600) plus
`duty_cycle_s`, which spaces work out so an unattended run genuinely occupies
the window instead of finishing in a minute and sleeping.
"""

from __future__ import annotations

import os
import signal
import time

from . import patch as gitops
from .adapters import GitProviderAdapter, OmegaAdapter, SonarQubeAdapter, TirionAdapter
from .bailiff import Bailiff
from .config import Config, validate_config
from .fixer import Fixer
from .judge import Judge
from .logs import StructuredLogger, now_iso
from .models import (
    KIND_FIX,
    KIND_JUDGE_PROBE,
    KIND_REPORT,
    KIND_SCOUT_SAMPLE,
    KIND_VERIFY,
)
from .report import build_report
from .runner import TestRunner, inspect_repo
from .scout import Scout
from .store import Store

PHASE_KINDS = {
    "scout": (KIND_SCOUT_SAMPLE,),
    "judge": (KIND_JUDGE_PROBE,),
    "fix": (KIND_FIX,),
    "verify": (KIND_VERIFY,),
    "report": (KIND_REPORT,),
}

NEXT_PHASE = {
    "scout": "judge",
    "judge": "fix",
    "fix": "verify",
    "verify": "report",
    "report": "done",
}


class Controller:
    def __init__(self, config: Config, store: Store | None = None):
        self.config = config
        self.store = store or Store(os.path.join(config.state_dir, "state.sqlite3"))
        self._stop = False
        self._handlers_installed = False
        self._stalls = 0

    # ------------------------------------------------------------------ start
    def start(self, note: str = "") -> dict:
        problems = validate_config(self.config)
        if problems:
            raise ValueError("invalid configuration: " + "; ".join(problems))
        info = inspect_repo(self.config.repo_path)
        if info.problems:
            raise RuntimeError("cannot start: " + "; ".join(info.problems))

        job = self.store.create_job(
            repo_path=info.path,
            config=self.config.to_dict(),
            max_duration_s=int(self.config.raw["max_duration_s"]),
        )
        job_id = job["id"]
        branch = f"{self.config.raw['branch_prefix']}{job_id}"
        worktree_path = os.path.join(self.config.state_dir, "worktrees", job_id)
        wt = gitops.create_worktree(info.git_root or info.path, worktree_path, branch,
                                    info.base_commit)
        self.store.update_job(job_id, worktree_path=wt.path, branch=wt.branch,
                              base_commit=wt.base_commit, note=note or None)
        refreshed = self.store.get_job(job_id)
        if refreshed is None:
            raise KeyError(f"job disappeared: {job_id}")
        job = refreshed

        logger = StructuredLogger(job_id, self.config.log_dir, self.store)
        scout = Scout(TestRunner(wt.path, self.config, self._tmp_dir(job_id)), self.store,
                      logger, self.config)
        queued = scout.enqueue_samples(job_id)
        logger.info(
            "job.started", phase="scout", outcome="started",
            detail={
                "repo_path": info.path,
                "worktree": wt.path,
                "branch": wt.branch,
                "base_commit": wt.base_commit,
                "repo_dirty": info.dirty,
                "test_files": info.test_files,
                "sample_runs": queued,
                "max_duration_s": job["max_duration_s"],
                "mode": "local",
            },
        )
        return job

    def _tmp_dir(self, job_id: str) -> str:
        path = os.path.join(self.config.state_dir, "tmp", job_id)
        os.makedirs(path, exist_ok=True)
        return path

    # -------------------------------------------------------------------- run
    def run(self, job_id: str, max_duration_s: int | None = None) -> dict:
        job = self.store.get_job(job_id)
        if job is None:
            raise KeyError(f"unknown job: {job_id}")
        logger = StructuredLogger(job_id, self.config.log_dir, self.store)
        runner = TestRunner(job["worktree_path"], self.config, self._tmp_dir(job_id))
        scout = Scout(runner, self.store, logger, self.config)
        judge = Judge(runner, self.store, logger, self.config)
        fixer = Fixer(self.store, logger, self.config, job["worktree_path"])
        bailiff = Bailiff(runner, self.store, logger, self.config, scout=scout)
        handlers = {
            KIND_SCOUT_SAMPLE: scout.handle,
            KIND_JUDGE_PROBE: judge.handle,
            KIND_FIX: fixer.handle,
            KIND_VERIFY: bailiff.handle,
        }

        budget = int(max_duration_s if max_duration_s is not None else job["max_duration_s"])
        self._install_signal_handlers()
        self.store.update_job(job_id, status="running")
        logger.info("job.run.begin", phase=job["phase"], outcome="running",
                    detail={"max_duration_s": budget,
                            "active_seconds": job["active_seconds"]})

        exit_reason = "completed"
        while True:
            current = self.store.get_job(job_id)
            if current is None:
                raise KeyError(f"job disappeared: {job_id}")
            job = current
            phase = job["phase"]

            if phase == "done":
                break
            if self._stop:
                exit_reason = "interrupted"
                break
            if self.store.stop_requested(job_id):
                exit_reason = "stopped"
                break
            if float(job["active_seconds"]) >= budget:
                exit_reason = "max_duration_reached"
                break

            item = self.store.claim_next(job_id, PHASE_KINDS.get(phase, ()))
            if item is None:
                before = phase
                if not self._advance_phase(job_id, phase, scout, judge, bailiff, logger):
                    break
                advanced = self.store.get_job(job_id)
                after = advanced["phase"] if advanced else before
                if after == before:
                    self._stalls += 1
                    if self._stalls > 3:
                        logger.error("phase.stalled", phase=phase, outcome="failed",
                                     detail={"reason": "queue empty and phase did not advance"})
                        exit_reason = "stalled"
                        break
                else:
                    self._stalls = 0
                continue

            started = time.monotonic()
            logger.info("item.claimed", phase=phase, item_id=item["id"],
                        test_id=item.get("test_id"), outcome="running",
                        detail={"kind": item["kind"], "attempt": item["attempts"]})
            try:
                if item["kind"] == KIND_REPORT:
                    result = self._write_report(job_id)
                else:
                    result = handlers[item["kind"]](job_id, item)
                self.store.finish_item(item["id"], result=result, status="done")
            except Exception as exc:  # noqa: BLE001 - one bad item must not kill the job
                self.store.finish_item(item["id"], status="failed", error=f"{type(exc).__name__}: {exc}")
                logger.error("item.failed", phase=phase, item_id=item["id"],
                             test_id=item.get("test_id"), outcome="failed",
                             detail={"error": f"{type(exc).__name__}: {exc}"})
                if item["kind"] == KIND_SCOUT_SAMPLE:
                    self.store.requeue_failed(job_id, KIND_SCOUT_SAMPLE, max_attempts=2)
            finally:
                elapsed = time.monotonic() - started
                active = self.store.add_active_seconds(job_id, elapsed)
                logger.info("item.finished", phase=phase, item_id=item["id"],
                            test_id=item.get("test_id"), outcome="done",
                            detail={"elapsed_s": round(elapsed, 3),
                                    "active_seconds": round(active, 1)})

            if self.config.raw.get("duty_cycle_s"):
                self._duty_sleep(float(self.config.raw["duty_cycle_s"]))

        final = self.store.get_job(job_id)
        if final is None:
            raise KeyError(f"job disappeared: {job_id}")
        job = final
        if exit_reason == "completed":
            self.store.update_job(job_id, status="completed", phase="done",
                                  finished_at=now_iso())
        elif exit_reason == "stalled":
            self.store.update_job(job_id, status="failed", stopped_at=now_iso(),
                                  note="controller stalled: empty queue with no phase advance")
        elif exit_reason == "max_duration_reached":
            self.store.update_job(job_id, status="stopped", stopped_at=now_iso(),
                                  note=f"stopped after {budget}s of active work")
        else:
            self.store.update_job(job_id, status="stopped", stopped_at=now_iso())

        finished = self.store.get_job(job_id)
        if finished is None:
            raise KeyError(f"job disappeared: {job_id}")
        job = finished
        logger.info("job.run.end", phase=job["phase"], outcome=exit_reason,
                    detail={"active_seconds": round(float(job["active_seconds"]), 1),
                            "runs": self.store.run_count(job_id)})
        if exit_reason == "completed":
            self._export_trace(job, logger)
        return self.status(job_id)

    def _duty_sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            latest = self.store.latest_job()
            if self._stop or (latest and self.store.stop_requested(latest["id"])):
                return
            time.sleep(min(0.25, max(0.0, end - time.monotonic())))

    def _advance_phase(self, job_id: str, phase: str, scout: Scout, judge: Judge,
                       bailiff: Bailiff, logger: StructuredLogger) -> bool:
        """Called when the queue for `phase` is empty. Returns False to stop."""
        if phase == "scout":
            if not scout.suite_runs(job_id):
                logger.error("phase.no_samples", phase="scout", outcome="failed",
                             detail={"reason": "no scout sample run completed"})
                self.store.update_job(job_id, status="failed", finished_at=now_iso(),
                                      note="no scout sample completed")
                return False
            queued = scout.enqueue_judge_items(job_id)
            if queued == 0:
                logger.info("phase.no_candidates", phase="scout", outcome="ok",
                            detail={"reason": "no test varied across the sample runs"})
                self.store.update_job(job_id, phase="report")
                return True
        elif phase == "judge":
            judge.enqueue_fix_items(job_id)
        elif phase == "fix":
            bailiff.enqueue_verifications(job_id)
        elif phase == "report":
            if not self.store.items(job_id, kind=KIND_REPORT):
                self.store.enqueue(job_id, KIND_REPORT, dedupe_key="report")
                logger.info("phase.report.queued", phase="report", outcome="queued")
                return True
            self.store.update_job(job_id, phase="done")
            logger.info("phase.advanced", phase="report", outcome="done",
                        detail={"to": "done"})
            return True

        nxt = NEXT_PHASE[phase]
        self.store.update_job(job_id, phase=nxt)
        logger.info("phase.advanced", phase=phase, outcome=nxt,
                    detail={"to": nxt,
                            "queue": self.store.item_counts(job_id)})
        return True

    # ----------------------------------------------------------------- resume
    def resume(self, job_id: str, max_duration_s: int | None = None) -> dict:
        job = self.store.get_job(job_id)
        if job is None:
            raise KeyError(f"unknown job: {job_id}")
        logger = StructuredLogger(job_id, self.config.log_dir, self.store)
        if job["phase"] == "done":
            logger.info("job.resume.noop", phase="done", outcome="already_done")
            return self.status(job_id)

        worktree = job.get("worktree_path")
        if not worktree or not os.path.isdir(worktree):
            info = inspect_repo(job["repo_path"])
            branch = job.get("branch") or f"{self.config.raw['branch_prefix']}{job_id}"
            worktree = os.path.join(self.config.state_dir, "worktrees", job_id)
            wt = gitops.create_worktree(job["repo_path"], worktree, branch,
                                        job.get("base_commit"))
            self.store.update_job(job_id, worktree_path=wt.path)
            logger.warn("job.resume.worktree_recreated", phase=job["phase"], outcome="recreated",
                        detail={"worktree": wt.path, "repo": info.path})

        interrupted = self.store.recover_interrupted(job_id)
        self.store.update_job(job_id, status="running", stop_requested=0)
        logger.info("job.resumed", phase=job["phase"], outcome="resumed",
                    detail={
                        "interrupted_items_requeued": interrupted,
                        "active_seconds": round(float(job["active_seconds"]), 1),
                        "completed_items": {
                            kind: counts.get("done", 0)
                            for kind, counts in self.store.item_counts(job_id).items()
                        },
                        "runs_retained": self.store.run_count(job_id),
                    })
        return self.run(job_id, max_duration_s=max_duration_s)

    # ------------------------------------------------------------------- stop
    def stop(self, job_id: str) -> dict:
        self.store.request_stop(job_id)
        logger = StructuredLogger(job_id, self.config.log_dir, self.store)
        logger.warn("job.stop_requested", outcome="requested", phase=None, detail={})
        return self.status(job_id)

    def _install_signal_handlers(self) -> None:
        if self._handlers_installed:
            return

        def handler(signum, frame):
            self._stop = True

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
        self._handlers_installed = True

    # ---------------------------------------------------------------- reports
    def _write_report(self, job_id: str) -> dict:
        return build_report(self.store, job_id, self.config.report_dir)

    def _export_trace(self, job: dict, logger: StructuredLogger) -> None:
        adapter = OmegaAdapter(self.config)
        path = adapter.export_trace_bundle(job, self.store.events(job["id"]))
        logger.info("omega.trace_bundle", phase="done", outcome="written",
                    detail={"path": path, "producer": "nightcourt-local",
                            "omega_status": adapter.status().to_dict()})

    # ----------------------------------------------------------------- status
    def status(self, job_id: str) -> dict:
        job = self.store.get_job(job_id)
        if job is None:
            raise KeyError(f"unknown job: {job_id}")
        counts = self.store.item_counts(job_id)
        classifications = self.store.classifications(job_id)
        patches = self.store.patches(job_id)
        return {
            "job": {
                "id": job["id"],
                "status": job["status"],
                "phase": job["phase"],
                "repo_path": job["repo_path"],
                "worktree": job["worktree_path"],
                "branch": job["branch"],
                "base_commit": job["base_commit"],
                "created_at": job["created_at"],
                "started_at": job["started_at"],
                "stopped_at": job["stopped_at"],
                "finished_at": job["finished_at"],
                "active_seconds": round(float(job["active_seconds"]), 1),
                "max_duration_s": job["max_duration_s"],
                "note": job["note"],
            },
            "items": counts,
            "runs": self.store.run_count(job_id),
            "classifications": classifications,
            "patches": [
                {k: p[k] for k in ("id", "test_id", "file_path", "strategy", "status")}
                for p in patches
            ],
            "log_file": os.path.join(self.config.log_dir, f"job-{job_id}.jsonl"),
        }

    def doctor(self) -> dict:
        info = inspect_repo(self.config.repo_path)
        runner = TestRunner(self.config.repo_path, self.config)
        return {
            "config": {"path": self.config.path, "problems": validate_config(self.config)},
            "repo": info.to_dict(),
            "runner": runner.doctor(),
            "adapters": {
                "tirion": TirionAdapter(self.config).status().to_dict(),
                "sonarqube": SonarQubeAdapter(self.config).status().to_dict(),
                "omega": OmegaAdapter(self.config).status().to_dict(),
                "git": GitProviderAdapter(self.config).status(self.config.repo_path).to_dict(),
            },
            "mode": "local",
        }
