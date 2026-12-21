# Video script: three minutes, record by pressing play

Every command below was run on 21 December 2026 and the output shown is what it
actually printed. Rehearse each shot once in the same directory before recording,
so nothing on camera is a surprise.

Total 3:00. If a shot runs long, cut Shot 6 (the report render), not Shot 3 or 4:
the crew run and the kill/resume proof are the two things a reviewer is checking.

## Before you press record

Use **two directories**. Shots 3, 4 and 6 wipe `.nightcourt/ logs/ reports/`,
which is where the six-hour evidence lives, so run them in a throwaway copy:

```sh
cp -a /workspace/night-court-fresh /workspace/night-court-demo
cd /workspace/night-court-fresh && python3 -m pytest -q   # 49 passed, warms the interpreter
cd /workspace/night-court-demo  && python3 -m pytest -q
```

* Shots 3, 4 and 6: `cd /workspace/night-court-demo`.
* Shot 5: `cd /workspace/night-court-fresh` (the six-hour state and log).
* Terminal 100x30, font 16 pt or larger, dark theme.
* Notifications off, no other windows visible.
* Have https://github.com/mohanarora3/night-court and
  https://sonarcloud.io/dashboard?id=mohanarora3_night-court already open in two
  browser tabs.

---

## Shot 1 — 0:00 to 0:12 — Title card

On screen, typed as text, no terminal:

> Night Court — an unattended crew that finds, classifies, fixes and verifies
> flaky Python tests, and leaves a log you can audit in the morning.
> Night Shift, December 2026.

**Fallback:** none needed; this is a slide.

## Shot 2 — 0:12 to 0:32 — The repo and what it claims

Browser, tab 1: `https://github.com/mohanarora3/night-court`

Scroll to the "Status at a glance" table. Read two rows aloud: the six-hour run
row and the Tirion row.

**Expected on screen:**

```
| Unattended six-hour Omega run + timestamped log | done, with one caveat: 11:16:32-17:16:32 IST,
  27 jobs, 1,765 test runs, 49 flaky, 27 real_bug, 49 patches verified, 1,940-line log ... |
| Tirion as the authoring tool | not used: CLI not installed, no provider key. |
```

**Fallback:** if the page is slow, run `sed -n '17,27p' README.md` in the
terminal and show the same table from the local file.

## Shot 3 — 0:32 to 1:12 — One full job, end to end

```sh
bash scripts/demo_local.sh
```

**Expected output** (rehearsed 21 Dec, 42 s wall, 32.4 s of crew work):

```
adapters:
  tirion: unavailable - Tirion CLI is not installed on this machine, ...
  sonarqube: unavailable - Not configured: missing $SONAR_TOKEN.
  omega: unavailable - Omega CLI is not installed, ...
  git: unavailable - Pull requests disabled or unconfigured: ...
=== running the crew ===
job job-f9e6c940e743: completed (phase done)
test-command runs: 70, active time: 32.4s
classifications:
  tests/test_counter.py::test_increment_starts_at_one: flaky (confidence 0.8)
  tests/test_pricing.py::test_discount_rounds_half_up: real_bug (confidence 0.75)
  tests/test_worker.py::test_worker_finishes_before_assertion: flaky (confidence 0.72)
patches:
  tests/test_counter.py::test_increment_starts_at_one: reset_shared_state -> verified
  tests/test_worker.py::test_worker_finishes_before_assertion: wait_for_condition -> verified
=== the branch Night Court produced (never pushed, never merged) ===
de68999 Night Court: stabilise tests/test_worker.py::test_worker_finishes_before_assertion
9629128 Night Court: stabilise tests/test_counter.py::test_increment_starts_at_one
1e63b6c Fixture: Python repo with three known-bad tests
 tests/test_counter.py | 1 +
 tests/test_worker.py  | 4 +++-
```

Say while it runs: the job id changes every time; the counts and the three
labels do not. The pricing test is the point: it looks flaky and it is a real
defect, so Night Court flags it and refuses to patch it.

**Fallback:** if the run takes longer than 45 s, cut to the same block quoted in
`docs/demo.md` ("A real run of this script on 21 Dec 2026 produced"). Do not
fake a speed-up edit.

## Shot 4 — 1:12 to 1:45 — Kill it and resume it

```sh
bash scripts/demo_kill_resume.sh
```

**Expected output** (rehearsed 21 Dec, 28 s):

