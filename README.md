# Night Court

An unattended, resumable agent crew that investigates and fixes flaky tests in
Python repositories, and leaves a log you can audit in the morning.

A test that passes 90% of the time teaches a team to ignore red. Night Court
takes a repository with a flaky suite, reruns it many times, decides per test
whether it is flaky, a real bug, or the environment, fixes the flaky ones,
verifies each fix under randomised order and a different seed, and opens a pull
request only when the reruns agree. Everything it does is written to a durable
queue and a structured log, so the job survives being killed.

Built for the [Night Shift](https://www.wemakedevs.org/hackathons/nightshift)
hackathon (17–23 December 2026, closes Wed 23 Dec 11:59 PM IST).

## Status at a glance

| Gate | State |
| --- | --- |
| Local end-to-end demo (fixture repo) | **works**, 70 test-command runs per job |
| Durable queue, kill and resume | **works**, proven by `scripts/demo_kill_resume.sh` |
| Four agent roles with conservative classification | **works**, 57 automated tests |
| Public GitHub repo | **published**: https://github.com/mohanarora3/night-court, CI green on main |
| SonarQube quality gate green on main | **passed** on main, read from SonarQube Cloud (`mohanarora3_night-court`): all six conditions OK, new-code coverage 88.9%. It is a new-code gate, so it says nothing about the rest of the project, which still carries 1 reliability and 1 maintainability issue and 47.8% coverage |
| Unattended six-hour Omega run + timestamped log | **done, with two caveats**: 11:16:32–17:16:32 IST, 27 jobs over 32 runs (28 `completed`, 4 `interrupted` and resumed), 50 `flaky` calls on two tests, 28 `real_bug` calls on one bug, 50 patch verifications, 1,940-line log in `runs/omega-night-shift.log`. It was not one uninterrupted process, and it was not twelve clean resumptions either (12 restarts, most resumed from durable state, one started a fresh job after a state loss); see below |
| Tirion as the authoring tool | **used for one change**: session 1 on 22 December authored `--fail-on` through Tirion's headless interface, reviewed and committed as `aa2043e`; prompt, result and review in `docs/tirion-session-log.md`. The rest of the project predates it, so Tirion is not the tool the project was built with |
| Three-minute demo video | **recorded**: `docs/night-court-demo.mp4`, 2:04, captioned, no audio: the Tirion session's prompt, result and diff, the Sonar gate read live, a real SIGKILL and resume, the six-hour numbers from the log, and a morning report. Shot list in `docs/video-script.md` |
| Feedback form on Tirion and Omega | **not submitted** |

Nothing in this repository claims a run, a session, an analysis or a pull
request that did not happen, and it does not claim more than happened: the
six-hour log is real and was not one uninterrupted process, the Tirion session is
real and authored one change rather than the project, and no pull request was
opened. `nightcourt doctor` prints the exact blocker for each adapter.

## Quickstart (local mode, no credentials)

```sh
python3 -m pip install pytest          # the target runner
python3 -m nightcourt --config nightcourt.json fixture-init   # demo repo with 3 bad tests
python3 -m nightcourt --config nightcourt.json doctor
python3 -m nightcourt --config nightcourt.json start          # one full job
python3 -m nightcourt --config nightcourt.json report <job-id>
```

Or run the whole thing, including the report path and the branch Night Court
produced:

```sh
bash scripts/demo_local.sh
```

The six-hour window and its log:

```sh
bash scripts/six_hour_run.sh 6 300     # 6 h budget, 300 s idle between items
python3 -m nightcourt export-log <job-id> --out runs/night-shift.log
```

## What a job does

```
scout -> judge -> fix -> verify -> report -> done
```

* **Scout** reruns the whole suite `sample_runs` times with different seeds and
  collection orders, and keeps a per-test table. It is the only role that runs
  the full suite. Candidates are tests that are neither always passing nor
  always failing.
* **Judge** gathers targeted evidence per candidate (repeated isolated runs per
  seed, repeated in-suite runs with varying order, seed variants) and returns
  `flaky`, `real_bug`, `environment` or `uncertain`, with confidence, rationale
  and the run ids behind it.
* **Fixer** proposes the smallest honest correction from a documented strategy
  set, applies it in an isolated worktree, and refuses any patch that removes
  assertions or adds skip/xfail markers. Real-bug fixes are off by default.
* **Bailiff** reruns only the affected tests with randomised order and a
  different seed per repetition, then a full-suite regression check. Pass: the
  patch is committed on the job branch. Fail: only that file is reverted and the
  test is quarantined with evidence.

Nothing is pushed to `main`, and nothing is merged.

## Commands

```sh
nightcourt init [--repo PATH]        # write a starter nightcourt.json
nightcourt fixture-init              # materialise the labelled demo fixture as a git repo
nightcourt doctor [--json]           # environment, repo, runner and adapter status
nightcourt start [--max-duration S] [--duty-cycle S] [--no-run] [--fail-on {real_bug,unverified_patch,either}]
nightcourt status [JOB]              # state, queue, classifications, patches
nightcourt stop JOB                  # graceful stop at the next item boundary
nightcourt resume JOB                # continue after a stop or a SIGKILL
nightcourt report JOB                # regenerate the markdown + json report
nightcourt export-log JOB [--out runs/night-shift.log]   # plain timestamped run log
nightcourt list
```

## Layout

```
nightcourt/            the crew: controller, store, roles, adapters, CLI
fixtures/flaky_demo/   labelled demo target: 3 known-bad tests, 3 healthy ones
tests/                 57 tests: state/resume, parsing, classification, patches, verification
docs/                  integrations, architecture, configuration, demo, troubleshooting,
                       sonarqube, publishing, feedback-form, plan, status, video-script,
                       tirion-session, tirion-session-log, submission
scripts/               demo_local.sh, demo_kill_resume.sh, run_unattended.sh, six_hour_run.sh
runs/                  timestamped run logs (local logs are not the Omega gate log)
```

## The six-hour run, stated exactly

The crew ran unattended for six hours under Omega's subagent runner, on a machine
with a local 1.5B model available; the crew's reasoning is deterministic, and the
model was tested and rejected as too weak to drive it (67s per turn, malformed
tool call).

Concretely: `omega subagent run --command scripts/omega_shift_6h.sh --store
.omega/subagent-sessions.json` supervises `scripts/omega_shift.sh`, which runs
Night Court jobs in chunks against its durable queue and appends every step to
`runs/omega-night-shift.log`. The six-hour window is anchored in
`runs/.shift-start`, so a restart continues the same window instead of starting a
new one.

This host kills detached processes when the controlling shell exits, so the
supervisor was restarted **12 times** during the window. Three of those restarts
found an unfinished job and **resumed it from the durable queue**; the rest
started a new job because the previous one had finished.

One restart did not resume. At **11:36** the host restored the workspace from a
snapshot, which rolled the SQLite state back with it, and the shift started a
fresh job instead. That is visible in the log rather than only in this sentence:
the first job's section appears twice, and its timestamps jump from 11:12 to
05:43, because the database and the exporter's watermark went back together.

So the window spanned six hours unattended, but it was **not one uninterrupted
process**, and it was **not twelve clean resumptions**. The strict reading of the
gate needs a host that does not kill it, which is what running on Omega's own
infrastructure provides.

### What the six hours produced

| Measure | Value |
| --- | --- |
| Window | 11:16:32 to 17:16:32 IST, 21 December 2026 |
| Crew jobs | 27 job ids over 32 runs: 28 `completed`, 4 `interrupted` and resumed |
| Work items finished | 402 (scout, judge, fix, verify, report) |
| Classifications | 50 `flaky` calls on 2 tests, 28 `real_bug` calls on 1 bug (the demo repo is small: 2 flaky tests and 1 real bug) |
| Patches | 50 applications, 50 verified by re-running the test, 0 failed (2 distinct tests) |
| Log | `runs/omega-night-shift.log`, 1,940 lines, 28 job sections |
| Restarts | 12; three resumed an unfinished job from the durable queue, one started a fresh job after a state loss |

Two of the 28 jobs classified only two of the three fixture tests. The scout
samples a test only if it failed in the scout's own initial suite run, and the
worker test does not fail on every suite run, so it was not always detected. The
job still completed and patched what it found. Real bugs are classified and left
alone: `allow_real_bug_fixes` is off, so the pricing test is reported, not fixed.

The local model was installed and exercised rather than merely assumed:
Ollama 0.40.25 serving `qwen2.5-coder:1.5b`, driven through
`omega agents run --model ollama:qwen2.5-coder:1.5b`. It took 67 seconds for one
turn and answered a request for a single word with a fabricated `browser_click`
tool call, so it was not put in the crew's decision path.

## Honest notes

* The demo target is a **fixture**, labelled as such in `fixtures/flaky_demo/README.md`.
  No upstream repository's flaky test is claimed to have been reproduced here.
* The six-hour gate and the kill/resume proof are **two separate runs** per the
  organizer's page: one uninterrupted six-hour Omega run that produces the log,
  and a short kill/resume demonstration. Do not conflate them; see
  `docs/demo.md`.
* `nightcourt.json` is JSON, not TOML, so the tool runs on a bare Python 3.10
  interpreter with no third-party parser.

## Licence

MIT.
