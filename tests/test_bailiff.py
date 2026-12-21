"""Bailiff verification decisions with a scripted runner."""

import json

from helpers import make_config

from nightcourt import patch as gitops
from nightcourt.bailiff import Bailiff
from nightcourt.logs import StructuredLogger
from nightcourt.models import DISP_QUARANTINED, DISP_VERIFIED, RunResult, TestOutcome
from nightcourt.store import Store

TARGET = "tests/test_thing.py::test_waits_for_worker"


class ScriptedRunner:
    """Returns queued outcomes for the target test, then passes everything."""

    def __init__(self, repo_path, outcomes):
        self.repo_path = repo_path
        self.outcomes = list(outcomes)
        self.calls = []

    def run(self, tests=None, seed=None, order_mode="as-is", timeout_s=None,
            run_number=None, order_seed=None):
        self.calls.append({"tests": tests, "seed": seed, "order_mode": order_mode})
        outcome = self.outcomes.pop(0) if self.outcomes else "passed"
        results = []
        if not tests:
            # full-suite run: the target plus one healthy test
            tests = [TARGET, "tests/test_thing.py::test_other"]
        if tests:
            for test_id in tests:
                if test_id == TARGET:
                    results.append(TestOutcome(TARGET, outcome, 0.01,
                                               failure_kind=None if outcome == "passed" else "assertion",
                                               failure_text=None if outcome == "passed" else "AssertionError: nope"))
                else:
                    results.append(TestOutcome(test_id, "passed", 0.01))
        return RunResult(exit_code=0 if outcome == "passed" else 1, timed_out=False,
                         duration_s=0.01, order_mode=order_mode, seed=seed, scope="subset",
                         outcomes=results, command=[], collected=len(results))


def setup_job(tmp_path, demo_repo, repetitions=2):
    config = make_config(tmp_path, demo_repo, verify_repetitions=repetitions,
                         commit_verified_patches=False)
    store = Store(str(tmp_path / "state.sqlite3"))
    logger = StructuredLogger("job-bailiff", str(tmp_path / "logs"), store)
    job = store.create_job(demo_repo, config.to_dict(), 60, worktree_path=demo_repo,
                           branch="nightcourt/test", base_commit=gitops.git(["rev-parse", "HEAD"], demo_repo))
    store.enqueue(job["id"], "verify", f"verify-{TARGET}", test_id=TARGET)
    item = store.claim_next(job["id"], ["verify"])
    return config, store, logger, job, item


def apply_patch(store, job, repo, test_id=TARGET):
    patch_id = store.add_patch(job["id"], None, {
        "test_id": test_id, "file_path": "tests/test_thing.py", "strategy": "wait_for_condition",
        "rationale": "test", "diff": "d",
        "file_sha_before": gitops.file_sha(f"{repo}/tests/test_thing.py"),
        "file_sha_after": "will-be-recomputed",
        "head_before": gitops.git(["rev-parse", "HEAD"], repo),
    }, status="applied")
    with open(f"{repo}/tests/test_thing.py", "a", encoding="utf-8") as fh:
        fh.write("\n# nightcourt patch\n")
    store.conn.execute(
        "UPDATE patches SET file_sha_after = ? WHERE id = ?",
        (gitops.file_sha(f"{repo}/tests/test_thing.py"), patch_id),
    )
    store.conn.execute("COMMIT") if store.conn.in_transaction else None
    return patch_id


def test_passing_verification_marks_verified(tmp_path, demo_repo):
    config, store, logger, job, item = setup_job(tmp_path, demo_repo)
    apply_patch(store, job, demo_repo)
    runner = ScriptedRunner(demo_repo, ["passed"] * 5)
    bailiff = Bailiff(runner, store, logger, config)
    result = bailiff.handle(job["id"], item)
    assert result["disposition"] == DISP_VERIFIED
    assert result["repetitions"] == 2
    assert store.patches(job["id"])[0]["status"] == "verified"


def test_failing_verification_reverts_and_quarantines(tmp_path, demo_repo):
    config, store, logger, job, item = setup_job(tmp_path, demo_repo)
    apply_patch(store, job, demo_repo)
    assert "nightcourt patch" in open(f"{demo_repo}/tests/test_thing.py").read()
    runner = ScriptedRunner(demo_repo, ["failed", "failed", "failed"])
    bailiff = Bailiff(runner, store, logger, config)
    result = bailiff.handle(job["id"], item)
    assert result["disposition"] == DISP_QUARANTINED
    assert result["reverted"] is True
    assert "repetitions failed" in result["reason"]
    assert store.patches(job["id"])[0]["status"] == "reverted"
    assert "nightcourt patch" not in open(f"{demo_repo}/tests/test_thing.py").read()


def test_changed_file_after_patch_is_refused(tmp_path, demo_repo):
    config, store, logger, job, item = setup_job(tmp_path, demo_repo)
    apply_patch(store, job, demo_repo)
    with open(f"{demo_repo}/tests/test_thing.py", "a", encoding="utf-8") as fh:
        fh.write("\n# someone else edited this\n")
    runner = ScriptedRunner(demo_repo, ["passed"] * 5)
    bailiff = Bailiff(runner, store, logger, config)
    result = bailiff.handle(job["id"], item)
    assert result["disposition"] == DISP_QUARANTINED
    assert "changed on disk" in result["reason"]


def test_regression_in_stable_test_blocks_verification(tmp_path, demo_repo):
    config, store, logger, job, item = setup_job(tmp_path, demo_repo)
    apply_patch(store, job, demo_repo)

    class RegressingRunner(ScriptedRunner):
        def run(self, tests=None, seed=None, order_mode="as-is", timeout_s=None,
                run_number=None, order_seed=None):
            result = super().run(tests, seed, order_mode, timeout_s, run_number, order_seed)
            if not tests:  # the full-suite run
                result.outcomes.append(TestOutcome("tests/test_other.py::test_stable", "failed", 0.01,
                                                   failure_kind="assertion", failure_text="boom"))
            return result

    bailiff = Bailiff(RegressingRunner(demo_repo, ["passed"] * 5), store, logger, config,
                      baseline={"tests/test_other.py::test_stable": {"fail_rate": 0.0}})
    result = bailiff.handle(job["id"], item)
    assert result["disposition"] == DISP_QUARANTINED
    assert "regressions" in result["reason"] or "new failures" in result["reason"]
    json.dumps(result)  # must stay serialisable
