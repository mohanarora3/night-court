# Feedback form: draft answers (Tirion and Omega)

The form asks three things about each tool: what worked, what broke, what is
missing. Everything below is either **observed** on 21 December 2026 or marked
**inference**. Nothing here is copied from a marketing page.

Read this before submitting: **Tirion authored one change in this project, not the
project.** Session 1 on 22 December produced `--fail-on` through Tirion's headless
interface (commit `aa2043e`, `docs/tirion-session-log.md`); everything else was
written before it. The Tirion answers below mix that one real session with
documentation-level reading, and each says which it is.

---

## Tirion

### What worked

The headless interface is documented precisely enough to write an adapter
against without guessing: `tirion --prompt` for one non-interactive turn,
`--cd` for the workspace, `--format result-json` returning `final_text` and
`outcome.status`, `--result-file` to save it, and
`--prompt-permission-mode fail-on-ask` so an unattended run fails instead of
waiting for a human. Exit codes are documented too: 75 for provider connection
lost, 130/143 for cancelled or timed out. That last flag is the one that makes a
coding agent usable inside an unattended pipeline at all.

*Status: documentation-level for the interface as a whole. One real authoring
turn was later run through it (session 1, 22 December, `docs/tirion-session-log.md`),
so this section is no longer untested, but the project was not built with it.*

### What broke

The first thing a fresh install does is fail in a way the docs do not describe.
`tirion auth login github-copilot` answers:

```
Provider profile "github-copilot" does not exist; create it in Config first
```

The device flow will not start until a `[provider_profiles.github-copilot]`
block exists in `~/.tirion/config/user-settings.toml`:

```toml
schema_version = 1

[update]
channel = "release"

[provider_profiles.github-copilot]
[provider_profiles.github-copilot.authentication]
primary = { source = "oauth", scope = "user", id = "github-copilot" }
```

Then it prints a code for https://github.com/login/device. Nothing in the auth
documentation mentions that the profile has to be written by hand first.

It is not Copilot-specific. On the same install, `tirion auth login
openai-codex --no-browser` refuses with the identical sentence,
`Provider profile "openai-codex" does not exist; create it in Config first`, so
every subscription profile has to be created by hand before its sign-in can
start. The settings schema names `bedrock`, `claude_code`, `ollama` and
`openai_codex`, but `provider_profiles` accepts any profile name, which is why
`github-copilot` works once the block is there. `tirion config validate` accepts
the block and prints `config OK`.

*Status: observed by experiment on a fresh install (0.5.0.983).*

### What is missing

A documented non-interactive way to obtain the **diff** of what a turn changed.
The result object carries the final text and a status; a pipeline that wants to
apply, review and revert changes needs a machine-readable change set (files,
patch, or commit id) rather than diffing the worktree afterwards. *(Inference:
the result schema is documented as final text plus status, so this is what a
pipeline is left with.)*

A pre-flight readiness probe would also help: one command that answers "can this
machine do a turn right now, and against which provider" without opening a device
flow. *(Inference.)*

---

## Omega

### What worked

The durability story is real, not just documented. Installed with
`npm i -g @future-agi/omega --prefix "$HOME/.local"` (a global install fails with
EACCES on `/usr/lib/node_modules`), `omega --version` reported 1.8.3, and

```sh
omega subagent run --command scripts/omega_shift_6h.sh --store .omega/subagent-sessions.json
```

supervised a real six-hour window: 27 crew jobs, 1,765 test runs, 1,940 lines of
log, from 11:16 to 17:16 IST. The host this ran on kills detached processes, so
the supervisor was restarted 12 times; each restart continued the same store and
the same window anchor instead of starting over. That is the property we needed
and it held.

`omega agents run --model ollama:qwen2.5-coder:1.5b --workspace <dir>` also
reached a local Ollama server with no account and no key, which is how the model
was tested.

*Status: observed, over the full six hours.*

### What broke

Two things, both on the credential and model side.

`omega login github-copilot --oauth --device` refuses to start without
`--accept-subscription-terms`. That is the right place to put a consent gate,
but it means an unattended setup cannot complete a Copilot sign-in on the user's
behalf, so the run had to fall back to a local model. A flag that records the
consent explicitly (`--accept-subscription-terms --accepted-by <user>`) would
make the same gate work in a scripted setup. *(The refusal is observed; the flag
suggestion is inference.)*

The model list is misleading on a machine with no `models.dev` snapshot:

```
No models.dev snapshot cached — showing built-in providers only.
GitHub Copilot (github-copilot) — 1 model
  gpt-4o
Ollama (local) (ollama) — 1 model
  llama3.3
```

One Copilot model, and an Ollama list that names `llama3.3` while
`ollama:qwen2.5-coder:1.5b` runs fine because it is installed locally. The
built-in list is a static sample, and nothing on screen says "this is a sample,
your machine may have more" — so the obvious read is that only those models
exist.

*Status: observed (`omega models --provider github-copilot`, `--provider ollama`).*

### What is missing

A language-neutral way for a non-JS process to write its own progress into the
run store. Wrapping the Python crew with `subagent run` works, but the store then
holds the wrapper's view of the run; the crew's per-item state lives in its own
SQLite file, and joining the two is left to the operator. A small documented
heartbeat/checkpoint call (an HTTP or file-based record) would let any language
write the same store the CLI reads. *(Inference: based on the TypeScript-first
run-record API and on what we had to do instead.)*

A non-interactive vendor readiness check, the same gap as on Tirion: something
that says whether a vendor is usable and which models it actually resolves,
without a chat or a device flow. *(Inference.)*

---

## Also worth reporting: CI, not either tool

`sonarsource/sonarqube-scan-action@v5` is flagged as unsupported by GitHub
Actions, which asks for `@v6`. After bumping it, the first analysis on `main`
left the quality gate at "Not computed" and only a second analysis (a re-run)
produced a real verdict. Both are ordinary friction for anyone setting up a
SonarQube Cloud gate during the event.

---

## What Night Court did instead, honestly

The crew's own durable layer (a SQLite queue, one transaction per mutation,
`recover_interrupted()` on resume) held the six-hour budget and produced the
kill/resume proof, and Omega's `subagent run` supervised it for the whole window.
That is a real Omega session, not a substitute for one; what is missing is
Tirion, which never authored any of this code.
