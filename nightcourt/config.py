"""Configuration loading and validation.

The config file is JSON (``nightcourt.json``). JSON is deliberate: it needs no
third-party parser and no TOML version skew, so the tool runs on a bare Python
3.10 interpreter. CLI flags override individual values.
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from typing import Any

DEFAULT_CONFIG_NAME = "nightcourt.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "repo_path": ".",
    "test_command": ["python", "-m", "pytest"],
    "runner": "pytest",  # pytest | custom (custom must honour NIGHTCOURT_JUNIT_FILE)
    "sample_runs": 6,
    "judge_isolated_runs": 2,
    "judge_in_suite_runs": 3,
    "seed_variants": [11, 23, 37, 53, 71],
    "verify_repetitions": 10,
    "per_test_timeout_s": 30.0,
    "whole_run_timeout_s": 900.0,
    "max_duration_s": 21600,
    "duty_cycle_s": 0.0,
    "state_dir": ".nightcourt",
    "log_dir": "logs",
    "report_dir": "reports",
    "branch_prefix": "nightcourt/job-",
    "commit_verified_patches": True,
    "allow_real_bug_fixes": False,
    "open_pull_request": False,
    "git_provider": "github",
    "fixer": {
        "strategies": ["wait_for_condition", "reset_shared_state", "seed_random"],
        "wait_timeout_s": 2.0,
        "tirion_enabled": False,
        "tirion_binary": "tirion",
    },
    "adapters": {
        "sonarqube": {
            "host": "",
            "project_key": "",
            "token_env": "SONAR_TOKEN",
        },
        "omega": {
            "enabled": False,
            "cli": "omega",
            "run_store": ".omega/runs.json",
            "trace_file": ".omega/night-court-trace.json",
        },
        "git": {
            "provider": "github",
            "token_env": "GITHUB_TOKEN",
            "remote": "origin",
            "base_branch": "main",
        },
    },
}

VALID_STRATEGIES = {"wait_for_condition", "reset_shared_state", "seed_random"}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, val in (override or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = val
    return out


@dataclass
class Config:
    raw: dict[str, Any]
    path: str | None = None

    # --- accessors -------------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    # --- convenience typed views ----------------------------------------
    @property
    def repo_path(self) -> str:
        p = self.raw["repo_path"]
        if os.path.isabs(p):
            return p
        base = os.path.dirname(os.path.abspath(self.path)) if self.path else os.getcwd()
        return os.path.normpath(os.path.join(base, p))

    @property
    def state_dir(self) -> str:
        return self._relative(self.raw["state_dir"])

    @property
    def log_dir(self) -> str:
        return self._relative(self.raw["log_dir"])

    @property
    def report_dir(self) -> str:
        return self._relative(self.raw["report_dir"])

    def _relative(self, value: str) -> str:
        if os.path.isabs(value):
            return value
        base = os.path.dirname(os.path.abspath(self.path)) if self.path else os.getcwd()
        return os.path.normpath(os.path.join(base, value))

    def to_dict(self) -> dict:
        return copy.deepcopy(self.raw)


def load_config(path: str | None = None, overrides: dict | None = None) -> Config:
    """Load config from disk, merged over the defaults."""
    data: dict[str, Any] = {}
    resolved: str | None = None
    if path:
        resolved = os.path.abspath(path)
        with open(resolved, encoding="utf-8") as fh:
            data = json.load(fh)
    elif os.path.exists(DEFAULT_CONFIG_NAME):
        resolved = os.path.abspath(DEFAULT_CONFIG_NAME)
        with open(resolved, encoding="utf-8") as fh:
            data = json.load(fh)
    merged = _deep_merge(DEFAULT_CONFIG, data)
    for key, val in (overrides or {}).items():
        if val is not None:
            merged[key] = val
    return Config(raw=merged, path=resolved)


def validate_config(cfg: Config) -> list[str]:
    """Return a list of human-readable problems. Empty list means valid."""
    problems: list[str] = []

    if not os.path.isdir(cfg.repo_path):
        problems.append(f"repo_path does not exist or is not a directory: {cfg.repo_path}")

    int_fields = {
        "sample_runs": (2, 200),
        "judge_isolated_runs": (1, 100),
        "judge_in_suite_runs": (1, 100),
        "verify_repetitions": (1, 200),
        "max_duration_s": (5, 60 * 60 * 24),
    }
    for name, (low, high) in int_fields.items():
        val = cfg.raw.get(name)
        if not isinstance(val, int) or isinstance(val, bool):
            problems.append(f"{name} must be an integer")
        elif not (low <= val <= high):
            problems.append(f"{name} must be between {low} and {high}, got {val}")

    for name in ("per_test_timeout_s", "whole_run_timeout_s"):
        val = cfg.raw.get(name)
        if not isinstance(val, (int, float)) or isinstance(val, bool) or val <= 0:
            problems.append(f"{name} must be a positive number")

    seeds = cfg.raw.get("seed_variants")
    if not isinstance(seeds, list) or not seeds or not all(isinstance(s, int) for s in seeds):
        problems.append("seed_variants must be a non-empty list of integers")

    cmd = cfg.raw.get("test_command")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) for c in cmd):
        problems.append("test_command must be a non-empty list of strings")

    if cfg.raw.get("runner") not in ("pytest", "custom"):
        problems.append("runner must be 'pytest' or 'custom'")

    strategies = cfg.get("fixer.strategies") or []
    unknown = set(strategies) - VALID_STRATEGIES
    if unknown:
        problems.append(f"unknown fixer strategies: {sorted(unknown)}")

    if cfg.raw.get("open_pull_request") and not cfg.get("adapters.git.token_env"):
        problems.append("open_pull_request needs adapters.git.token_env")

    duty = cfg.raw.get("duty_cycle_s")
    if not isinstance(duty, (int, float)) or isinstance(duty, bool) or duty < 0:
        problems.append("duty_cycle_s must be zero or a positive number")

    return problems


def write_default_config(path: str, repo_path: str = ".", force: bool = False) -> str:
    if os.path.exists(path) and not force:
        raise FileExistsError(f"{path} already exists (pass --force to overwrite)")
    data = copy.deepcopy(DEFAULT_CONFIG)
    data["repo_path"] = repo_path
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    return os.path.abspath(path)
