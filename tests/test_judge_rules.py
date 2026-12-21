"""Judge classification rules, tested as a pure function."""

from nightcourt.judge import classify
from nightcourt.models import LABEL_ENVIRONMENT, LABEL_FLAKY, LABEL_REAL_BUG, LABEL_UNCERTAIN


def evidence(**overrides):
    base = {
        "test_id": "tests/test_x.py::test_y",
        "samples": {"runs": 6, "passes": 3, "fails": 3},
        "isolated": {"runs": 10, "passes": 10, "fails": 0, "outcomes": ["passed"] * 10},
        "in_suite": {"runs": 4, "passes": 1, "fails": 3, "outcomes": ["failed"] * 3 + ["passed"]},
        "seed_variants": [{"seed": 11, "outcome": "passed"}],
        "failure_kinds": {"assertion": 3},
        "failure_samples": ["AssertionError: expected 1 got 2"],
        "order_sensitive": True,
        "deterministic_isolated": True,
        "seed_variance": False,
        "input_dependent": True,
        "timing_signature": False,
        "network_signature": False,
    }
    base.update(overrides)
    return base


def test_order_sensitive_is_flaky():
    result = classify(evidence())
    assert result.label == LABEL_FLAKY
    assert result.confidence >= 0.7
    assert "isolated" in result.rationale


def test_timing_signature_with_variance_is_flaky():
    result = classify(evidence(
        order_sensitive=False,
        deterministic_isolated=False,
        timing_signature=True,
        failure_samples=["AssertionError: worker not finished after 10ms"],
    ))
    assert result.label == LABEL_FLAKY


def test_timing_signature_with_sample_variance_is_flaky_even_if_deterministic_isolated():
    result = classify(evidence(
        order_sensitive=False,
        deterministic_isolated=True,
        seed_variance=False,
        timing_signature=True,
        isolated={"runs": 10, "passes": 0, "fails": 10, "outcomes": ["failed"] * 10},
        in_suite={"runs": 4, "passes": 1, "fails": 3, "outcomes": ["failed"] * 3 + ["passed"]},
        failure_samples=["AssertionError: worker not finished after 10ms"],
    ))
    assert result.label == LABEL_FLAKY


def test_deterministic_input_dependent_value_assertion_is_real_bug():
    result = classify(evidence(
        order_sensitive=False,
        isolated={"runs": 10, "passes": 0, "fails": 10, "outcomes": ["failed"] * 10},
        in_suite={"runs": 4, "passes": 0, "fails": 4, "outcomes": ["failed"] * 4},
        failure_samples=["AssertionError: discount rounding mismatch for total=1001"],
    ))
    assert result.label == LABEL_REAL_BUG
    assert "deterministic" in result.rationale


def test_network_only_failures_are_environment():
    result = classify(evidence(
        order_sensitive=False,
        failure_kinds={"network": 4},
        network_signature=True,
        failure_samples=["requests.exceptions.ConnectionError"],
    ))
    assert result.label == LABEL_ENVIRONMENT


def test_no_reproduction_is_uncertain():
    result = classify(evidence(
        samples={"runs": 6, "passes": 3, "fails": 3},
        isolated={"runs": 10, "passes": 10, "fails": 0, "outcomes": ["passed"] * 10},
        in_suite={"runs": 4, "passes": 4, "fails": 0, "outcomes": ["passed"] * 4},
        order_sensitive=False,
        failure_kinds={},
        failure_samples=[],
        timing_signature=False,
        input_dependent=True,
    ))
    assert result.label == LABEL_UNCERTAIN


def test_non_deterministic_without_signature_is_low_confidence_flaky():
    result = classify(evidence(
        order_sensitive=False,
        deterministic_isolated=False,
        timing_signature=False,
        failure_samples=["AssertionError: something"],
    ))
    assert result.label == LABEL_FLAKY
    assert result.confidence < 0.6
