"""Durable state store (SQLite).

The whole point of Night Court is a six-hour job that survives being killed, so
state is written after every meaningful operation and every mutation is its own
transaction. Nothing that matters lives only in memory.

Tables:
  jobs            one row per run of the crew
  items           the work queue; one row per unit of work
  runs            every test-command execution, with its outcomes
  patches         proposed/applied/reverted patches, one per attempt
  classifications Judge's verdict per test
  events          structured log mirror (the JSONL file is the other copy)
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections.abc import Iterable
from contextlib import contextmanager
from typing import Any

from .logs import now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,
    repo_path       TEXT NOT NULL,
    worktree_path   TEXT,
    branch          TEXT,
    base_commit     TEXT,
    config_json     TEXT NOT NULL,
    phase           TEXT NOT NULL DEFAULT 'scout',
    status          TEXT NOT NULL DEFAULT 'running',
    stop_requested  INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    started_at      TEXT,
    stopped_at      TEXT,
    finished_at     TEXT,
    active_seconds  REAL NOT NULL DEFAULT 0,
    max_duration_s  INTEGER NOT NULL,
    pr_url          TEXT,
    note            TEXT
);

CREATE TABLE IF NOT EXISTS items (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    id           TEXT NOT NULL UNIQUE,
    job_id       TEXT NOT NULL,
    kind         TEXT NOT NULL,
    test_id      TEXT,
    dedupe_key   TEXT NOT NULL,
    payload_json TEXT,
    status       TEXT NOT NULL DEFAULT 'pending',
    attempts     INTEGER NOT NULL DEFAULT 0,
    result_json  TEXT,
    error        TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    UNIQUE (job_id, dedupe_key)
);

CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id        TEXT NOT NULL,
    item_id       TEXT,
    run_number    INTEGER,
    seed          INTEGER,
    order_mode    TEXT,
    scope         TEXT,
    tests_json    TEXT,
    started_at    TEXT,
    ended_at      TEXT,
    duration_s    REAL,
    exit_code     INTEGER,
    timed_out     INTEGER,
    pass_count    INTEGER,
    failure_count INTEGER,
    outcomes_json TEXT,
    stdout_tail   TEXT,
    stderr_tail   TEXT,
    command_json  TEXT,
    results_path  TEXT
);

CREATE TABLE IF NOT EXISTS patches (
    id             TEXT PRIMARY KEY,
    job_id         TEXT NOT NULL,
    item_id        TEXT,
    test_id        TEXT NOT NULL,
    file_path      TEXT NOT NULL,
    strategy       TEXT,
    rationale      TEXT,
    diff           TEXT,
    file_sha_before TEXT,
    file_sha_after TEXT,
    head_before    TEXT,
    status         TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS classifications (
    job_id       TEXT NOT NULL,
    test_id      TEXT NOT NULL,
    label        TEXT,
    confidence   REAL,
    rationale    TEXT,
    evidence_json TEXT,
    created_at   TEXT,
    PRIMARY KEY (job_id, test_id)
);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id     TEXT,
    ts         TEXT,
    phase      TEXT,
    item_id    TEXT,
    test_id    TEXT,
    action     TEXT,
    outcome    TEXT,
    detail_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_items_job_status ON items (job_id, status, kind);
CREATE INDEX IF NOT EXISTS idx_runs_job ON runs (job_id, test_id_hint);
CREATE INDEX IF NOT EXISTS idx_events_job ON events (job_id, id);
"""

