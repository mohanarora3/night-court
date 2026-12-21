"""Human-readable run report.

Everything in the report comes from the durable store, so a report generated
after a crash shows exactly what was recorded before it, with nothing invented.
"""

from __future__ import annotations

import json
import os

from .models import (
    DISP_ENVIRONMENT_FLAGGED,
    DISP_QUARANTINED,
    DISP_REAL_BUG_FLAGGED,
    DISP_UNCERTAIN_FLAGGED,
    DISP_VERIFIED,
    KIND_FIX,
    KIND_SCOUT_SAMPLE,
    KIND_VERIFY,
    TestOutcome,
)
from .parser import summarise_outcomes


def _scout_table(store, job_id: str) -> dict[str, dict]:
    outcomes: list[TestOutcome] = []
    for item in store.items(job_id, kind=KIND_SCOUT_SAMPLE, status="done"):
        for run in store.runs(job_id, item_id=item["id"]):
            for raw in run["outcomes"]:
                outcomes.append(TestOutcome.from_dict(raw))
    return summarise_outcomes(outcomes)


def _item_results(store, job_id: str, kind: str) -> list[dict]:
    out = []
    for item in store.items(job_id, kind=kind):
        if not item.get("result_json"):
            continue
        try:
            result = json.loads(item["result_json"])
        except json.JSONDecodeError:
            continue
        result["_item_id"] = item["id"]
        result["_status"] = item["status"]
        out.append(result)
    return out


def _fence(text: str, lang: str = "") -> str:
    text = (text or "").rstrip()
    return f"```{lang}\n{text}\n```"


