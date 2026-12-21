# Tirion session 1: record

Fill every field from the terminal, in the same sitting. An unfilled field stays
`not run` and the README stays as it is. Do not write this record from memory and
do not write it before the commit exists.

Status: **not run**

## What was asked

* Date and time:
* Machine:
* `tirion --version`:
* Provider and model as reported by Tirion:
* Base commit (`git rev-parse HEAD` before the session):
* Branch:
* Prompt file: `docs/prompts/tirion-session-1.txt` (checked in, unedited)
* Exact command run:

```
tirion --cd /workspace/night-court-fresh --prompt "$(cat docs/prompts/tirion-session-1.txt)" --prompt-permission-mode fail-on-ask --format result-json --result-file /tmp/tirion-result.json
```

## What it produced

* Result JSON: `docs/tirion-session-1-result.json`
* Diff size (`git diff --stat`):
* Diff:

```
git diff
```

## The review

* What the reviewer read, and what they changed before committing:
* Anything Tirion got wrong, and whether it was fixed by a second prompt or by
  hand (say which; a hand fix means the change is not purely Tirion's and the
  README must say so):

## Checks, as they printed

```
python -m pytest -q
python -m ruff check nightcourt tests
python -m mypy
python -m nightcourt --config nightcourt.json start --fail-on either --json; echo "exit=$?"
```

* pytest:
* ruff:
* mypy:
* `--fail-on either` exit code (must be 3 on this fixture, because the pricing
  test is classified `real_bug`):

## The commit

* Commit sha:
* Files in the commit:
* README row after the commit:

## If the session did not run

* Where it stopped:
* The exact error text:
* What the README and the entry say instead:
