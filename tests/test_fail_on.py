"""Test the --fail-on flag for the start command, directly seeding the store."""

import types

import pytest

from nightcourt.cli import cmd_start
from nightcourt.store import Store


# Helper to run the cmd_start function with mocked args/job-control
class DummyController:
    def __init__(self, store, job_id):
        self._job_id = job_id
        self.store = store
        self._note = None
    def start(self, note=None):
        self._note = note
        return self.store.get_job(self._job_id)
    def run(self, job_id):
        # Return a dict resembling real controller.run output (with required keys)
        return {
            "job":{
                "id":job_id,
                "status":"completed",
                "phase":"done",
                "active_seconds": 1.0,
                "max_duration_s": 3600,
            },
            "runs":[],
            "classifications":[],
            "patches":[],
            "log_file":"fakefile.log"
        }
    def status(self, job_id):
        # Not used, but present for completeness
        return {"job":{"id":job_id, "status":"completed"}}

def make_store_and_seed(tmp_path, *, label=None, patch_status=None):
    store = Store(str(tmp_path/"state.sqlite3"))
    job = store.create_job(str(tmp_path/"repo"), {}, 3600)
    job_id = job["id"]
    # Patch job dict to look like a real finished job
    job_patch = dict(job)
    job_patch["phase"] = "done"
    job_patch["status"] = "completed"
    job_patch["active_seconds"] = 1.0
    job_patch["max_duration_s"] = 3600
    store.conn.execute("UPDATE jobs SET phase=?, status=?, active_seconds=? WHERE id=?", ("done", "completed", 1.0, job_id))
    if label:
        store.upsert_classification(job_id, {"test_id":"t1", "label":label, "confidence":1.0, "rationale":"", "evidence":{}})
    if patch_status:
        store.add_patch(job_id, None, {"test_id":"t1", "file_path":"foo.py"}, status=patch_status)
    return store, job_id

def run_cmd_start_with_fail_on(monkeypatch, tmp_path, fail_on, label=None, patch_status=None):
    store, job_id = make_store_and_seed(tmp_path, label=label, patch_status=patch_status)
    config = types.SimpleNamespace(config=None, max_duration=None, duty_cycle=None, note=None, no_run=False, json=False, fail_on=fail_on)
    # Patch _store and Controller
    monkeypatch.setattr("nightcourt.cli._store", lambda *_: store)
    monkeypatch.setattr("nightcourt.cli.Controller", lambda *_: DummyController(store, job_id))
    try:
        cmd_start(config)
    except SystemExit as exc:
        return exc.code
    return 0

@pytest.mark.parametrize("fail_on,label,patch_status,expect", [
    (None, None, None, 0), # default, nothing
    ("real_bug", "real_bug", None, 3), # classify real_bug
    ("unverified_patch", None, "quarantined", 3), # patch unverified
    ("either", "real_bug", "verified", 3), # either: one triggers
    ("either", None, "quarantined", 3), # either: other triggers
    ("either", None, "verified", 0), # either: neither triggers
    ("real_bug", None, "quarantined", 0), # real_bug: should NOT trigger on patch only
    ("unverified_patch", "real_bug", "verified", 0), # patch: should NOT trigger on classify only
])
def test_fail_on_exit(monkeypatch, tmp_path, fail_on, label, patch_status, expect):
    code = run_cmd_start_with_fail_on(monkeypatch, tmp_path, fail_on, label, patch_status)
    assert code == expect
