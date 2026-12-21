"""Config validation and credential redaction."""

from nightcourt.config import DEFAULT_CONFIG, Config, _deep_merge, validate_config
from nightcourt.redact import redact_obj, redact_text


def cfg(**overrides) -> Config:
    raw = _deep_merge(DEFAULT_CONFIG, overrides)
    return Config(raw=raw, path=None)


def test_defaults_validate_for_a_real_directory(tmp_path):
    problems = validate_config(cfg(repo_path=str(tmp_path)))
    assert problems == []


def test_missing_repo_is_reported(tmp_path):
    problems = validate_config(cfg(repo_path=str(tmp_path / "nope")))
    assert any("repo_path" in p for p in problems)


def test_bad_sample_runs_is_reported(tmp_path):
    problems = validate_config(cfg(repo_path=str(tmp_path), sample_runs=1))
    assert any("sample_runs" in p for p in problems)


def test_unknown_strategy_is_reported(tmp_path):
    problems = validate_config(cfg(repo_path=str(tmp_path),
                                   fixer={"strategies": ["magic"]}))
    assert any("fixer strategies" in p for p in problems)


def test_redacts_tokens_and_keys():
    text = "Authorization: Bearer abcdefghijklmnop token=supersecretvalue"
    out = redact_text(text)
    assert "abcdefghijklmnop" not in out
    assert "supersecretvalue" not in out
    assert "***REDACTED***" in out


def test_redacts_known_shapes():
    assert "ghp_" not in redact_text("using ghp_abcdefghijklmnopqrstuvwx now")
    assert "squ_" not in redact_text("sonar squ_abcdefghijklmnopqrstuvwx")


def test_redacts_sensitive_keys_in_objects():
    payload = {"token": "abc", "nested": {"password": "p", "keep": "visible"}}
    out = redact_obj(payload)
    assert out["token"] == "***REDACTED***"
    assert out["nested"]["password"] == "***REDACTED***"
    assert out["nested"]["keep"] == "visible"
