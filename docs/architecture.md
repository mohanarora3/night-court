# Architecture

Small on purpose: a job controller, a durable state store, a test-runner
adapter, a result parser, four role modules, a patch manager, a verifier and a
report writer. External services sit behind adapters that are either live or
explicitly unavailable.

```
                    +------------------+
   nightcourt.json  |    Controller    |  phase machine + time budget
   CLI args   ----> |  (controller.py) |  claim -> run -> persist, repeat
                    +---------+--------+
                              |
              +---------------+----------------+
              |                                |
      +-------v--------+               +-------v--------+
      |  Durable store |               | Structured log |
      |  (SQLite, WAL) |               |  JSONL + rows  |
      +-------+--------+               +----------------+
              |
   scout -> judge -> fix -> verify -> report
     |        |        |       |
     |        |        |       +-- bailiff.py   verification, revert, quarantine
     |        |        +---------- fixer.py     strategies + safety gate
     |        +------------------- judge.py     evidence -> label (pure function)
     +---------------------------- scout.py     whole-suite sampling
                                        |
                              +---------v----------+
                              |  TestRunner        |  pytest + recording plugin
                              |  (runner.py)       |  per-test timeout, order shuffle
                              +--------------------+
```

## The queue is the state

Every unit of work is a row in `items` with a status. A job is a set of rows and
a phase pointer; nothing that matters lives only in memory.

* `claim_next()` selects the oldest `pending` item for the current phase inside
  a `BEGIN IMMEDIATE` transaction and marks it `running` with `attempts + 1`.
* The item's result is written before the next item is claimed.
* On resume, `recover_interrupted()` turns any `running` row into `pending` with
  `error='interrupted'`, so a killed in-flight item is retried and completed
  items are never repeated.
* Runs, patches, classifications and log events are separate tables, so a
  report generated after a crash shows exactly what was recorded before it.

Tables: `jobs`, `items`, `runs`, `patches`, `classifications`, `events`.
SQLite runs in WAL mode with `synchronous=FULL`; each mutation is its own
transaction.

## Phases

| phase | work item | when the queue empties |
| --- | --- | --- |
| scout | one whole-suite sample run | enqueue judge probes for candidates; no candidates -> report |
| judge | one candidate's probe set | enqueue fix items for every classification |
| fix | one test's patch attempt | enqueue verification for applied patches |
| verify | one test's verification | move to report |
| report | write the markdown + json report | move to done |

The loop checks, before claiming anything: a stop flag from the store, a stop
signal (`SIGINT`/`SIGTERM`), and the active-seconds budget. A stall guard aborts
a job whose queue is empty and whose phase does not advance.

## Time budget

`active_seconds` accumulates the wall time of each work item. `max_duration_s`
(default 21600) is a budget on that number, not a wall-clock deadline, so a
resumed job continues where it left off. `duty_cycle_s` inserts idle time
between items so an unattended window is genuinely occupied rather than finished
in a minute.

## Classification rules (Judge)

The label is a pure function over collected evidence (`judge.classify`), so it
is unit tested without running a suite. Precedence:

1. **No reproduction** in any probe -> `uncertain` (0.30).
2. **Network-only failures** -> `environment` (0.80).
3. **Order sensitive** (passes every isolated run, fails at least one in-suite
   run) -> `flaky` (0.80). Shared state, not a defect.
4. **Timing signature** (the message is about a wait, deadline or elapsed time)
   and the outcome varies across runs, seeds or samples -> `flaky` (0.72).
5. **Deterministic per seed, input-dependent, value assertion, no timing or
   ordering involvement** -> `real_bug` (0.75). The code is wrong for a given
   input; Night Court will not patch it unless `allow_real_bug_fixes` is on.
6. **Varies in isolation with no identified signature** -> `flaky` (0.50).
7. Otherwise -> `uncertain` (0.40).

An `uncertain` verdict is a real answer: it quarantines the test with evidence
instead of guessing.

## Patch strategies (Fixer)

| strategy | what it does | safety |
| --- | --- | --- |
| `wait_for_condition` | replaces a fixed `time.sleep(n)` with a bounded poll on the condition the next assertion checks | assertion kept verbatim |
| `reset_shared_state` | calls the module's own `reset()` on shared state at the start of the test | only when the module defines `name = Class()` and `Class.reset()` |
| `seed_random` | seeds the global RNG a test reads without seeding | only when the test uses `random` and nothing seeds it |

Every proposal is parsed again before it is accepted. A patch is rejected if it
reduces the number of `assert` statements or adds a skip/xfail marker. The
diff is recorded, the file is written in the isolated worktree, and `git diff`
supplies the patch text.

## Verification (Bailiff)

* The affected test is rerun `verify_repetitions` times with randomised order,
  a different seed each time, alongside the other tests in its module.
* Then one full-suite run with a fresh seed must pass the test, and no test that
  was stable in the baseline may fail (regression guard).
* Pass: patch marked `verified` and committed on the job branch.
* Fail: only the patched file is restored from `HEAD`, the patch is marked
  `reverted`, and the test is quarantined with the evidence and reason.
* Guard: if the patched file's content changed on disk after the patch was
  applied, verification refuses to certify anything.

## Isolation

Night Court never touches the user's working tree. Each job gets a git worktree
on `nightcourt/job-<id>` from the recorded base commit. Patches and commits
happen there; reverting restores only the file the patch touched. Pushing is a
separate opt-in adapter action, and the base branch is refused.

## Logging

One JSON Lines record per action with `job_id`, `item_id`, `test_id`, `phase`,
`action`, `outcome`, `detail` and an ISO timestamp with offset, written with
`fsync` and mirrored into the `events` table. Secrets are masked by
`redact.py` before either sink.
