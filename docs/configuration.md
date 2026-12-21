# Configuration reference

`nightcourt.json` (JSON, not TOML, so a bare Python 3.10 interpreter can read
it). Paths are resolved relative to the config file. CLI flags override
individual values.

```json
{
  "repo_path": ".nightcourt/demo-repo",
  "test_command": ["python", "-m", "pytest"],
  "runner": "pytest",
  "sample_runs": 6,
  "judge_isolated_runs": 2,
  "judge_in_suite_runs": 4,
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
  "commit_verified_patches": true,
  "allow_real_bug_fixes": false,
  "open_pull_request": false
}
```

| key | meaning |
| --- | --- |
| `repo_path` | target repository; must be a git repo with tests |
| `test_command` | argument list for the test command; `python`/`python3` is replaced with the running interpreter |
| `runner` | `pytest` (loads the recording plugin) or `custom` (must write JUnit XML to `$NIGHTCOURT_JUNIT_FILE`) |
| `sample_runs` | whole-suite runs Scout makes (2–200) |
| `judge_isolated_runs` | repeats per seed for each candidate (1–100) |
| `judge_in_suite_runs` | in-suite probes per candidate, order shuffled differently each time (1–100) |
| `seed_variants` | data seeds; each is also a shuffle seed for in-suite probes |
| `verify_repetitions` | Bailiff repetitions per patched test (1–200) |
| `per_test_timeout_s` | enforced inside pytest by the plugin (SIGALRM) |
| `whole_run_timeout_s` | enforced on the process group; a timeout kills the tree |
| `max_duration_s` | budget on *active* work seconds (5 s – 24 h); default 6 h |
| `duty_cycle_s` | idle seconds between work items, to occupy an unattended window |
| `state_dir` | SQLite database, worktrees and temp run artifacts |
| `log_dir`, `report_dir` | JSONL logs, markdown + json reports |
| `branch_prefix` | job branch name prefix in the isolated worktree |
| `commit_verified_patches` | commit a verified patch on the job branch |
| `allow_real_bug_fixes` | when false (default), `real_bug` verdicts are reported, never patched |
| `open_pull_request` | opt-in; needs `adapters.git.token_env` and a GitHub remote |

## Nested sections

```json
{
  "fixer": {
    "strategies": ["wait_for_condition", "reset_shared_state", "seed_random"],
    "wait_timeout_s": 2.0,
    "tirion_enabled": false,
    "tirion_binary": "tirion"
  },
  "adapters": {
    "sonarqube": {"host": "", "project_key": "", "token_env": "SONAR_TOKEN"},
    "omega": {"enabled": false, "cli": "omega", "run_store": ".omega/runs.json"},
    "git": {"provider": "github", "token_env": "GITHUB_TOKEN", "base_branch": "main"}
  }
}
```

Unknown strategies are a validation error, so a typo fails loudly instead of
silently disabling a fixer strategy.

## Environment variables read by the target suite

The runner sets these for every test command; a repository can use them to make
its own inputs reproducible.

| variable | meaning |
| --- | --- |
| `NIGHTCOURT_SEED` | data seed for this run |
| `NIGHTCOURT_ORDER_SEED` | shuffle seed for collection order (falls back to `NIGHTCOURT_SEED`) |
| `NIGHTCOURT_RESULTS_FILE` | where the recording plugin writes outcomes |
| `NIGHTCOURT_ORDER_FILE` | where the plugin writes the executed order |
| `NIGHTCOURT_TEST_TIMEOUT` | per-test timeout in seconds |
| `NIGHTCOURT_JUNIT_FILE` | JUnit XML path for `runner: custom` |

## Secrets

Never put a token in the config file. Adapters read tokens from the environment
variable named in the config (`SONAR_TOKEN`, `GITHUB_TOKEN`), and `redact.py`
masks them in logs, events and reports.
