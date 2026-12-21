"""Bailiff: verify a patch, then keep it or revert and quarantine.

Verification is deliberately hostile to the patch:

  * the affected test is rerun with randomised order and a different seed each
    repetition, alongside the other tests in its module, so order effects show;
  * a full-suite run with a fresh seed must also pass, and no test that passed
    in the baseline may start failing (regression guard).

If anything fails, only the files this patch touched are restored, and the test
is quarantined with the evidence.
"""

from __future__ import annotations

import os

from . import patch as gitops
from .config import Config
from .models import DISP_QUARANTINED, DISP_VERIFIED
from .record import record_run


class Bailiff:
    def __init__(self, runner, store, logger, config: Config, baseline: dict | None = None,
                 scout=None):
        self.runner = runner
        self.store = store
        self.log = logger
        self.config = config
        self.baseline = baseline or {}
        self.scout = scout

    # ------------------------------------------------------------------ entry
    def handle(self, job_id: str, item: dict) -> dict:
        test_id = item["test_id"]
        patch = self._applied_patch(job_id, test_id)
        if patch is None:
            result = {
                "disposition": DISP_QUARANTINED,
                "reason": "no applied patch to verify",
                "test_id": test_id,
            }
            self.log.warn("bailiff.no_patch", phase="verify", item_id=item["id"],
                          test_id=test_id, outcome=DISP_QUARANTINED, detail=result)
            return result

        if self.scout is not None:
            # The baseline only exists once Scout has finished sampling.
            self.baseline = self.scout.aggregate(job_id)
        head = gitops.git(["rev-parse", "HEAD"], self.runner.repo_path)
        target = os.path.join(self.runner.repo_path, patch["file_path"])
        current_sha = gitops.file_sha(target) if os.path.exists(target) else None
        content_changed = bool(
            patch.get("file_sha_after") and current_sha != patch.get("file_sha_after")
        )
        revision_warning = bool(
            patch.get("head_before") and head != patch.get("head_before")
        )
        if content_changed:
            result = {
                "disposition": DISP_QUARANTINED,
                "reason": (
                    "the patched file changed on disk after Night Court applied its patch; "
                    "refusing to certify a result against a different revision"
                ),
                "test_id": test_id,
                "patch_id": patch["id"],
            }
            gitops.revert_paths(self.runner.repo_path, [patch["file_path"]])
            self.store.update_patch(patch["id"], "reverted")
            self.log.warn("bailiff.revision_moved", phase="verify", item_id=item["id"],
                          test_id=test_id, outcome=DISP_QUARANTINED, detail=result)
            return result

        seeds = list(self.config.raw["seed_variants"])
        reps = int(self.config.raw["verify_repetitions"])
        module_tests = self._module_tests(job_id, test_id)
        subset = [test_id] + [t for t in module_tests if t != test_id]

        runs: list[dict] = []
        failures = 0
        first_failure: str | None = None

        for i in range(reps):
            seed = seeds[i % len(seeds)] + i
            result = self.runner.run(tests=subset, seed=seed, order_mode="random",
                                     run_number=i + 1, order_seed=5000 + i)
            run_id = record_run(self.store, job_id, item["id"], result, run_number=i + 1,
                                tests=subset)
            outcome = result.outcome_for(test_id)
            state = outcome.outcome if outcome else "missing"
            runs.append({"run_id": run_id, "phase": "subset", "seed": seed, "outcome": state,
                         "order_mode": "random", "tests": subset})
            if state != "passed":
                failures += 1
                if first_failure is None and outcome is not None:
                    first_failure = outcome.failure_text
                if failures >= 3:
                    break

        # Full-suite regression check with a fresh seed.
        suite_seed = seeds[-1] + 1000
        suite_result = self.runner.run(seed=suite_seed, order_mode="random",
                                       run_number=reps + 1, order_seed=9000)
        suite_run_id = record_run(self.store, job_id, item["id"], suite_result,
                                  run_number=reps + 1)
        suite_outcome = suite_result.outcome_for(test_id)
        suite_state = suite_outcome.outcome if suite_outcome else "missing"
        regressions = [
            o.test_id
            for o in suite_result.failed
            if self.baseline.get(o.test_id, {}).get("fail_rate", 0.0) == 0.0
            and o.test_id != test_id
        ]
        runs.append({"run_id": suite_run_id, "phase": "suite", "seed": suite_seed,
                     "outcome": suite_state, "order_mode": "random",
                     "regressions": regressions})

        passed = failures == 0 and suite_state == "passed" and not regressions

        if passed:
            self.store.update_patch(patch["id"], "verified")
            commit = None
            if self.config.raw.get("commit_verified_patches"):
                commit = gitops.commit_paths(
                    self.runner.repo_path,
                    [patch["file_path"]],
                    f"Night Court: stabilise {test_id}\n\n"
                    f"strategy: {patch['strategy']}\n"
                    f"verified: {reps} randomised repetitions + full suite\n",
                )
            result = {
                "disposition": DISP_VERIFIED,
                "test_id": test_id,
                "patch_id": patch["id"],
                "strategy": patch["strategy"],
                "repetitions": reps,
                "suite_run_id": suite_run_id,
                "commit": commit,
                "revision_warning": revision_warning,
                "runs": runs,
            }
            self.log.info("bailiff.verified", phase="verify", item_id=item["id"],
                          test_id=test_id, outcome=DISP_VERIFIED, detail=result)
            return result

        gitops.revert_paths(self.runner.repo_path, [patch["file_path"]])
        self.store.update_patch(patch["id"], "reverted")
        reasons = []
        if failures:
            reasons.append(f"{failures} of {reps} randomised repetitions failed")
        if suite_state != "passed":
            reasons.append(f"full-suite run outcome was {suite_state}")
        if regressions:
            reasons.append(f"new failures in previously stable tests: {regressions}")
        result = {
            "disposition": DISP_QUARANTINED,
            "test_id": test_id,
            "patch_id": patch["id"],
            "strategy": patch["strategy"],
            "reason": "verification failed: " + ("; ".join(reasons) or "unknown reason"),
            "failure_sample": (first_failure or "")[:1200],
            "regressions": regressions,
            "runs": runs,
            "reverted": True,
        }
        self.log.warn("bailiff.quarantined", phase="verify", item_id=item["id"],
                      test_id=test_id, outcome=DISP_QUARANTINED, detail=result)
        return result

    # ---------------------------------------------------------------- helpers
    def _applied_patch(self, job_id: str, test_id: str) -> dict | None:
        for patch in reversed(self.store.patches(job_id, test_id=test_id)):
            if patch["status"] == "applied":
                return patch
        return None

    def _module_tests(self, job_id: str, test_id: str) -> list[str]:
        path = test_id.split("::")[0]
        out = set()
        for run in self.store.runs(job_id):
            for raw in run["outcomes"]:
                tid = raw["test_id"]
                if tid.split("::")[0] == path:
                    out.add(tid)
        return sorted(out)

    def enqueue_verifications(self, job_id: str) -> int:
        added = 0
        for patch in self.store.patches(job_id):
            if patch["status"] != "applied":
                continue
            if self.store.enqueue(
                job_id, "verify", dedupe_key=f"verify-{patch['test_id']}",
                test_id=patch["test_id"], payload={"patch_id": patch["id"]},
            ):
                added += 1
        self.log.info("bailiff.queue", phase="verify", outcome="ok", detail={"queued": added})
        return added
