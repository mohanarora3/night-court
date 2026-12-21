"""Persisting one test-command execution into the durable store."""

from __future__ import annotations

from .models import RunResult


def record_run(store, job_id: str, item_id: str | None, result: RunResult,
               run_number: int | None = None, tests: list[str] | None = None) -> int:
    return store.add_run(
        job_id,
        item_id,
        {
            "run_number": run_number,
            "seed": result.seed,
            "order_mode": result.order_mode,
            "scope": result.scope,
            "tests": tests or [o.test_id for o in result.outcomes],
            "started_at": getattr(result, "started_at", None),
            "ended_at": getattr(result, "ended_at", None),
            "duration_s": round(result.duration_s, 4),
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "pass_count": len(result.passed),
            "failure_count": len(result.failed),
            "outcomes": [o.to_dict() for o in result.outcomes],
            "stdout_tail": result.stdout_tail,
            "stderr_tail": result.stderr_tail,
            "command": result.command,
            "results_path": result.results_path,
        },
    )