# `test_id_hint` is not a column; index creation for runs is done below against
# a real column to keep the schema honest.
SCHEMA = SCHEMA.replace("CREATE INDEX IF NOT EXISTS idx_runs_job ON runs (job_id, test_id_hint);",
                        "CREATE INDEX IF NOT EXISTS idx_runs_job ON runs (job_id, scope);")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class Store:
    def __init__(self, path: str):
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(path, isolation_level=None, timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns introduced after a database was first created."""
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(patches)")}
        for column in ("file_sha_after", "head_before"):
            if column not in columns:
                self.conn.execute(f"ALTER TABLE patches ADD COLUMN {column} TEXT")

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    @contextmanager
    def tx(self):
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    # ------------------------------------------------------------------ jobs
    def create_job(self, repo_path: str, config: dict, max_duration_s: int,
                   worktree_path: str | None = None, branch: str | None = None,
                   base_commit: str | None = None) -> dict:
        job_id = new_id("job")
        ts = now_iso()
        with self.tx() as c:
            c.execute(
                "INSERT INTO jobs (id, repo_path, worktree_path, branch, base_commit, config_json,"
                " phase, status, created_at, started_at, active_seconds, max_duration_s)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,0,?)",
                (job_id, repo_path, worktree_path, branch, base_commit,
                 json.dumps(config, sort_keys=True), "scout", "running", ts, ts, max_duration_s),
            )
        return self.get_job(job_id)  # type: ignore[return-value]

    def get_job(self, job_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def list_jobs(self, limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def latest_job(self) -> dict | None:
        row = self.conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def update_job(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        allowed = {
            "phase", "status", "stop_requested", "stopped_at", "finished_at",
            "active_seconds", "worktree_path", "branch", "base_commit", "pr_url", "note",
        }
        bad = set(fields) - allowed
        if bad:
            raise ValueError(f"cannot update job fields: {sorted(bad)}")
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self.tx() as c:
            c.execute(f"UPDATE jobs SET {sets} WHERE id = ?", (*fields.values(), job_id))

    def add_active_seconds(self, job_id: str, seconds: float) -> float:
        with self.tx() as c:
            c.execute(
                "UPDATE jobs SET active_seconds = active_seconds + ? WHERE id = ?",
                (max(0.0, seconds), job_id),
            )
        job = self.get_job(job_id)
        return float(job["active_seconds"]) if job else 0.0

    def request_stop(self, job_id: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE jobs SET stop_requested = 1 WHERE id = ?", (job_id,))

    def stop_requested(self, job_id: str) -> bool:
        row = self.conn.execute("SELECT stop_requested FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return bool(row and row["stop_requested"])

    # ----------------------------------------------------------------- items
    def enqueue(self, job_id: str, kind: str, dedupe_key: str,
                test_id: str | None = None, payload: dict | None = None) -> bool:
        """Insert a work item if it is not already queued. Returns True if new."""
        ts = now_iso()
        item_id = new_id("item")
        try:
            with self.tx() as c:
                c.execute(
                    "INSERT INTO items (id, job_id, kind, test_id, dedupe_key, payload_json,"
                    " status, attempts, created_at, updated_at) VALUES (?,?,?,?,?,?,?,0,?,?)",
                    (item_id, job_id, kind, test_id, dedupe_key,
                     json.dumps(payload or {}, sort_keys=True), "pending", ts, ts),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def claim_next(self, job_id: str, kinds: Iterable[str]) -> dict | None:
        kinds = list(kinds)
        if not kinds:
            return None
        placeholders = ",".join("?" for _ in kinds)
        with self.tx() as c:
            row = c.execute(
                f"SELECT * FROM items WHERE job_id = ? AND status = 'pending'"
                f" AND kind IN ({placeholders}) ORDER BY seq LIMIT 1",
                (job_id, *kinds),
            ).fetchone()
            if row is None:
                return None
            c.execute(
                "UPDATE items SET status = 'running', attempts = attempts + 1, updated_at = ?"
                " WHERE id = ?",
                (now_iso(), row["id"]),
            )
            out = dict(row)
        out["status"] = "running"
        out["attempts"] = int(out["attempts"]) + 1
        return out

    def finish_item(self, item_id: str, result: dict | None = None,
                    status: str = "done", error: str | None = None) -> None:
        with self.tx() as c:
            c.execute(
                "UPDATE items SET status = ?, result_json = ?, error = ?, updated_at = ?"
                " WHERE id = ?",
                (status, json.dumps(result, sort_keys=True, default=str) if result is not None else None,
                 error, now_iso(), item_id),
            )

    def get_item(self, item_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None

    def items(self, job_id: str, kind: str | None = None,
              status: str | None = None) -> list[dict]:
        sql = "SELECT * FROM items WHERE job_id = ?"
        args: list[Any] = [job_id]
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        if status:
            sql += " AND status = ?"
            args.append(status)
        sql += " ORDER BY seq"
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def item_counts(self, job_id: str) -> dict[str, dict[str, int]]:
        rows = self.conn.execute(
            "SELECT kind, status, COUNT(*) AS n FROM items WHERE job_id = ? GROUP BY kind, status",
            (job_id,),
        ).fetchall()
        out: dict[str, dict[str, int]] = {}
        for r in rows:
            out.setdefault(r["kind"], {})[r["status"]] = r["n"]
        return out

    def recover_interrupted(self, job_id: str) -> int:
        """Requeue items left 'running' by a killed process. Safe to repeat."""
        with self.tx() as c:
            rows = c.execute(
                "SELECT id FROM items WHERE job_id = ? AND status = 'running'", (job_id,)
            ).fetchall()
            for r in rows:
                c.execute(
                    "UPDATE items SET status = 'pending', error = 'interrupted', updated_at = ?"
                    " WHERE id = ?",
                    (now_iso(), r["id"]),
                )
        return len(rows)

    def requeue_failed(self, job_id: str, kind: str, max_attempts: int = 2) -> int:
        with self.tx() as c:
            rows = c.execute(
                "SELECT id, attempts FROM items WHERE job_id = ? AND kind = ? AND status = 'failed'",
                (job_id, kind),
            ).fetchall()
            n = 0
            for r in rows:
                if int(r["attempts"]) < max_attempts:
                    c.execute(
                        "UPDATE items SET status = 'pending', updated_at = ? WHERE id = ?",
                        (now_iso(), r["id"]),
                    )
                    n += 1
        return n

    # ------------------------------------------------------------------ runs
    def add_run(self, job_id: str, item_id: str | None, run: dict) -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO runs (job_id, item_id, run_number, seed, order_mode, scope, tests_json,"
                " started_at, ended_at, duration_s, exit_code, timed_out, pass_count, failure_count,"
                " outcomes_json, stdout_tail, stderr_tail, command_json, results_path)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    job_id, item_id, run.get("run_number"), run.get("seed"),
                    run.get("order_mode"), run.get("scope"),
                    json.dumps(run.get("tests") or []),
                    run.get("started_at"), run.get("ended_at"), run.get("duration_s"),
                    run.get("exit_code"), 1 if run.get("timed_out") else 0,
                    run.get("pass_count"), run.get("failure_count"),
                    json.dumps(run.get("outcomes") or [], sort_keys=True),
                    run.get("stdout_tail"), run.get("stderr_tail"),
                    json.dumps(run.get("command") or []), run.get("results_path"),
                ),
            )
            return int(cur.lastrowid)

    def runs(self, job_id: str, item_id: str | None = None) -> list[dict]:
        if item_id:
            rows = self.conn.execute(
                "SELECT * FROM runs WHERE job_id = ? AND item_id = ? ORDER BY id",
                (job_id, item_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM runs WHERE job_id = ? ORDER BY id", (job_id,)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["outcomes"] = json.loads(d.pop("outcomes_json") or "[]")
            out.append(d)
        return out

    def run_count(self, job_id: str) -> int:
        row = self.conn.execute("SELECT COUNT(*) AS n FROM runs WHERE job_id = ?", (job_id,)).fetchone()
        return int(row["n"]) if row else 0

    # --------------------------------------------------------------- patches
    def add_patch(self, job_id: str, item_id: str | None, proposal: dict,
                  status: str = "proposed") -> str:
        patch_id = new_id("patch")
        ts = now_iso()
        with self.tx() as c:
            c.execute(
                "INSERT INTO patches (id, job_id, item_id, test_id, file_path, strategy, rationale,"
                " diff, file_sha_before, file_sha_after, head_before, status, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (patch_id, job_id, item_id, proposal["test_id"], proposal["file_path"],
                 proposal.get("strategy"), proposal.get("rationale"), proposal.get("diff"),
                 proposal.get("file_sha_before"), proposal.get("file_sha_after"),
                 proposal.get("head_before"), status, ts, ts),
            )
        return patch_id

    def update_patch(self, patch_id: str, status: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE patches SET status = ?, updated_at = ? WHERE id = ?",
                      (status, now_iso(), patch_id))

    def patches(self, job_id: str, test_id: str | None = None) -> list[dict]:
        if test_id:
            rows = self.conn.execute(
                "SELECT * FROM patches WHERE job_id = ? AND test_id = ? ORDER BY created_at",
                (job_id, test_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM patches WHERE job_id = ? ORDER BY created_at", (job_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------- classifications
    def upsert_classification(self, job_id: str, cls: dict) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO classifications (job_id, test_id, label, confidence, rationale,"
                " evidence_json, created_at) VALUES (?,?,?,?,?,?,?)"
                " ON CONFLICT(job_id, test_id) DO UPDATE SET label=excluded.label,"
                " confidence=excluded.confidence, rationale=excluded.rationale,"
                " evidence_json=excluded.evidence_json, created_at=excluded.created_at",
                (job_id, cls["test_id"], cls["label"], cls["confidence"], cls["rationale"],
                 json.dumps(cls.get("evidence") or {}, sort_keys=True), now_iso()),
            )

    def classifications(self, job_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM classifications WHERE job_id = ? ORDER BY test_id", (job_id,)
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["evidence"] = json.loads(d.pop("evidence_json") or "{}")
            out.append(d)
        return out

    # ---------------------------------------------------------------- events
    def add_event(self, job_id: str | None, phase: str | None, item_id: str | None,
                  test_id: str | None, action: str, outcome: str | None,
                  detail: dict | None) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO events (job_id, ts, phase, item_id, test_id, action, outcome, detail_json)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (job_id, now_iso(), phase, item_id, test_id, action, outcome,
                 json.dumps(detail or {}, sort_keys=True, default=str)),
            )

    def events(self, job_id: str, limit: int = 500) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE job_id = ? ORDER BY id LIMIT ?", (job_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]