def build_report(store, job_id: str, report_dir: str) -> dict:
    job = store.get_job(job_id)
    if job is None:
        raise KeyError(f"unknown job: {job_id}")
    os.makedirs(report_dir, exist_ok=True)

    table = _scout_table(store, job_id)
    classifications = store.classifications(job_id)
    patches = store.patches(job_id)
    fix_results = _item_results(store, job_id, KIND_FIX)
    verify_results = _item_results(store, job_id, KIND_VERIFY)
    config = json.loads(job["config_json"] or "{}")

    verified = [r for r in verify_results if r.get("disposition") == DISP_VERIFIED]
    quarantined = [r for r in verify_results if r.get("disposition") == DISP_QUARANTINED]
    flagged = [
        r for r in fix_results
        if r.get("disposition") in (DISP_REAL_BUG_FLAGGED, DISP_ENVIRONMENT_FLAGGED,
                                    DISP_UNCERTAIN_FLAGGED)
    ]

    lines: list[str] = []
    add = lines.append
    add(f"# Night Court run report: {job_id}")
    add("")
    add(f"- Status: **{job['status']}** (phase `{job['phase']}`)")
    add(f"- Repository: `{job['repo_path']}`")
    add(f"- Isolated worktree: `{job['worktree_path']}`")
    add(f"- Branch: `{job['branch']}`")
    add(f"- Base revision: `{str(job['base_commit'])[:12]}`")
    add(f"- Created: {job['created_at']}")
    add(f"- Started: {job['started_at'] or 'not started'}")
    add(f"- Stopped: {job['stopped_at'] or '-'}")
    add(f"- Finished: {job['finished_at'] or '-'}")
    add(f"- Total active duration: {float(job['active_seconds']):.1f}s "
        f"(budget {job['max_duration_s']}s)")
    add(f"- Test-command runs recorded: {store.run_count(job_id)}")
    add("- Mode: local (no external service executed this job)")
    if job.get("pr_url"):
        add(f"- Pull request: {job['pr_url']}")
    add("")

    add("## Configuration actually used")
    add("")
    keys = ["test_command", "runner", "sample_runs", "judge_isolated_runs",
            "judge_in_suite_runs", "seed_variants", "verify_repetitions",
            "per_test_timeout_s", "whole_run_timeout_s", "max_duration_s",
            "allow_real_bug_fixes", "open_pull_request", "duty_cycle_s"]
    for key in keys:
        add(f"- `{key}`: `{config.get(key)}`")
    add(f"- `fixer.strategies`: `{config.get('fixer', {}).get('strategies')}`")
    add("")

    add("## Tests sampled (whole-suite runs)")
    add("")
    if not table:
        add("_No completed sample runs._")
    else:
        add("| test | runs | pass | fail | fail rate | mean s | max s |")
        add("| --- | --- | --- | --- | --- | --- | --- |")
        for test_id, row in sorted(table.items()):
            fails = row["failed"] + row["error"]
            add(f"| `{test_id}` | {row['runs']} | {row['passed']} | {fails} | "
                f"{row['fail_rate']:.2f} | {row['mean_duration_s']:.3f} | "
                f"{row['max_duration_s']:.3f} |")
    add("")

    add("## Classifications")
    add("")
    if not classifications:
        add("_No candidates were classified._")
    for cls in classifications:
        add(f"### `{cls['test_id']}`: {cls['label']} (confidence {cls['confidence']:.2f})")
        add("")
        add(cls["rationale"])
        add("")
        evidence = cls.get("evidence") or {}
        if evidence:
            add(_fence(json.dumps(evidence, indent=1, sort_keys=True), "json"))
            add("")

    add("## Patches")
    add("")
    if not patches:
        add("_No patches were proposed._")
    for patch in patches:
        add(f"### `{patch['test_id']}` via `{patch['strategy']}`: {patch['status']}")
        add("")
        add(patch["rationale"] or "")
        add("")
        add(_fence(patch["diff"] or "", "diff"))
        add("")

    add("## Verification")
    add("")
    if not verify_results:
        add("_No verification ran._")
    for res in verify_results:
        add(f"- `{res.get('test_id')}`: **{res.get('disposition')}**"
            + (f", {res.get('repetitions')} randomised repetitions" if res.get("repetitions") else "")
            + (f", commit `{str(res.get('commit'))[:12]}`" if res.get("commit") else ""))
        if res.get("reason"):
            add(f"  - {res['reason']}")
        if res.get("failure_sample"):
            add(f"  - first failure: `{res['failure_sample'].splitlines()[0][:200]}`")
    add("")

    add("## Reverted or quarantined")
    add("")
    if not quarantined:
        add("_Nothing was quarantined._")
    for res in quarantined:
        add(f"- `{res.get('test_id')}`: {res.get('reason')}"
            + (" (patch reverted)" if res.get("reverted") else ""))
    add("")

    add("## Flagged for a human (not patched)")
    add("")
    if not flagged:
        add("_Nothing was flagged._")
    for res in flagged:
        add(f"- `{res.get('test_id')}`: {res.get('disposition')} at confidence "
            f"{res.get('confidence')}. {res.get('reason')}")
    add("")

    add("## Job timeline (state transitions)")
    add("")
    for event in store.events(job_id):
        if event["action"] in (
            "job.started", "job.run.begin", "job.run.end", "job.resumed",
            "job.stop_requested", "phase.advanced", "job.resume.worktree_recreated",
        ):
            add(f"- `{event['ts']}` {event['action']}"
                + (f" ({event['outcome']})" if event["outcome"] else ""))
    add("")

    add("## What is real here, and what is not")
    add("")
    add("Real, produced by this run: the sample runs, probe runs, classifications, patch, "
        "verification repetitions, state rows, and the structured log file.")
    add("")
    add("Not claimed: any Future AGI Omega run, any Tirion headless run, any SonarQube "
        "analysis, any pull request. Those adapters report `unavailable` in `nightcourt "
        "doctor` and no log line represents them as live. See docs/integrations.md.")
    add("")

    markdown = "\n".join(lines)
    report_path = os.path.join(report_dir, f"job-{job_id}.md")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(markdown + "\n")

    summary = {
        "job_id": job_id,
        "status": job["status"],
        "phase": job["phase"],
        "report_path": os.path.abspath(report_path),
        "tests_sampled": len(table),
        "candidates": [c["test_id"] for c in classifications],
        "classifications": {c["test_id"]: c["label"] for c in classifications},
        "patches": [{"test_id": p["test_id"], "strategy": p["strategy"], "status": p["status"]}
                    for p in patches],
        "verified": [r.get("test_id") for r in verified],
        "quarantined": [r.get("test_id") for r in quarantined],
        "flagged": [{"test_id": r.get("test_id"), "disposition": r.get("disposition")}
                    for r in flagged],
        "runs": store.run_count(job_id),
        "active_seconds": round(float(job["active_seconds"]), 1),
        "pr_url": job.get("pr_url"),
    }
    json_path = os.path.join(report_dir, f"job-{job_id}.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, sort_keys=True)
        fh.write("\n")
    summary["summary_path"] = os.path.abspath(json_path)
    return summary


def export_run_log(store, job_id: str, out_path: str, append: bool = False,
                   since_id: int = 0) -> dict:
    """Write a plain timestamped run log (the shape a submission asks for).

    One line per recorded event: local time, phase, action, outcome and the
    item or test it belongs to. Nothing is invented; it is the event table.
    """
    job = store.get_job(job_id)
    if job is None:
        raise KeyError(f"unknown job: {job_id}")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    lines = [
        f"# Night Court run log, job {job_id}",
        f"# repo {job['repo_path']} branch {job['branch']} base {str(job['base_commit'])[:12]}",
        "# crew execution: local durable queue; supervisor: Omega (runs/omega-supervisor.log)",
        f"# status {job['status']} phase {job['phase']} active {float(job['active_seconds']):.1f}s",
        "",
    ]
    events = [e for e in store.events(job_id, limit=100000) if int(e["id"]) > since_id]
    for event in events:
        ts = (event.get("ts") or "")[11:19]
        subject = event.get("test_id") or event.get("item_id") or "-"
        detail = json.loads(event.get("detail_json") or "{}")
        extra = ""
        if event["action"] == "job.resumed":
            extra = f" interrupted_requeued={detail.get('interrupted_items_requeued')}" \
                    f" runs_retained={detail.get('runs_retained')}"
        elif event["action"] == "item.finished":
            extra = f" elapsed={detail.get('elapsed_s')}s active={detail.get('active_seconds')}s"
        lines.append(
            f"{ts} {event.get('phase') or '-':<7} {event['action']:<24} "
            f"{event.get('outcome') or '-':<14} {subject}{extra}"
        )
    mode = "a" if append else "w"
    with open(out_path, mode, encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return {
        "path": os.path.abspath(out_path),
        "last_event_id": int(events[-1]["id"]) if events else since_id,
        "written": len(events),
    }
