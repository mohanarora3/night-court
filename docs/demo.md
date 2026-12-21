# Demo: script and three-minute video outline

Two separate runs, per the organizer's page: one uninterrupted six-hour run for
the qualification log, and one short kill/resume proof for the video. An
interrupted run does not count toward the six hours.

## A. Local demo, about 30 seconds of work

```sh
bash scripts/demo_local.sh
```

What it prints, in order: `doctor` output (every adapter `unavailable` with its
reason), the job summary, the report path, and the branch Night Court produced
(`git log --oneline`, `git diff main --stat`).

A real run of this script on 21 Dec 2026 produced:

* 70 test-command executions, 29.1 s of active work, status `completed`
* `tests/test_counter.py::test_increment_starts_at_one` -> `flaky` (0.80) -> patched with `reset_shared_state` -> **verified**
* `tests/test_worker.py::test_worker_finishes_before_assertion` -> `flaky` (0.72) -> patched with `wait_for_condition` -> **verified**
* `tests/test_pricing.py::test_discount_rounds_half_up` -> `real_bug` (0.75) -> **flagged, not patched**

That last line is the point of the demo: a test that looks flaky is a real
defect, and Night Court says so instead of papering over it.

## B. Kill and resume proof, about 45 seconds

```sh
bash scripts/demo_kill_resume.sh
```

What it does: starts a job, `SIGKILL`s it mid-item, prints the state left behind,
then `resume`s. Real output from a run on 21 Dec 2026:

```
job status=running phase=judge active=2.8s
  items judge_probe   pending      2
  items judge_probe   running      1
  items scout_sample  done         6
  runs recorded: 12
--- proof ---
completed items before kill : 6
runs retained from before kill: 12 (never re-run: run ids continue from there)
runs total after resume       : 76
job final status              : completed (phase done)
resume detail: {"interrupted_items_requeued": 1, "runs_retained": 12, "completed_items": {"scout_sample": 6}}
```

Six completed sample runs survived, the in-flight probe was requeued rather than
restarted, and the job finished.

## C. Unattended budget (the shape of the six-hour run)

```sh
bash scripts/run_unattended.sh 6 240      # 6 h budget, 240 s idle between items
```

This is the local equivalent: a real budget on active work, spaced out. It is
**not** an Omega run and does not satisfy the six-hour gate; the qualification
run has to happen on Omega (see `docs/integrations.md`).

## Three-minute video outline

| time | shot | what it proves |
| --- | --- | --- |
| 0:00–0:20 | The problem: a suite where one test fails 1 run in 3, and the per-test table Scout produced | the crew measured before it decided |
| 0:20–0:50 | `nightcourt doctor`: every adapter prints `unavailable` with its reason | honest boundaries, no fake integrations |
| 0:50–1:30 | The judge's evidence for one candidate, on screen from the report: isolated runs, in-suite runs, seed variants, the label and confidence | classification is inspectable |
| 1:30–2:00 | The patch diff for the flaky test, then Bailiff's randomised repetitions and the commit on the job branch | the fix is small and verified, not a skipped test |
| 2:00–2:20 | The `real_bug` verdict: flagged, not patched | it does not hide defects |
| 2:20–2:50 | Kill/resume: `SIGKILL`, the state left behind, `resume`, the log line with retained items and runs | progress is durable |
| 2:50–3:00 | The six-hour log and the SonarQube gate (only if they were really produced) | the qualification evidence |

If the six-hour Omega run or the SonarQube gate did not happen, the last shot
says so on screen and the video stands on the local demo.