```
=== start (SIGKILL lands while a work item is in flight) ===
sending SIGKILL to 1651
job: job-c5cc13bc78a0
--- state left behind by the killed process ---
job status=running phase=judge active=3.4s
  items judge_probe   pending      1
  items judge_probe   running      1
  items scout_sample  done         6
  runs recorded: 10
=== resume ===
--- proof ---
completed items before kill : 6
completed items after resume: 12
runs retained from before kill: 10 (never re-run: run ids continue from there)
runs total after resume       : 49
job final status              : completed (phase done)
resume log line: ['job.resumed']
```

Say: the killed process left six finished items and ten recorded runs behind;
the resume picked up at the seventh, re-queued only the one item that was in
flight, and never re-ran the ten. Numbers vary run to run; the shape does not.

**Fallback:** if the SIGKILL lands too early (fewer than 3 done items), the
output is still valid but weaker. Re-record rather than narrate around it.
`KILL_AFTER=9 bash scripts/demo_kill_resume.sh` gives a later kill.

## Shot 5 — 1:45 to 2:10 — The six-hour log

```sh
wc -l runs/omega-night-shift.log
grep -c '^# Night Court run log' runs/omega-night-shift.log
sqlite3 .nightcourt/state.sqlite3 \
  "select count(*) from jobs; select count(*) from runs; select label,count(*) from classifications group by 1;"
```

**Expected output:**

```
1940 runs/omega-night-shift.log
28
27
1765
flaky|49
real_bug|27
```

Then scroll the log itself:

```sh
sed -n '103p;171p;227p' runs/omega-night-shift.log
```

**Expected:** three `job.resumed` lines, each with `runs_retained=` greater than
zero.

**Fallback:** if `sqlite3` is not installed, use
`python3 -c "import sqlite3;c=sqlite3.connect('.nightcourt/state.sqlite3');print([c.execute(q).fetchone()[0] for q in ('select count(*) from jobs','select count(*) from runs')])"`
and say the label counts out loud instead of showing them. The log file is the
evidence that matters; never edit it for the camera.

## Shot 6 — 2:10 to 2:25 — The report

```sh
JOB=$(python3 -m nightcourt --config nightcourt.json list | head -1 | awk '{print $1}')
python3 -m nightcourt --config nightcourt.json report "$JOB" > /dev/null
sed -n '1,30p' reports/job-$JOB.md
```

**Expected:** the per-job markdown report: job id, status, test-command runs
recorded, the configuration actually used, the classification table with
confidence and rationale, the patch table with verification result, and the
evidence run ids.

**Fallback:** the `report` command regenerates the file from the durable state,
so a stale file is never shown: run it again and re-read the file. Do not open a
report written before the job finished.

## Shot 7 — 2:25 to 2:45 — The gate

Browser, tab 2: `https://sonarcloud.io/dashboard?id=mohanarora3_night-court`

**Expected on screen:** branch `main`, quality gate **Passed**, new-code view,
0 new issues, and the coverage line "There are not enough lines to compute
coverage".

Say the caveat out loud: it is a new-code gate, so green means this change added
no new issues, not that the project is issue-free.

**Fallback:** if the dashboard is slow, show the Sonar section of
`docs/status.md`, which records the same read-back.

## Shot 8 — 2:45 to 3:00 — What this is not

Text card, three lines:

> Not one uninterrupted process: 12 restarts, each resuming from durable state.
> No Tirion session: the crew's fixer uses deterministic strategies, and the
> README says so.
> No live pull request: the branch is produced and verified, never pushed.

Close on the repo URL.

---

## If Tirion becomes available before recording

Insert one shot after Shot 3, 0:40 maximum, and only if it genuinely works:

```sh
tirion --prompt "fix the flaky test in tests/test_counter.py" \
        --prompt-permission-mode fail-on-ask --format result-json
```

Show `nightcourt doctor` reporting `tirion: live` in the same shot, then the
patch the Fixer produced. If the adapter still reports unavailable, do not
include the shot: the video says the crew used deterministic strategies, and
that stays true until a real Tirion turn is on camera.

## Recording checklist

* [ ] Demo shots run in `/workspace/night-court-demo`, six-hour shot in
      `/workspace/night-court-fresh`
* [ ] Every command rehearsed once, in this directory
* [ ] No shot claims a Tirion session, a live PR or one uninterrupted process
* [ ] Total length 3:00 or under
* [ ] Uploaded, link added to the README and `docs/status.md`
