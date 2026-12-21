"""Parser and failure-signature tests."""

from nightcourt.models import TestOutcome
from nightcourt.parser import (
    classify_failure_kind,
    has_timing_signature,
    parse_junit,
    parse_results_json,
    summarise_outcomes,
)


def test_assertion_failure_is_assertion():
    assert classify_failure_kind("AssertionError: worker not finished") == "assertion"
    assert classify_failure_kind("E   assert 1 == 2") == "assertion"


def test_timeout_beats_assertion_when_both_present():
    text = "Failed: nightcourt per-test timeout after 30.0s\nAssertionError"
    assert classify_failure_kind(text) == "timeout"


def test_network_failure_is_network():
    text = "requests.exceptions.ConnectionError: Max retries exceeded"
    assert classify_failure_kind(text) == "network"


def test_unknown_failure_is_error():
    assert classify_failure_kind("KeyError: 'x'") == "error"
    assert classify_failure_kind(None) is None


def test_timing_signature_detection():
    assert has_timing_signature("worker not finished after 10ms")
    assert has_timing_signature("deadline exceeded while waiting")
    assert not has_timing_signature("discount rounding mismatch for total=1001")


def test_results_json_roundtrip(tmp_path):
    path = tmp_path / "results.json"
    path.write_text(
        '{"tests": [{"nodeid": "tests/test_a.py::test_x", "outcome": "failed",'
        ' "duration": 0.2, "failure_text": "AssertionError: nope"}],'
        ' "order": ["tests/test_a.py::test_x"], "seed": 7, "collected": 1}',
        encoding="utf-8",
    )
    outcomes, meta = parse_results_json(str(path))
    assert outcomes[0].test_id == "tests/test_a.py::test_x"
    assert outcomes[0].failure_kind == "assertion"
    assert meta["seed"] == 7


def test_junit_parsing(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.test_b" name="test_ok" time="0.1"/>'
        '<testcase classname="tests.test_b" name="test_bad" time="0.2">'
        '<failure message="AssertionError: boom">trace</failure></testcase>'
        '</testsuite></testsuites>',
        encoding="utf-8",
    )
    outcomes, meta = parse_junit(str(path))
    assert meta["collected"] == 2
    assert outcomes[0].outcome == "passed"
    assert outcomes[1].outcome == "failed"
    assert outcomes[1].failure_kind == "assertion"
    assert outcomes[1].test_id == "tests/test_b.py::test_bad"


def test_summarise_outcomes_computes_fail_rate():
    outcomes = [
        TestOutcome("t1", "passed"), TestOutcome("t1", "failed", failure_kind="assertion"),
        TestOutcome("t2", "passed"), TestOutcome("t2", "passed"),
    ]
    table = summarise_outcomes(outcomes)
    assert table["t1"]["fail_rate"] == 0.5
    assert table["t2"]["fail_rate"] == 0.0
    assert table["t1"]["failure_kinds"] == {"assertion": 1}
