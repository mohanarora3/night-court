# External interfaces: what was verified, what was decided, what is blocked

Two sources of verification are recorded here: the vendor documentation this
build was written against, and a second pass on 21 December 2026 by the agent
that installed the tools and created the accounts. Where the second pass
corrects the first, the correction is marked.

**Corrections to the first pass**

* Omega needs **no account, key or signup**. It is an open-source (Apache-2.0)
  TypeScript/Python framework plus an npm CLI; the Future AGI platform is a
  separate product. Installing it is the whole gate.
* Tirion installs with **no account and no API key** (free in beta); a model
  credential is only needed for a turn.
* The SonarQube project does **not** need deleting or re-importing. CI analysis
  with the token works on a public project without the GitHub app binding; the
  binding only adds PR decoration and Automatic Analysis.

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


---

## Verified by the installing agent (21 December 2026)

Environment: Linux x86-64, Node.js v22.24.0, npm 10.9.9. `npm i -g` fails with
EACCES on `/usr/lib/node_modules`; use
`npm i -g <pkg> --prefix "$HOME/.local"` and put `$HOME/.local/bin` on PATH.

### Tirion

```sh
curl -fsSL https://raw.githubusercontent.com/tirioncode/tirion/main/install.sh | sh
tirion --version     # verified: tirion 0.5.0.983+a793bae22837
tirion doctor        # warnings only: provider not configured
```

Headless calls, which is what the Fixer adapter makes:

```sh
tirion --prompt "fix the flaky test in tests/test_counter.py" --prompt-permission-mode fail-on-ask
tirion --prompt - --format result-json < prompt.txt
```

Answer on stdout, diagnostics and cost on stderr. Exit codes: **75** provider
connection lost (safe to retry), **130/143** cancelled or timed out.

Credentials: `tirion auth set <provider>` reads a key from stdin;
`tirion auth login github-copilot` / `openai-codex` use a subscription over a
device code; stored in `~/.tirion` (0600), not in environment variables.

**Gotcha found by experiment, not documented:** on a fresh install
`tirion auth login github-copilot` answers `Provider profile "github-copilot"
does not exist; create it in Config first`. The profile has to exist in the user
settings file before the device flow starts:

```toml
# ~/.tirion/config/user-settings.toml
schema_version = 1

[update]
channel = "release"

[provider_profiles.github-copilot]
[provider_profiles.github-copilot.authentication]
primary = { source = "oauth", scope = "user", id = "github-copilot" }
```

Then the flow prints a code for https://github.com/login/device.

### Omega

```sh
npm i -g @future-agi/omega --prefix "$HOME/.local"   # Node 22.18+
omega --version      # verified: 1.8.3
omega setup
omega init my-night-shift
```

Credentials live in `~/.omega/connect.json` (0600) and are never printed;
`omega auth status` reports each vendor. Sign-in variants that exist:

```sh
omega login github-copilot --oauth --device --accept-subscription-terms
omega login openai --oauth            # ChatGPT Plus/Pro
omega login <vendor> --api-key        # or --key <value>
```

`--oauth` for `github-copilot` refuses to start without
`--accept-subscription-terms`. Library use reads vendor environment variables
(`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, ...); local servers
need no key (`ollama:<model>` against `OLLAMA_HOST`).

Zero-credential fallback that was actually run: Ollama 0.40.25 serving
`qwen2.5-coder:1.5b` on 127.0.0.1:11434, usable as `ollama:qwen2.5-coder:1.5b`.
A 1.5B model's fixes are weak; it is a fallback, not the recommended path.

### SonarQube Cloud

* Organization `Mohan Arora`, key `mohanarora3`.
* Project `night-court`, key `mohanarora3_night-court`, public:
  https://sonarcloud.io/dashboard?id=mohanarora3_night-court
* Token named `night-court-ci` (40 characters), in the vault, not in this repo.
* Repo secrets needed: `SONAR_TOKEN` and `SONAR_HOST_URL=https://sonarcloud.io`.
* Gate is the default `Sonar way` on `main`. **No analysis has been submitted,
  so the gate reads `NONE`; that is not a pass.** The first CI run on `main`
  produces the first analysis.

### Night Shift registration

Already registered: WeMakeDevs email to mohanarora707@gmail.com, 15 Dec 2026,
subject "You're in! Get set up for Night Shift". The WeMakeDevs account password
is not in the vault, so the submission page will need a sign-in at submission
time.
