# Troubleshooting

**`cannot start: target is not a git repository`**
Night Court isolates its work in a git worktree and will not run in a plain
directory. `git init && git add -A && git commit -m init` in the target.

**`no test files (test_*.py) and no tests/ directory found`**
The repo inspection refuses to guess a test command. Point `test_command` at the
real entry point, or fix `testpaths` in the target's pytest config.

**Every candidate comes back `uncertain`**
That is the conservative path: the failure did not reproduce in the probe runs.
Raise `judge_isolated_runs` / `judge_in_suite_runs`, or add seeds to
`seed_variants`. Look at the evidence in the report: `isolated` and `in_suite`
counts tell you whether the probes saw a failure at all.

**A `real_bug` verdict on something you think is flaky**
The rule requires all of: deterministic for a given seed, input-dependent,
value assertion, no timing or ordering involvement. If the test is genuinely
timing-dependent, its failure message should say so (a wait, a deadline, elapsed
time); that wording is what moves it into the `flaky` branch.

**`no applied patch to verify`**
Fixer declined (see the `fix` item result: `real_bug_flagged`,
`environment_flagged`, `uncertain_flagged`, or `quarantined` with a reason) so
there was nothing to verify. That is not an error.

**`the patched file changed on disk after Night Court applied its patch`**
Something else edited the file between apply and verify. The job quarantines the
test rather than certifying a result against a different revision.

**`verification failed: ... new failures in previously stable tests`**
The patch fixed its test but broke another. The patch is reverted; the file is
back to `HEAD` and the test is quarantined with the evidence.

**A job stops at `max_duration_reached`**
The active-work budget ran out. `nightcourt resume <job>` continues with a fresh
budget; completed items are not repeated.

**`phase.stalled`**
The queue for the phase was empty and the phase did not advance. This is a bug;
the job is marked `failed` with a note instead of looping. Include the log file
in the report.

**The plugin is not loaded (`unknown option: --junitxml` or no results)**
`runner: pytest` passes `-p nightcourt.ordering_plugin` and puts the package's
parent on `PYTHONPATH`. If you run Night Court from a different interpreter than
the one running pytest, set `test_command` to that interpreter explicitly.

**A test times out at exactly `per_test_timeout_s`**
The plugin raises inside the test, so it is recorded as a `timeout` failure, not
a hung process. Lower `whole_run_timeout_s` only if a run itself hangs.

**Logs contain a token**
They should not: `redact.py` masks `token=`, `Bearer ...`, `ghp_`, `squ_`,
`sk-` and the like, and masks any dict key in its sensitive list. If something
slips through, that is a bug worth fixing before anything is published.
