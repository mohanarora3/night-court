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
| Four agent roles with conservative classification | **works**, 41 automated tests |
| Public GitHub repo | **published**: https://github.com/mohanarora3/night-court, CI green on main |
| SonarQube quality gate green on main | **passed** on main, read from SonarQube Cloud (`mohanarora3_night-court`). It is a new-code gate: 0 new issues. The project as a whole still carries 1 reliability and 1 maintainability issue and 37.3% coverage |
| Unattended six-hour Omega run + timestamped log | **not run**: Omega is installable without an account; the run has not been made |
| Tirion as the authoring tool | **not used**: CLI not installed, no provider key. See `docs/integrations.md` |
| Three-minute demo video | outline in `docs/demo.md`, not recorded |
| Feedback form on Tirion and Omega | **not submitted** |

Nothing in this repository claims a live Omega run, a Tirion session, a
SonarQube analysis or a pull request that did not happen. `nightcourt doctor`
prints the exact blocker for each adapter.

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
nightcourt start [--max-duration S] [--duty-cycle S] [--no-run]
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
tests/                 41 tests: state/resume, parsing, classification, patches, verification
docs/                  integrations, architecture, configuration, demo, troubleshooting,
                       sonarqube, publishing, feedback-form, plan, status
scripts/               demo_local.sh, demo_kill_resume.sh, run_unattended.sh, six_hour_run.sh
runs/                  timestamped run logs (local logs are not the Omega gate log)
```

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
