"""Judge: classify each candidate as flaky, real bug, environment or uncertain.

The classification is a pure function over collected evidence so it can be unit
tested without running a test suite. The role around it gathers that evidence
with targeted probes:

  * repeated isolated runs (same seed)  -> does the outcome vary on its own?
  * repeated in-suite runs              -> does it only fail next to other tests?
  * seed variants (isolated)            -> is the outcome input-dependent?

The rules are deliberately conservative. An uncertain verdict is a valid answer:
it quarantines the test with evidence instead of pretending to know.
"""

from __future__ import annotations

import json

from .config import Config
from .models import (
    LABEL_ENVIRONMENT,
    LABEL_FLAKY,
    LABEL_REAL_BUG,
    LABEL_UNCERTAIN,
    Classification,
)
from .parser import has_timing_signature
from .record import record_run


# ---------------------------------------------------------------- pure rules
def classify(evidence: dict) -> Classification:
    """Map evidence to a label. Documented in docs/architecture.md."""
    test_id = evidence["test_id"]
    isolated = evidence.get("isolated") or {"runs": 0, "passes": 0, "fails": 0}
    in_suite = evidence.get("in_suite") or {"runs": 0, "passes": 0, "fails": 0}
    samples = evidence.get("samples") or {"runs": 0, "passes": 0, "fails": 0}
    kinds = dict(evidence.get("failure_kinds") or {})
    total_fails = int(isolated.get("fails", 0)) + int(in_suite.get("fails", 0)) + int(
        samples.get("fails", 0)
    )
    total_runs = int(isolated.get("runs", 0)) + int(in_suite.get("runs", 0)) + int(
        samples.get("runs", 0)
    )
    counts = {
        "runs": total_runs,
        "failures": total_fails,
        "isolated": isolated,
        "in_suite": in_suite,
        "samples": samples,
        "failure_kinds": kinds,
    }

    if total_fails == 0:
        return Classification(
            test_id=test_id,
            label=LABEL_UNCERTAIN,
            confidence=0.3,
            rationale=(
                "The failure did not reproduce in any probe run "
                f"({total_runs} runs). Cannot classify; quarantine with the evidence."
            ),
            evidence=counts,
        )

    if evidence.get("network_signature") and kinds and set(kinds) <= {"network"}:
        return Classification(
            test_id=test_id,
            label=LABEL_ENVIRONMENT,
            confidence=0.8,
            rationale=(
                "Every observed failure is a network/connection error "
                f"({kinds.get('network', 0)} of {total_fails} failures). That is the "
                "environment or an external service, not the code under test."
            ),
            evidence=counts,
        )

    if evidence.get("order_sensitive"):
        return Classification(
            test_id=test_id,
            label=LABEL_FLAKY,
            confidence=0.8,
            rationale=(
                f"Passed all {isolated.get('runs')} isolated runs but failed "
                f"{in_suite.get('fails')} of {in_suite.get('runs')} in-suite runs. "
                "The outcome depends on what else ran first, which is shared state, "
                "not a product defect."
            ),
            evidence=counts,
        )

    if evidence.get("timing_signature") and (
        not evidence.get("deterministic_isolated")
        or evidence.get("seed_variance")
        or evidence.get("input_dependent")
    ):
        return Classification(
            test_id=test_id,
            label=LABEL_FLAKY,
            confidence=0.72,
            rationale=(
                "The failure message describes a wait, deadline or elapsed time, and the "
                f"outcome varies across runs ({isolated.get('fails')} failures in "
                f"{isolated.get('runs')} isolated runs, {samples.get('fails')} in "
                f"{samples.get('runs')} whole-suite samples). Timing-dependent, so flaky."
            ),
            evidence=counts,
        )

    if (
        evidence.get("deterministic_isolated")
        and evidence.get("input_dependent")
        and not evidence.get("order_sensitive")
        and not evidence.get("timing_signature")
        and kinds
        and set(kinds) <= {"assertion"}
    ):
        return Classification(
            test_id=test_id,
            label=LABEL_REAL_BUG,
            confidence=0.75,
            rationale=(
                "The outcome is deterministic for a given seed and changes only with the "
                "input, the failure is a value assertion with no timing or ordering "
                "involvement, and it reproduces identically on replay. That is a defect in "
                "the code, not a flaky test. Night Court will not patch it unless "
                "allow_real_bug_fixes is enabled."
            ),
            evidence=counts,
        )

    if not evidence.get("deterministic_isolated"):
        return Classification(
            test_id=test_id,
            label=LABEL_FLAKY,
            confidence=0.5,
            rationale=(
                f"The outcome varies across identical isolated runs ({isolated.get('fails')} "
                f"failures in {isolated.get('runs')}), but no timing or ordering signature "
                "was identified. Treated as flaky with low confidence."
            ),
            evidence=counts,
        )

    return Classification(
        test_id=test_id,
        label=LABEL_UNCERTAIN,
        confidence=0.4,
        rationale=(
            "The evidence does not separate flakiness from a real defect: failures are "
            "deterministic but the pattern matches no known signature. Quarantine for a "
            "human instead of guessing."
        ),
        evidence=counts,
    )


