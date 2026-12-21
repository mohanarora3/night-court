"""Durable state store tests: queue semantics, resume recovery, records."""

from nightcourt.models import RunResult, TestOutcome
from nightcourt.store import Store


def make_store(tmp_path):
    return Store(str(tmp_path / "state.sqlite3"))


def test_enqueue_is_idempotent(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {"a": 1}, 60)
    assert store.enqueue(job["id"], "scout_sample", "sample-1") is True
    assert store.enqueue(job["id"], "scout_sample", "sample-1") is False
    assert len(store.items(job["id"])) == 1


def test_claim_and_finish(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {}, 60)
    store.enqueue(job["id"], "scout_sample", "sample-1")
    item = store.claim_next(job["id"], ["scout_sample"])
    assert item is not None and item["status"] == "running" and item["attempts"] == 1
    assert store.claim_next(job["id"], ["scout_sample"]) is None
    store.finish_item(item["id"], result={"ok": True})
    assert store.items(job["id"])[0]["status"] == "done"


def test_recover_interrupted_requeues_running_items(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {}, 60)
    store.enqueue(job["id"], "judge_probe", "judge-x", test_id="t::x")
    item = store.claim_next(job["id"], ["judge_probe"])
    assert item is not None
    assert store.recover_interrupted(job["id"]) == 1
    recovered = store.items(job["id"])[0]
    assert recovered["status"] == "pending"
    assert recovered["error"] == "interrupted"
    again = store.claim_next(job["id"], ["judge_probe"])
    assert again is not None and again["attempts"] == 2


def test_run_recording_and_count(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {}, 60)
    result = RunResult(exit_code=1, timed_out=False, duration_s=0.5, order_mode="random",
                       seed=3, scope="suite",
                       outcomes=[TestOutcome("t::a", "passed"), TestOutcome("t::b", "failed")])
    run_id = store.add_run(job["id"], None, {
        "run_number": 1, "seed": 3, "order_mode": "random", "scope": "suite",
        "outcomes": [o.to_dict() for o in result.outcomes], "duration_s": 0.5,
    })
    assert run_id > 0
    assert store.run_count(job["id"]) == 1
    assert store.runs(job["id"])[0]["outcomes"][1]["test_id"] == "t::b"


def test_patch_status_transitions(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {}, 60)
    patch_id = store.add_patch(job["id"], None, {
        "test_id": "t::a", "file_path": "tests/test_a.py", "strategy": "seed_random",
        "rationale": "r", "diff": "d", "file_sha_before": "x", "file_sha_after": "y",
        "head_before": "abc",
    })
    assert store.patches(job["id"])[0]["status"] == "proposed"
    store.update_patch(patch_id, "verified")
    assert store.patches(job["id"])[0]["status"] == "verified"
    assert store.patches(job["id"])[0]["head_before"] == "abc"


def test_classification_upsert(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {}, 60)
    store.upsert_classification(job["id"], {"test_id": "t::a", "label": "flaky",
                                            "confidence": 0.5, "rationale": "first",
                                            "evidence": {}})
    store.upsert_classification(job["id"], {"test_id": "t::a", "label": "real_bug",
                                            "confidence": 0.8, "rationale": "second",
                                            "evidence": {"k": 1}})
    rows = store.classifications(job["id"])
    assert len(rows) == 1 and rows[0]["label"] == "real_bug"
    assert rows[0]["evidence"] == {"k": 1}


def test_active_seconds_accumulate_and_stop_flag(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job("/tmp/repo", {}, 60)
    store.add_active_seconds(job["id"], 1.5)
    store.add_active_seconds(job["id"], 2.0)
    assert store.get_job(job["id"])["active_seconds"] == 3.5
    assert store.stop_requested(job["id"]) is False
    store.request_stop(job["id"])
    assert store.stop_requested(job["id"]) is True
