# The Tirion authoring session: smallest honest run

The hackathon asks for the project to be built with Tirion. It was not: no
Tirion turn has ever authored a line of this repository, and the README says so.
This is the plan for the smallest session that makes the claim true, with every
part of it recorded.

The rule for the whole session: **nothing is simulated.** If Tirion cannot run,
the requirement stays unmet and the entry says so. A hand-written change with a
Tirion story attached would be a lie, and this document is written so that it
cannot happen by accident.

## What the session has to produce

1. A real prompt given to `tirion` through its own CLI.
2. The diff Tirion actually produced.
3. A human review of that diff, and the commit that carries it.
4. A record of all three in `docs/tirion-session-log.md`, filled from the
   terminal, not from memory.

One change is enough. It does not have to be large; it has to be real, reviewed,
and useful.

## The change to ask for

`nightcourt start` currently exits `0` whenever the job finishes, `130` when it
is interrupted and `2` on a usage error. An unattended crew's caller therefore
cannot tell "the suite is clean" from "the crew found a real bug" or "a patch
failed verification" without parsing JSON. That is a gap the crew actually has:
the six-hour shift had to parse `--json` by hand every time.

Add a `--fail-on` flag to `start`:

* `--fail-on real_bug` exits `3` when the finished job classified any test
  `real_bug`.
* `--fail-on unverified_patch` exits `3` when any patch's verification did not
  pass.
* `--fail-on either` exits `3` when either of the above holds.
* Omitted: current behaviour, exit `0`.

Plus one test that covers the three cases against a finished job's state, and a
line in the `Commands` table of `README.md`.

This is deliberately small: one flag, one exit code, one test, one doc line. It
is a real improvement to the crew, not a cosmetic edit, and it is small enough
that a reviewer can read every line of the diff in a minute.

## What has to happen first

The Copilot sign-in needs a human, twice, and both steps are his:

1. **Approve the sign-in.** He approves the Copilot sign-in tomorrow morning.
   On this machine the flow is a device code:
   `tirion auth login github-copilot` prints a code for
   https://github.com/login/device.
2. **Complete the device code.** The code has to be entered on GitHub by the
   account holder. Nobody can do that on his behalf.

Before the device flow, the profile block has to exist in
`~/.tirion/config/user-settings.toml`; on a fresh install the login fails with
`Provider profile "github-copilot" does not exist; create it in Config first`
(see `docs/integrations.md`). Write that block first, then run the login.

If the sign-in is refused, cancelled or unavailable, stop there. Do not
substitute a different provider silently and do not present the local
deterministic fixer as Tirion.

## The session, step by step

Run all of this in a clean worktree so the diff is isolated:

```sh
cd /workspace/night-court-fresh
git switch -c tirion/session-1 main          # a branch, so main stays clean
git status --short                            # must be empty before you start
```

1. Record the starting point:

   ```sh
   git rev-parse HEAD | tee /tmp/tirion-base.txt
   tirion --version | tee /tmp/tirion-version.txt
   ```

2. Run the prompt through Tirion's headless interface, with the permission mode
   that fails instead of waiting for a human:

   ```sh
   tirion --cd /workspace/night-court-fresh \
          --prompt "$(cat docs/prompts/tirion-session-1.txt)" \
          --prompt-permission-mode fail-on-ask \
          --format result-json \
          --result-file /tmp/tirion-result.json
   ```

   The prompt text is checked in at `docs/prompts/tirion-session-1.txt` so the
   record contains exactly what was asked, not a retyped version of it.

3. Save what came back, before touching anything:

   ```sh
   cp /tmp/tirion-result.json docs/tirion-session-1-result.json
   git diff > /tmp/tirion-diff.patch
   wc -l /tmp/tirion-diff.patch
   ```

4. Review the diff. Every line of it. Then run the checks:

   ```sh
   python3 -m pytest -q            # all tests, including the new one
   python3 -m ruff check nightcourt tests
   python3 -m mypy
   python3 -m nightcourt --config nightcourt.json start --fail-on either --json; echo "exit=$?"
   ```

   The last command is the point of the change: it must exit `3` on this fixture,
   because the pricing test is classified `real_bug`.

5. Commit only if the review passes:

   ```sh
   git add -A
   git commit -m "start: add --fail-on so an unattended caller sees a defect (Tirion session 1)"
   git rev-parse HEAD
   ```

6. Fill in `docs/tirion-session-log.md` from the terminal output: version, base
   commit, the prompt file, the diff, the review notes, the check results, the
   commit. Then commit that record too.

7. Only after the commit exists, change the README row:

   ```
   | Tirion as the authoring tool | **used**: one reviewed change, session 1, commit <sha>, recorded in docs/tirion-session-log.md |
   ```

   Everything else in the README about Tirion being unused comes out in the same
   commit. Nothing is removed before the commit exists.

## If it cannot run

Say so, in these words or close to them: "Tirion never ran an authoring session;
the crew's fixer is deterministic Python, and the requirement that the project be
built with Tirion is unmet." Then leave the README row as `not used`, and let the
entry go in as an honest partial (see `docs/submission.md`) or not at all. That
decision is his.

Do not soften the sentence later, and do not let a summary turn "planned" into
"ran".

## What would make a second session worth it

Only if the first one works and there is time: a second prompt against the report
writer (`nightcourt/report.py`), asking for the verification evidence run ids to
appear next to each patch in the markdown report. Same rules, same record, one
commit.
