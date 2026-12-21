"""The plain-text run log export: full write, append mode, and since-id slicing."""

import os

import pytest

from nightcourt.report import export_run_log
from nightcourt.store import Store


def make_store(tmp_path):
    return Store(str(tmp_path / "state.sqlite3"))


def seed(store, job_id):
    store.add_event(job_id, "scout", "item-1", None, "item.started", None, {})
    store.add_event(job_id, "judge", "item-2", "t::flaky", "job.resumed", "resumed",
                    {"interrupted_items_requeued": 1, "runs_retained": 7})
    store.add_event(job_id, "fix", "item-3", None, "item.finished", "done",
                    {"elapsed_s": 1.5, "active_seconds": 1.2})


def test_export_writes_header_and_every_event(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job(str(tmp_path / "repo"), {}, 60)
    seed(store, job["id"])
    out = tmp_path / "runs" / "night-shift.log"

    result = export_run_log(store, job["id"], str(out))

    text = out.read_text(encoding="utf-8")
    assert text.splitlines()[0] == f"# Night Court run log, job {job['id']}"
    assert "supervisor: Omega" in text
    assert "job.resumed" in text and "runs_retained=7" in text
    assert "item.finished" in text and "elapsed=1.5s" in text
    assert result["path"] == os.path.abspath(str(out))
    assert result["written"] == 3
    assert result["last_event_id"] == int(store.events(job["id"])[-1]["id"])


def test_append_adds_a_section_and_since_id_skips_old_events(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job(str(tmp_path / "repo"), {}, 60)
    seed(store, job["id"])
    out = tmp_path / "night-shift.log"

    first = export_run_log(store, job["id"], str(out))
    store.add_event(job["id"], "report", None, None, "job.run.end", "completed", {})
    second = export_run_log(store, job["id"], str(out), append=True,
                            since_id=first["last_event_id"])

    text = out.read_text(encoding="utf-8")
    assert text.count("# Night Court run log") == 2
    assert "job.run.end" in text.rstrip().splitlines()[-1]
    assert second["written"] == 1
    assert second["last_event_id"] > first["last_event_id"]


def test_since_id_past_the_end_writes_no_event_lines(tmp_path):
    store = make_store(tmp_path)
    job = store.create_job(str(tmp_path / "repo"), {}, 60)
    seed(store, job["id"])
    out = tmp_path / "empty.log"

    result = export_run_log(store, job["id"], str(out), since_id=10_000)

    assert result["written"] == 0
    assert result["last_event_id"] == 10_000
    assert "# Night Court run log" in out.read_text(encoding="utf-8")


def test_unknown_job_is_an_error(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(KeyError):
        export_run_log(store, "job-does-not-exist", str(tmp_path / "x.log"))


def test_cli_export_log_prints_the_result_as_json(tmp_path, monkeypatch, capsys):
    from helpers import make_config

    from nightcourt import cli

    cfg = make_config(tmp_path, tmp_path / "repo")
    monkeypatch.setattr(cli, "load_config", lambda path: cfg)
    store = Store(os.path.join(cfg.state_dir, "state.sqlite3"))
    job = store.create_job(str(tmp_path / "repo"), {}, 60)
    seed(store, job["id"])
    out = tmp_path / "cli.log"

    import argparse

    code = cli.cmd_export_log(argparse.Namespace(
        config=None, job_id=job["id"], out=str(out), append=False, since_id=0))

    printed = capsys.readouterr().out
    assert code == 0
    assert '"written": 3' in printed
    assert out.exists()
