"""Core data types for Night Court.

Everything here is plain data so it can be serialised into the durable state
store, written into structured logs, and unit tested without side effects.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# Phases of a job, in order. The controller only moves forward.
PHASES = ("scout", "judge", "fix", "verify", "report", "done")

# Work item kinds.
KIND_SCOUT_SAMPLE = "scout_sample"
KIND_JUDGE_PROBE = "judge_probe"
KIND_FIX = "fix"
KIND_VERIFY = "verify"
KIND_REPORT = "report"

ITEM_STATUS_PENDING = "pending"
ITEM_STATUS_RUNNING = "running"
ITEM_STATUS_DONE = "done"
ITEM_STATUS_FAILED = "failed"
ITEM_STATUS_INTERRUPTED = "interrupted"
ITEM_STATUS_SKIPPED = "skipped"

# Classification labels produced by Judge.
LABEL_FLAKY = "flaky"
LABEL_REAL_BUG = "real_bug"
LABEL_ENVIRONMENT = "environment"
LABEL_UNCERTAIN = "uncertain"

# Disposition after Bailiff (or after Fixer declines to act).
DISP_VERIFIED = "fixed_verified"
DISP_QUARANTINED = "quarantined"
DISP_REAL_BUG_FLAGGED = "real_bug_flagged"
DISP_ENVIRONMENT_FLAGGED = "environment_flagged"
DISP_UNCERTAIN_FLAGGED = "uncertain_flagged"


@dataclass
class TestOutcome:
    """One test's result inside one run."""

    __test__ = False  # not a pytest test class

    test_id: str
    outcome: str  # passed | failed | error | skipped
    duration_s: float = 0.0
    failure_kind: str | None = None  # assertion | timeout | network | error
    failure_text: str | None = None

    def to_dict(self) -> dict:
        return {
            "test_id": self.test_id,
            "outcome": self.outcome,
            "duration_s": round(self.duration_s, 4),
            "failure_kind": self.failure_kind,
            "failure_text": self.failure_text,
        }

    @classmethod
    def from_dict(cls, d: dict) -> TestOutcome:
        return cls(
            test_id=d["test_id"],
            outcome=d["outcome"],
            duration_s=float(d.get("duration_s") or 0.0),
            failure_kind=d.get("failure_kind"),
            failure_text=d.get("failure_text"),
        )


@dataclass
class RunResult:
    """The result of one execution of the test command."""

    exit_code: int
    timed_out: bool
    duration_s: float
    order_mode: str
    seed: int | None
    scope: str  # suite | subset
    outcomes: list[TestOutcome] = field(default_factory=list)
    command: list[str] = field(default_factory=list)
    stdout_tail: str = ""
    stderr_tail: str = ""
    results_path: str | None = None
    collected: int = 0

    @property
    def failed(self) -> list[TestOutcome]:
        return [o for o in self.outcomes if o.outcome in ("failed", "error")]

    @property
    def passed(self) -> list[TestOutcome]:
        return [o for o in self.outcomes if o.outcome == "passed"]

    def outcome_for(self, test_id: str) -> TestOutcome | None:
        for o in self.outcomes:
            if o.test_id == test_id:
                return o
        return None

    def to_dict(self) -> dict:
        return {
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "duration_s": round(self.duration_s, 4),
            "order_mode": self.order_mode,
            "seed": self.seed,
            "scope": self.scope,
            "collected": self.collected,
            "command": self.command,
            "results_path": self.results_path,
            "outcomes": [o.to_dict() for o in self.outcomes],
            "stdout_tail": self.stdout_tail,
            "stderr_tail": self.stderr_tail,
        }

    @classmethod
    def from_dict(cls, d: dict) -> RunResult:
        return cls(
            exit_code=int(d.get("exit_code") or 0),
            timed_out=bool(d.get("timed_out")),
            duration_s=float(d.get("duration_s") or 0.0),
            order_mode=d.get("order_mode") or "as-is",
            seed=d.get("seed"),
            scope=d.get("scope") or "suite",
            outcomes=[TestOutcome.from_dict(o) for o in d.get("outcomes") or []],
            command=list(d.get("command") or []),
            stdout_tail=d.get("stdout_tail") or "",
            stderr_tail=d.get("stderr_tail") or "",
            results_path=d.get("results_path"),
            collected=int(d.get("collected") or 0),
        )


@dataclass
class Classification:
    test_id: str
    label: str
    confidence: float
    rationale: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "test_id": self.test_id,
            "label": self.label,
            "confidence": round(self.confidence, 3),
            "rationale": self.rationale,
            "evidence": self.evidence,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Classification:
        return cls(
            test_id=d["test_id"],
            label=d["label"],
            confidence=float(d.get("confidence") or 0.0),
            rationale=d.get("rationale") or "",
            evidence=d.get("evidence") or {},
        )


@dataclass
class PatchProposal:
    test_id: str
    file_path: str
    strategy: str
    rationale: str
    diff: str
    new_content: str
    file_sha_before: str

    def to_dict(self) -> dict:
        return {
            "test_id": self.test_id,
            "file_path": self.file_path,
            "strategy": self.strategy,
            "rationale": self.rationale,
            "diff": self.diff,
            "file_sha_before": self.file_sha_before,
        }


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, default=str)
