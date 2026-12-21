"""Result parsing and failure-signature classification.

Two input formats:
  * Night Court's own results JSON, written by `nightcourt.ordering_plugin`
    (the default; exact node ids, durations and failure text).
  * JUnit XML, for repos where a custom test command is configured and our
    pytest plugin cannot be loaded.

Failure kinds are derived from the failure text only, so the classification is
inspectable and testable in isolation.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET

from .models import TestOutcome

TIMEOUT_PATTERNS = [
    r"(?i)nightcourt per-test timeout",
    r"(?i)\btimed?\s*out\b",
    r"(?i)\btimeout(error)?\b",
    r"(?i)\bdeadline exceeded\b",
    r"(?i)exceeded .* (time|duration)",
]

NETWORK_PATTERNS = [
    r"(?i)connection(refused|reset|aborted)?error",
    r"(?i)\bsocket\.(timeout|gaierror|error)\b",
    r"(?i)temporary failure in name resolution",
    r"(?i)network is unreachable",
    r"(?i)\burlopen error\b",
    r"(?i)\bEAI_AGAIN\b",
    r"(?i)\brequests\.exceptions\.",
    r"(?i)\bHTTPError\b",
    r"(?i)\bErrno (101|110|111)\b",
]

ASSERTION_PATTERNS = [
    r"AssertionError",
    r"(?m)^\s*assert ",
    r"(?m)^E\s+assert ",
]

# A timing *signature* in the message: the failure talks about a wait, a
# deadline or elapsed time. Used by Judge as evidence, never on its own.
TIMING_SIGNATURE_PATTERNS = [
    r"(?i)\bnot finished\b",
    r"(?i)\bnot (yet )?(done|complete|completed|ready)\b",
    r"(?i)\bafter \d+(\.\d+)?\s*(ms|milliseconds?|s|sec|secs|seconds?)\b",
    r"(?i)\belapsed\b",
    r"(?i)\bwait(ed|ing)?\b",
    r"(?i)\brace\b",
    r"(?i)\bstill running\b",
]

_TIMEOUT_RE = [re.compile(p) for p in TIMEOUT_PATTERNS]
_NETWORK_RE = [re.compile(p) for p in NETWORK_PATTERNS]
_ASSERTION_RE = [re.compile(p) for p in ASSERTION_PATTERNS]
_TIMING_RE = [re.compile(p) for p in TIMING_SIGNATURE_PATTERNS]


def classify_failure_kind(text: str | None) -> str | None:
    """Map a failure's text to one of timeout / network / assertion / error."""
    if not text:
        return None
    for rx in _TIMEOUT_RE:
        if rx.search(text):
            return "timeout"
    for rx in _NETWORK_RE:
        if rx.search(text):
            return "network"
    for rx in _ASSERTION_RE:
        if rx.search(text):
            return "assertion"
    return "error"


def has_timing_signature(text: str | None) -> bool:
    if not text:
        return False
    return any(rx.search(text) for rx in _TIMING_RE)


def parse_results_json(path: str) -> tuple[list[TestOutcome], dict]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    outcomes: list[TestOutcome] = []
    for entry in data.get("tests") or []:
        text = entry.get("failure_text")
        outcomes.append(
            TestOutcome(
                test_id=entry["nodeid"],
                outcome=entry.get("outcome") or "passed",
                duration_s=float(entry.get("duration") or 0.0),
                failure_kind=classify_failure_kind(text) if entry.get("outcome") in ("failed", "error") else None,
                failure_text=(text or None),
            )
        )
    meta = {
        "order": data.get("order") or [],
        "seed": data.get("seed"),
        "collected": data.get("collected") or len(outcomes),
        "exitstatus": data.get("exitstatus"),
    }
    return outcomes, meta


def _junit_nodeid(classname: str, name: str) -> str:
    """Rebuild a pytest node id from JUnit's classname/name pair."""
    if not classname:
        return name
    parts = classname.split(".")
    # Find the longest dotted prefix that looks like a module path.
    for i in range(len(parts), 0, -1):
        candidate = "/".join(parts[:i])
        rest = parts[i:]
        if rest:
            return f"{candidate}.py::" + "::".join(rest + [name])
        return f"{candidate}.py::{name}"
    return name


def parse_junit(path: str) -> tuple[list[TestOutcome], dict]:
    tree = ET.parse(path)
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    outcomes: list[TestOutcome] = []
    for suite in suites:
        for case in suite.iter("testcase"):
            classname = case.get("classname") or ""
            name = case.get("name") or ""
            nodeid = case.get("nodeid") or _junit_nodeid(classname, name)
            duration = float(case.get("time") or 0.0)
            failure = case.find("failure")
            error = case.find("error")
            skipped = case.find("skipped")
            node = failure if failure is not None else error
            if node is not None:
                text = (node.get("message") or "") + "\n" + (node.text or "")
                outcomes.append(
                    TestOutcome(
                        test_id=nodeid,
                        outcome="failed" if failure is not None else "error",
                        duration_s=duration,
                        failure_kind=classify_failure_kind(text),
                        failure_text=text.strip()[:4000],
                    )
                )
            elif skipped is not None:
                outcomes.append(TestOutcome(test_id=nodeid, outcome="skipped", duration_s=duration))
            else:
                outcomes.append(TestOutcome(test_id=nodeid, outcome="passed", duration_s=duration))
    return outcomes, {"order": [o.test_id for o in outcomes], "collected": len(outcomes)}


def summarise_outcomes(outcomes: list[TestOutcome]) -> dict[str, dict]:
    """Aggregate per-test outcomes across runs into a per-test table."""
    table: dict[str, dict] = {}
    for o in outcomes:
        row = table.setdefault(
            o.test_id,
            {"runs": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0,
             "durations": [], "failure_kinds": {}, "failure_samples": []},
        )
        row["runs"] += 1
        if o.outcome in row:
            row[o.outcome] += 1
        if o.duration_s:
            row["durations"].append(o.duration_s)
        if o.failure_kind:
            row["failure_kinds"][o.failure_kind] = row["failure_kinds"].get(o.failure_kind, 0) + 1
        if o.failure_text and len(row["failure_samples"]) < 3:
            row["failure_samples"].append(o.failure_text[:1200])
    for row in table.values():
        durations = row["durations"]
        row["max_duration_s"] = max(durations) if durations else 0.0
        row["mean_duration_s"] = round(sum(durations) / len(durations), 4) if durations else 0.0
        row.pop("durations", None)
        row["fail_rate"] = round((row["failed"] + row["error"]) / row["runs"], 3) if row["runs"] else 0.0
    return table
