"""Structured, timestamped logging.

Two sinks, one record: a JSON Lines file per job and a row in the durable
`events` table. Both carry job id, item id, phase, action, outcome and an
evidence reference, so the log can be replayed next to the state.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from .redact import redact_obj


def now_iso() -> str:
    """Local time with offset, second precision (matches the user's clock)."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class StructuredLogger:
    def __init__(self, job_id: str, log_dir: str, store=None):
        self.job_id = job_id
        self.log_dir = log_dir
        self.store = store
        os.makedirs(log_dir, exist_ok=True)
        self.path = os.path.join(log_dir, f"job-{job_id}.jsonl")

    def log(
        self,
        action: str,
        *,
        phase: str | None = None,
        item_id: str | None = None,
        test_id: str | None = None,
        outcome: str | None = None,
        detail: dict[str, Any] | None = None,
        level: str = "info",
    ) -> dict:
        record = {
            "ts": now_iso(),
            "job_id": self.job_id,
            "phase": phase,
            "item_id": item_id,
            "test_id": test_id,
            "action": action,
            "outcome": outcome,
            "level": level,
            "detail": redact_obj(detail or {}),
        }
        line = json.dumps(record, sort_keys=True, default=str)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        if self.store is not None:
            self.store.add_event(
                job_id=self.job_id,
                phase=phase,
                item_id=item_id,
                test_id=test_id,
                action=action,
                outcome=outcome,
                detail=record["detail"],
            )
        return record

    def info(self, action: str, **kw) -> dict:
        return self.log(action, **kw)

    def warn(self, action: str, **kw) -> dict:
        kw.setdefault("level", "warning")
        return self.log(action, **kw)

    def error(self, action: str, **kw) -> dict:
        kw.setdefault("level", "error")
        return self.log(action, **kw)
