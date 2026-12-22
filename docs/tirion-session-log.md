# Tirion session 1: record

Everything below was copied from the terminal during the session, not written
afterwards from memory.

Status: **ran, one change, reviewed and committed**

## What was asked

* Date and time: 22 December 2026, 13:28 to 13:31 IST
* Machine: Linux x86-64 sandbox, Python 3.10.12, no graphical display
* `tirion --version`: `tirion 0.5.0.983+a793bae22837`
* Provider and model: `github-copilot`, model `gpt-4.1` (the account's default;
  the sign-in also offered `gpt-4o`, `gpt-6-luna`, `claude-haiku-4.5`)
* Base commit: `99047c50f382f54c253ec256efa617721d1afb1f`
* Branch: `tirion/session-1`
* Prompt file: `docs/prompts/tirion-session-1.txt` (checked in before the
  session, unedited since)
* Exact command run:

```
tirion --cd /workspace/tirion-session \
       --build-provider-profile github-copilot \
       --prompt "$(cat docs/prompts/tirion-session-1.txt)" \
       --prompt-permission-mode fail-on-ask \
       --format result-json \
       --result-file /tmp/tirion-result.json
```

Sign-in, immediately before it, with the profile block written beforehand:

```
tirion auth login github-copilot --no-browser --skip-policy
  1. open this page   https://github.com/login/device
  2. enter this code  E5A4-D361
```

Proof that the credential answers, before any authoring was attempted:

```
$ tirion --prompt "Reply with exactly: COPILOT_OK" \
         --build-provider-profile github-copilot --prompt-permission-mode fail-on-ask
COPILOT_OK
tirion: session sess_bb38558fc1aa1f8e
tirion: completed in 1s, no tool calls, gpt-4.1, 9,733 input and 5 output tokens, $0.00
```

## What it produced

* Result JSON: `docs/tirion-session-1-result.json`
* Outcome: `completed`, exit code 0, 33 tool calls (30 succeeded, 3 errored),
  permissions mode `fail-on-ask`, 0 approvals asked, 0 denied
* Duration and usage as Tirion reported them: 1m 43s, 639,803 input and 3,858
  output tokens
* Diff:

```
 README.md             |  2 +-
 nightcourt/cli.py    | 21 ++++++++++++++++++++-
 tests/test_fail_on.py | 80 ++++++++++++++++++++++++++++++++++++++++++++++++++++
 3 files changed, 101 insertions(+), 2 deletions(-)
```

What the diff does, read line by line: adds `--fail-on {real_bug,
unverified_patch,either}` to the `start` parser; after the job finishes it reads
that job's classifications and patches through the existing store API and exits
`3` when the selected condition holds; the default path is untouched. It adds one
test file that seeds a real store and parametrises all three values plus the
default, and one line in the README's Commands table.

## The review

I read every line of the diff before committing. Two notes, neither a defect:

* The flag exits with `sys.exit(3)` rather than returning `3` like the other
  commands in that file. It works (the `SystemExit` propagates through `main`),
  and the exit code is what a caller sees, so I left it as written rather than
  hand-editing Tirion's output.
* The condition is written as three chained `or` clauses where a small helper
  would read better. Again left as written.

**No hand fixes were made to the diff.** Every line of `nightcourt/cli.py`,
`tests/test_fail_on.py` and the README line in commit `aa2043e` is what Tirion
produced.

## Checks, as they printed

```
python3 -m pytest -q            -> 57 passed
python3 -m ruff check nightcourt tests -> All checks passed!
python3 -m mypy                 -> Success: no issues found in 25 source files
```

End-to-end, the reason the change exists:

```
$ python3 -m nightcourt --config nightcourt.json start --fail-on either --json
job job-f58b6dcb165a completed, 70 runs
labels: counter flaky, pricing real_bug, worker flaky
patches: counter verified, worker verified
exit=3

$ python3 -m nightcourt --config nightcourt.json start --json
job job-a73eb9d25c56 completed, 70 runs
exit=0
```

The first exits `3` because the pricing test is a real bug, which is exactly the
signal the six-hour shift had to parse out of JSON by hand. The second shows the
default behaviour is unchanged.

## The commit

* Commit: `aa2043e530a4063236d1f63b9cdf98d2b2a0bff1`
  (`start: add --fail-on so an unattended caller sees a defect (Tirion session 1)`)
* Files: `nightcourt/cli.py`, `tests/test_fail_on.py`, `README.md`
* README row after the commit: **used**: session 1 on 22 December, one reviewed
  change (`--fail-on`), commit `aa2043e`, prompt and result recorded here. The
  rest of the project was written before it, so the session is real but it is not
  the tool the project was built with.

## What this does and does not establish

It establishes that Tirion, signed in with the user's own Copilot subscription,
authored one real change to this repository through its own headless interface,
under a prompt that is checked in, and that the change was reviewed, tested and
committed.

It does not establish that the project was built with Tirion. Everything else in
this repository predates the session. The README says both things, and the
submission wording in `docs/submission.md` says both things.
