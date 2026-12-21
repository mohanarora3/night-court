#!/usr/bin/env bash
# Kill and resume proof.
#
# Starts a job, SIGKILLs the process mid-work, then resumes it and shows that
# completed items and their runs survived while the in-flight item was retried.
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG="${CONFIG:-nightcourt.json}"
KILL_AFTER="${KILL_AFTER:-7}"
DUTY="${DUTY:-0}"

rm -rf .nightcourt logs reports
python3 -m nightcourt --config "$CONFIG" fixture-init >/dev/null

echo "=== start (SIGKILL lands while a work item is in flight) ==="
python3 -m nightcourt --config "$CONFIG" start --duty-cycle "$DUTY" --json \
    > /tmp/nc-kill-start.json 2>/tmp/nc-kill-start.err &
PID=$!
sleep "$KILL_AFTER"
echo "sending SIGKILL to $PID"
kill -9 "$PID" 2>/dev/null || true
wait "$PID" 2>/dev/null || true

JOB=$(grep -o 'job-[a-z0-9]*' /tmp/nc-kill-start.err | head -1)
if [ -z "$JOB" ]; then
  JOB=$(python3 -m nightcourt --config "$CONFIG" list | head -1 | awk '{print $1}')
fi
echo "job: $JOB"

python3 - "$JOB" <<'PY'
import json, sqlite3, sys
job = sys.argv[1]
c = sqlite3.connect(".nightcourt/state.sqlite3")
c.row_factory = sqlite3.Row
print("\n--- state left behind by the killed process ---")
row = c.execute("select status, phase, active_seconds from jobs where id=?", (job,)).fetchone()
print(f"job status={row['status']} phase={row['phase']} active={row['active_seconds']:.1f}s")
for kind, status, n in c.execute(
    "select kind, status, count(*) from items where job_id=? group by kind, status order by kind",
    (job,),
):
    print(f"  items {kind:<13} {status:<12} {n}")
for test_id, attempts, status in c.execute(
    "select test_id, attempts, status from items where job_id=? and attempts>1", (job,)
):
    print(f"  retried: {test_id} attempts={attempts} status={status}")
print("  runs recorded:", c.execute("select count(*) from runs where job_id=?", (job,)).fetchone()[0])
json.dump({"job": job,
           "done_before": c.execute(
               "select count(*) from items where job_id=? and status='done'", (job,)).fetchone()[0],
           "runs_before": c.execute(
               "select count(*) from runs where job_id=?", (job,)).fetchone()[0]},
          open("/tmp/nc-before.json", "w"))
PY

echo
echo "=== resume ==="
python3 -m nightcourt --config "$CONFIG" resume "$JOB" --json > /tmp/nc-resume.json

python3 - "$JOB" <<'PY'
import json, sqlite3, sys
job = sys.argv[1]
before = json.load(open("/tmp/nc-before.json"))
after = json.load(open("/tmp/nc-resume.json"))
c = sqlite3.connect(".nightcourt/state.sqlite3")
c.row_factory = sqlite3.Row
print("\n--- proof ---")
print(f"completed items before kill : {before['done_before']}")
print(f"completed items after resume: {after['items'].get('scout_sample', {}).get('done', 0) + after['items'].get('judge_probe', {}).get('done', 0) + after['items'].get('fix', {}).get('done', 0) + after['items'].get('verify', {}).get('done', 0) + after['items'].get('report', {}).get('done', 0)}")
print(f"runs retained from before kill: {before['runs_before']} (never re-run: run ids continue from there)")
print(f"runs total after resume       : {after['runs']}")
print(f"job final status              : {after['job']['status']} (phase {after['job']['phase']})")
print(f"active time                   : {after['job']['active_seconds']}s")
resumed = [e for e in c.execute(
    "select ts, action, detail_json from events where job_id=? and action in"
    " ('job.resumed','item.finished','job.run.end') order by id", (job,))]
print("resume log line:", [e['action'] for e in resumed if e['action'] == 'job.resumed'][:1])
for e in c.execute("select detail_json from events where job_id=? and action='job.resumed'", (job,)):
    print("  detail:", e[0][:400])
PY
echo
echo "log file: logs/job-$JOB.jsonl"
