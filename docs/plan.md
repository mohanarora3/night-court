# Implementation plan and interface findings

Recorded before the build, kept current. The delivery sequence follows the
brief's order: inspect and verify interfaces, plan, local end-to-end, durable
state and resume, roles, adapters, checks and status.

## 1. Interface findings (summary; details in `docs/integrations.md`)

* **Omega** is an npm toolchain (`@future-agi/omega`, `@future-agi/omega-core`)
  with durable runs, a run store, stale-worker recovery and checkpoint-based
  resume. The CLI verbs are `omega run --durable`, `omega worker`, `omega runs`.
  Trace export goes through `OMEGA_TRACE_FILE`. Not installed here, no provider
  key, so no run was submitted.
* **Tirion** is Sonar's coding agent with a documented headless mode
  (`tirion --prompt`, `--cd`, `--format result-json`,
  `--prompt-permission-mode fail-on-ask`) and needs a configured provider key.
  Not installed here, so it is not the authoring tool for this build. Disclosed.
* **SonarQube** exposes the quality gate at
  `GET /api/qualitygates/project_status?projectKey=...`; an analysis needs the
  scanner or CI action. Config shipped, no analysis run.
* **GitHub** pull requests are `POST /repos/{owner}/{repo}/pulls` with a token.
  Opt-in, off, nothing opened.

## 2. Design decisions

1. **SQLite queue, not a timer.** Six hours of "sleep" is not durability. Each
   unit of work is a row; each mutation is a transaction; `recover_interrupted`
   makes a killed in-flight item retryable.
2. **Classification is a pure function.** `judge.classify(evidence)` has no I/O,
   so every rule is unit tested and every verdict is explainable from the run
   ids in its evidence.
3. **Deterministic fix strategies, not an LLM patch.** Three strategies that
   produce small, reviewable diffs, with a hard safety gate (no removed
   assertions, no skip/xfail). The LLM path is the Tirion adapter, off by
   default, so nothing in the local demo depends on a credential.
4. **Isolation by git worktree.** The user's tree is never touched; reverting
   restores only the patched file; the base branch is never pushed or merged.
5. **Two seeds, not one.** `NIGHTCOURT_SEED` drives the target's data,
   `NIGHTCOURT_ORDER_SEED` drives collection order, so in-suite probes vary
   order without changing the input. Without that split, four "in-suite"
   repeats with one seed are four copies of the same run, and order sensitivity
   is invisible. That bug was found and fixed during this build.
6. **JSON config.** No third-party TOML parser, so the tool runs on a bare
   Python 3.10 interpreter.

## 3. Build order actually followed

1. Repo inspection + interface verification.
2. Core: models, config, store, structured logging, redaction.
3. Runner + recording plugin + parser, proven against the fixture.
4. Scout, then Judge with the pure rule function.
5. Fixer with three strategies and the safety gate.
6. Bailiff with randomised verification and the regression guard.
7. Controller with the phase machine, budget, stop, resume, stall guard.
8. Report, CLI, adapters, docs, scripts.
9. Checks: 49 tests, ruff clean, mypy clean.

## 4. Known gaps

* No live Omega, Tirion, SonarQube or GitHub adapter run (credentials and CLIs
  absent). Each is labelled `unavailable` and says why.
* The demo target is a fixture, not an upstream repository with a reproduced
  flaky issue.
* No six-hour qualification run and no video; both need the steps in
  `docs/status.md`.
