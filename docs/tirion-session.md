# The Tirion authoring session: smallest honest run

The hackathon asks for the project to be built with Tirion. It was not: no
Tirion turn has ever authored a line of this repository, and the README says so.
This is the plan for the smallest session that makes the claim true, with every
part of it recorded.

The rule for the whole session: **nothing is simulated.** If Tirion cannot run,
the requirement stays unmet and the entry says so. A hand-written change with a
Tirion story attached would be a lie, and this document is written so that it
cannot happen by accident.

## What he actually has to do: one thing

Type one code into https://github.com/login/device while the flow is waiting,
within about two minutes of it being minted. That is the whole of his part. The
profile file is written, the CLI is installed, the workspace is cloned and the
prompt is checked in.

The two-minute window is not a style note. The waiting process lives in the
sandbox, and a sandbox restart kills it; a code that outlives its process has
nothing to land on. So the flow starts only when he says he is at the keyboard
with that page open, and it finishes in the same sitting.

## Already prepared (21 December, evening)

* Tirion **0.5.0.983** installed at `~/.local/bin/tirion` from the vendor's
  `install.sh`.
* `~/.tirion/config/user-settings.toml` written with the `github-copilot`
  provider profile. `tirion config validate` prints
  `config OK — no unknown fields, out-of-range values, or load warnings`.
* `tirion auth status` lists `github-copilot` as `not configured`, which is the
  expected state before the device flow.
* Session workspace: a fresh clone at **`/workspace/tirion-session`** on
  `main` at `cb0540c`, clean tree, 49 tests passing, ruff and mypy clean. The
  session runs there, not in the older local clone, so the branch starts from
  what is published.
* The prompt is checked in at `docs/prompts/tirion-session-1.txt`.
* The record template is `docs/tirion-session-log.md`, which starts
  `Status: not run`.

## What was learned about Tirion's own gates

* The provider-profile requirement is **not** Copilot-specific. With no block in
  settings, `tirion auth login openai-codex` refuses with the same sentence:
  `Provider profile "openai-codex" does not exist; create it in Config first`.
  The schema names `bedrock`, `claude_code`, `ollama` and `openai_codex`, but
  `provider_profiles` accepts any profile name, which is why
  `github-copilot` works.
* Tirion has no equivalent of Omega's `--accept-subscription-terms`. Its consent
  step is `--skip-policy`, which skips the per-model policy prompt; without it
  the flow asks which models' policy to enable (`--models` names them up front).
* `tirion providers show github-copilot` says model ids are not listable for that
  provider and an exact id must be passed. If `--prompt` complains about a model
  after sign-in, name one with `--models <id>` on the login, or pin it in
  settings. Do not guess an id: read what the sign-in prints.
* The default provider for a headless turn is resolved from config, so pass
  `--build-provider-profile github-copilot` on the `--prompt` command rather than
  editing `[roles]`.

## The change to ask for

`nightcourt start` exits `0` whenever the job finishes, `130` on interruption and
`2` on a usage error. An unattended crew's caller therefore cannot tell "the
suite is clean" from "the crew found a real bug" or "a patch failed
verification" without parsing JSON. The six-hour shift had to parse `--json` by
hand every time for exactly this reason.

Add a `--fail-on` flag to `start`:

* `--fail-on real_bug` exits `3` when the finished job classified any test
  `real_bug`.
* `--fail-on unverified_patch` exits `3` when any patch's verification did not
  pass.
* `--fail-on either` exits `3` when either holds.
* Omitted: today's behaviour, exit `0`.

Plus one test covering the three values and the default, and a line in the
`Commands` table of `README.md`. One flag, one exit code, one test, one doc line:
small enough to review every line in a minute, real enough to matter.

## The session, once he is at the keyboard

1. Start the sign-in in the background so the code can be read and handed over:

   ```sh
   export PATH="$HOME/.local/bin:$PATH"
   setsid nohup tirion auth login github-copilot --no-browser --skip-policy \
     > /tmp/tirion-copilot.log 2>&1 &
   sleep 12; grep -Ei "code|waiting|http" /tmp/tirion-copilot.log
   ```

2. Give him the page and the code, in one line, and nothing else. Poll while he
   types:

   ```sh
   sleep 100; tail -3 /tmp/tirion-copilot.log
   ```

   Success is the process printing a completion line and exiting.

3. Prove the credential with a real reply, not a status line:

   ```sh
   tirion auth status | grep -i copilot      # github-copilot  configured
   tirion --prompt "Reply with exactly: COPILOT_OK" \
          --build-provider-profile github-copilot \
          --prompt-permission-mode fail-on-ask
   ```

   The answer has to be on stdout. `error: no provider is configured` means the
   credential did not store.

4. Run the session. This is the one command:

   ```sh
   cd /workspace/tirion-session
   git switch -c tirion/session-1
   tirion --cd /workspace/tirion-session \
          --build-provider-profile github-copilot \
          --prompt "$(cat docs/prompts/tirion-session-1.txt)" \
          --prompt-permission-mode fail-on-ask \
          --format result-json \
          --result-file /tmp/tirion-result.json
   ```

5. Save what came back before touching anything, then review every line of it:

   ```sh
   cp /tmp/tirion-result.json docs/tirion-session-1-result.json
   git diff > /tmp/tirion-diff.patch
   git diff --stat
   ```

6. Run the checks, including the one the change exists for:

   ```sh
   python3 -m pytest -q
   python3 -m ruff check nightcourt tests
   python3 -m mypy
   python3 -m nightcourt --config nightcourt.json start --fail-on either --json; echo "exit=$?"
   ```

   The last must exit `3` on this fixture, because the pricing test is
   classified `real_bug`.

7. Commit only if the review passes, then fill in
   `docs/tirion-session-log.md` from the terminal and commit that too:

   ```sh
   git add -A
   git commit -m "start: add --fail-on so an unattended caller sees a defect (Tirion session 1)"
   git rev-parse HEAD
   ```

8. Only after the commit exists, change the README row to cite it, and push the
   branch and `main` with a token that is minted, used and revoked in the same
   sitting.

If Tirion needed a hand fix to get the change right, say so in the record. A
hand-fixed diff is not purely Tirion's, and the README has to say which lines
were whose.

## If it cannot run

Say so, in these words or close to them: "Tirion never ran an authoring session;
the crew's fixer is deterministic Python, and the requirement that the project be
built with Tirion is unmet." Leave the README row as `not used`, and let the
entry go in as an honest partial (see `docs/submission.md`) or not at all. That
decision is his.

Do not soften the sentence later, and do not let a summary turn "planned" into
"ran".

## What would make a second session worth it

Only if the first works and there is time: a second prompt against
`nightcourt/report.py`, asking for each patch's verification run ids to appear
next to the patch in the markdown report. Same rules, same record, one commit.
