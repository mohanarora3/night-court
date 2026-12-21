# External interfaces: what was verified, what was decided, what is blocked

Every integration below was written against documentation read during this
build. Each one is behind a narrow adapter with two states only: `live` (works
against the documented interface with real credentials) and `unavailable` (raises
`AdapterUnavailable` with the exact reason). There is no state where a mock is
presented as live.

`python3 -m nightcourt doctor` prints the current state of all four.

---

## 1. Future AGI Omega

**Pages read**

* Durable runs: https://docs.futureagi.com/docs/omega/orchestration/durable-runs/
* Run background jobs: https://docs.futureagi.com/docs/omega/how-to/workflows/run-background-jobs/
* Resume after a crash: https://docs.futureagi.com/docs/omega/how-to/workflows/resume-after-a-crash/
* Organizer page (submission requirements, cookbook references):
  https://www.wemakedevs.org/hackathons/nightshift

**Documented facts used**

* Packages are npm: `@future-agi/omega` (CLI) and `@future-agi/omega-core`
  (SDK). The organizer's starter prompt also names `@future-agi/omega-sdk` and
  `@future-agi/omega-memory`, and says never to install anything from the
  `@omega` scope.
* CLI verbs: `omega run --durable`, `omega worker`, `omega runs`. The CLI's
  default run store is `.omega/runs.json`.
* A durable run is submitted, claimed by a worker, and recorded with status and
  result. A dead worker's run is handed to another worker by stale recovery.
* Checkpoints are taken after every superstep; resuming continues from the last
  checkpoint. The documented crash test kills a child process with `SIGKILL`
  mid-run and resumes.
* `OMEGA_TRACE_FILE` makes a process write trace events to a JSON file; a run's
  trace goes from `run.started` to `run.finished`.
* Reference implementations named by the organizer:
  `examples/cookbook/39-crash-safe-workflow` and
  `examples/cookbook/41-nightly-scheduled-agent` in
  https://github.com/future-agi/omega.

**Decision**

The crew's own queue and state store are the durable layer in local mode
(SQLite, one transaction per mutation, `recover_interrupted()` on resume). The
Omega adapter exposes `export_trace_bundle()`, which writes a local event bundle
in the documented trace shape with `"producer": "nightcourt-local"`. That bundle
is the input a real Omega run would consume; it is not an Omega run.

**Blocker**

`omega` CLI not installed, no provider key. `submit_run()` raises
`AdapterUnavailable` rather than simulating a run. The six-hour qualification run
therefore **did not happen** in this build.

---

## 2. Tirion (Sonar's coding agent)

**Pages read**

* Headless prompts: https://www.tirioncode.com/reference/automate/headless/
* Installation: https://www.tirioncode.com/reference/getting-started/install/
* Permissions and sandboxing: https://www.tirioncode.com/reference/permissions/overview/

**Documented facts used**

* `tirion --prompt "..."` runs one non-interactive turn and writes the answer to
  stdout. `--cd DIR` chooses the workspace; `-p` repeats for multiple turns.
* `--format result-json` emits one object with `final_text` and
  `outcome.status`; `--result-file FILE` saves it.
* `--prompt-permission-mode fail-on-ask` makes an unattended run fail instead of
  waiting for approval.
* A provider key must be configured; without one the CLI reports
  `error: no provider is configured`.
* Install: `curl -fsSL https://raw.githubusercontent.com/tirioncode/tirion/main/install.sh | sh`,
  then `"$HOME/.local/bin/tirion" doctor`.

**Decision**

The Tirion adapter (`nightcourt/adapters/tirion.py`) implements the documented
headless call, including `--cd`, `--prompt-permission-mode fail-on-ask` and
`--format result-json`, and is used only when `fixer.tirion_enabled` is true and
the binary exists. In this build it is not installed and not configured, so
Fixer uses its deterministic local strategies and every log line labels them as
local.

**Blocker and disclosure**

Tirion was **not** the authoring tool for this build. The organizer's page says
the project should be written with Tirion, with other tools disclosed in the
README. This README and `docs/status.md` disclose that the code was written
without it because the CLI and a provider key were unavailable in this
environment. Nothing here claims a Tirion session happened.

---

## 3. SonarQube Cloud (quality gate)

**Interface used**

* `GET {host}/api/qualitygates/project_status?projectKey={key}` with a user token.
* Scanner or CI action for the analysis itself; configuration shipped in
  `sonar-project.properties` and `.github/workflows/ci.yml`.

**Decision**

The adapter reads a real quality gate when `adapters.sonarqube.host`,
`adapters.sonarqube.project_key` and the token env var are set, and returns the
conditions it observed. It does not run an analysis.

**Blocker**

No Sonar host, project key or token in this environment, so the quality gate is
**unverified** and no claim of a green gate is made anywhere.

---

## 4. Git provider (pull requests)

**Interface used**

* `POST /repos/{owner}/{repo}/pulls` (GitHub REST), documented at
  https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request
* Token from `adapters.git.token_env`; the adapter refuses to push to the base
  branch and never merges.

**Decision**

Pull-request creation is opt-in (`open_pull_request`), off by default. Verified
patches are committed locally on `nightcourt/job-<id>` in an isolated worktree.
Creating the PR requires a token and a GitHub remote.

**Blocker**

No token, no remote, and publishing is an owner decision that has not been
taken. No PR was opened and the repository was not pushed.

---

## Two-run plan (from the organizer's own page)

The organizer's page asks for agents that "run by themselves for at least 6
hours and keep a log", and separately, in the demo, to "stop the program in the
middle of a job and start it again". They are two runs:

1. **Qualification run**: one uninterrupted six-hour run on Omega that produces
   the timestamped log. Local mode can hold a six-hour budget
   (`--max-duration 21600 --duty-cycle 240`) but a local run is not an Omega run
   and does not satisfy the gate.
2. **Kill/resume proof**: a short job, `SIGKILL`, then `resume`, showing
   completed items retained and the in-flight item retried. This is what
   `scripts/demo_kill_resume.sh` does, and it is what the video shows.

An interrupted run does not count toward the six hours.