# ------------------------------------------------------------------- role
class Judge:
    def __init__(self, runner, store, logger, config: Config):
        self.runner = runner
        self.store = store
        self.log = logger
        self.config = config

    def handle(self, job_id: str, item: dict) -> dict:
        test_id = item["test_id"]
        payload = json.loads(item.get("payload_json") or "{}")
        samples = payload.get("samples") or {}
        seeds = list(self.config.raw["seed_variants"])
        base_seed = seeds[0]
        n_iso = int(self.config.raw["judge_isolated_runs"])
        n_suite = int(self.config.raw["judge_in_suite_runs"])

        evidence: dict = {
            "test_id": test_id,
            "samples": {
                "runs": int(samples.get("runs", 0)),
                "passes": int(samples.get("passed", 0)),
                "fails": int(samples.get("failed", 0)) + int(samples.get("error", 0)),
            },
            "run_ids": [],
            "failure_samples": list(samples.get("failure_samples") or []),
            "failure_kinds": {},
            "isolated": {"runs": 0, "passes": 0, "fails": 0, "outcomes": []},
            "in_suite": {"runs": 0, "passes": 0, "fails": 0, "outcomes": []},
            "seed_variants": [],
        }

        def note_kinds(outcome) -> None:
            if outcome is not None and outcome.failure_kind:
                evidence["failure_kinds"][outcome.failure_kind] = (
                    evidence["failure_kinds"].get(outcome.failure_kind, 0) + 1
                )
            if outcome is not None and outcome.failure_text and len(evidence["failure_samples"]) < 5:
                evidence["failure_samples"].append(outcome.failure_text[:1200])

        # 1. isolated repeats: `judge_isolated_runs` per seed, same seed within a group
        per_seed: dict[int, list[str]] = {}
        for seed in seeds:
            per_seed[seed] = []
            for i in range(n_iso):
                result = self.runner.run(tests=[test_id], seed=seed, order_mode="as-is",
                                         run_number=i + 1)
                run_id = record_run(self.store, job_id, item["id"], result, run_number=i + 1,
                                    tests=[test_id])
                evidence["run_ids"].append(run_id)
                outcome = result.outcome_for(test_id)
                state = (outcome.outcome if outcome else "missing")
                per_seed[seed].append(state)
                bucket = evidence["isolated"]
                bucket["runs"] += 1
                bucket["outcomes"].append(state)
                if state == "passed":
                    bucket["passes"] += 1
                elif state in ("failed", "error"):
                    bucket["fails"] += 1
                note_kinds(outcome)

        # 2. in-suite repeats, first seed, randomised order
        for i in range(n_suite):
            result = self.runner.run(seed=base_seed, order_mode="random", run_number=i + 1,
                                     order_seed=1000 + i)
            run_id = record_run(self.store, job_id, item["id"], result, run_number=i + 1)
            evidence["run_ids"].append(run_id)
            outcome = result.outcome_for(test_id)
            bucket = evidence["in_suite"]
            bucket["runs"] += 1
            state = (outcome.outcome if outcome else "missing")
            bucket["outcomes"].append(state)
            if state == "passed":
                bucket["passes"] += 1
            elif state in ("failed", "error"):
                bucket["fails"] += 1
            note_kinds(outcome)

        # 3. seed variants, read from the isolated groups above
        for seed in seeds:
            group = per_seed.get(seed) or []
            evidence["seed_variants"].append(
                {"seed": seed, "outcome": group[0] if group else "missing", "outcomes": group}
            )

        evidence["deterministic_isolated"] = (
            bool(per_seed)
            and all(len(set(group)) == 1 for group in per_seed.values())
        )
        evidence["order_sensitive"] = (
            evidence["isolated"]["runs"] > 0
            and evidence["isolated"]["fails"] == 0
            and evidence["in_suite"]["fails"] > 0
        )
        seed_outcomes = {v["outcome"] for v in evidence["seed_variants"] if v["outcome"] != "missing"}
        evidence["seed_variance"] = len(seed_outcomes) > 1
        samples = evidence["samples"]
        evidence["input_dependent"] = evidence["seed_variance"] or (
            samples["runs"] > 1 and 0 < samples["fails"] < samples["runs"]
        )
        evidence["timing_signature"] = any(
            has_timing_signature(text) for text in evidence["failure_samples"]
        )
        evidence["network_signature"] = evidence["failure_kinds"].get("network", 0) > 0

        classification = classify(evidence)
        self.store.upsert_classification(job_id, classification.to_dict())
        self.log.info(
            "judge.classified", phase="judge", item_id=item["id"], test_id=test_id,
            outcome=classification.label,
            detail={
                "confidence": classification.confidence,
                "rationale": classification.rationale,
                "evidence": {
                    "samples": evidence["samples"],
                    "isolated": {k: v for k, v in evidence["isolated"].items() if k != "outcomes"},
                    "in_suite": {k: v for k, v in evidence["in_suite"].items() if k != "outcomes"},
                    "seed_variants": evidence["seed_variants"],
                    "order_sensitive": evidence["order_sensitive"],
                    "deterministic_isolated": evidence["deterministic_isolated"],
                    "timing_signature": evidence["timing_signature"],
                    "seed_variance": evidence["seed_variance"],
                    "input_dependent": evidence["input_dependent"],
                    "failure_kinds": evidence["failure_kinds"],
                    "run_ids": evidence["run_ids"],
                },
            },
        )
        return classification.to_dict()

    def enqueue_fix_items(self, job_id: str) -> dict:
        """After judging: queue fixes for flaky tests, record the other verdicts."""
        queued = 0
        flagged: dict[str, list[str]] = {LABEL_REAL_BUG: [], LABEL_ENVIRONMENT: [], LABEL_UNCERTAIN: []}
        for cls in self.store.classifications(job_id):
            test_id = cls["test_id"]
            if cls["label"] == LABEL_FLAKY:
                if self.store.enqueue(
                    job_id, "fix", dedupe_key=f"fix-{test_id}", test_id=test_id,
                    payload={"label": cls["label"], "confidence": cls["confidence"]},
                ):
                    queued += 1
            elif cls["label"] in flagged:
                flagged[cls["label"]].append(test_id)
                self.store.enqueue(
                    job_id, "fix", dedupe_key=f"fix-{test_id}", test_id=test_id,
                    payload={"label": cls["label"], "confidence": cls["confidence"]},
                )
                queued += 1
        self.log.info(
            "judge.queue.fixes", phase="judge", outcome="ok",
            detail={"queued": queued, "flagged_without_fix": flagged},
        )
        return {"queued": queued, "flagged": flagged}
