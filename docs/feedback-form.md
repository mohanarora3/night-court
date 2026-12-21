# Feedback form: draft answers (Tirion and Omega)

The submission asks for a short feedback form on Tirion and Omega: what worked,
what broke, what's missing. **These answers are not ready to submit.** They are
written from the public documentation, because neither tool was actually used in
this build. Submitting them as if they came from a real session would be false.

Fill each "after the session" line from what actually happened, then send.

---

## Tirion

**What worked** (documentation-level, not tested)
The headless interface is documented precisely enough to code against without
guessing: `tirion --prompt` for one non-interactive turn, `--cd` for the
workspace, `--format result-json` with `final_text` and `outcome.status`,
`--result-file` to save it, and `--prompt-permission-mode fail-on-ask` so an
unattended run fails instead of waiting for a human. That last flag is the one
that makes a coding agent usable inside an unattended pipeline at all.

**What broke / got in the way**
The CLI was not available in this environment, so nothing was verified beyond
the documentation. Before that, the practical blocker is that a turn needs a
configured provider key; the CLI reports `error: no provider is configured`
without one, which is a clear message but means a fresh machine cannot do a
single turn until a key is in place.

**What's missing**
A documented non-interactive way to obtain the *diff* of what a turn changed.
The result object carries the final text and a status; for a pipeline that wants
to apply, review and revert changes, a machine-readable change set (files,
patches, or a commit id) would remove the need to diff the worktree afterwards.

**After the session**: replace this line with what actually happened.

---

## Omega

**What worked** (documentation-level, not tested)
The durability model is documented end to end: durable runs with a run store,
a worker that claims runs, stale-worker recovery, checkpoints after every
superstep, and a documented crash test that `SIGKILL`s a child process mid-run
and resumes. `OMEGA_TRACE_FILE` gives a trace file with no code change, and the
trace boundaries (`run.started` … `run.finished`) are exactly what a
"did it run unattended for six hours" claim needs.

**What broke / got in the way**
Not available here (no npm install, no provider key), so nothing was verified.
The documentation is TypeScript/npm-first throughout; the examples, imports and
CLI are all JS packages. A Python project's agent crew has to bridge to it, and
the bridging cost is not documented anywhere I could find.

**What's missing**
A documented, minimal "supervise an external process" recipe: register a durable
run, record heartbeats and checkpoints from a non-JS process, and have a worker
resume it. Cookbook 39 (crash-safe workflow) and 41 (nightly scheduled agent) are
the closest, both TypeScript. A language-neutral run-record schema would let a
Python crew write the same store the CLI reads.

**After the session**: replace this line with what actually happened.

---

## What Night Court did instead, honestly

The crew's own durable layer (SQLite queue, one transaction per mutation,
`recover_interrupted()` on resume) held the six-hour budget and the kill/resume
proof locally. That is not a substitute for the Omega gate, and neither the
README nor `docs/status.md` presents it as one.
