#!/usr/bin/env bash
# Full local demo: fresh fixture repo, one complete job, report on screen.
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG="${CONFIG:-nightcourt.json}"

rm -rf .nightcourt logs reports
python3 -m nightcourt --config "$CONFIG" fixture-init
python3 -m nightcourt --config "$CONFIG" doctor
echo
echo "=== running the crew ==="
python3 -m nightcourt --config "$CONFIG" start --json > /tmp/nightcourt-start.json
python3 - <<'PY'
import json
d = json.load(open("/tmp/nightcourt-start.json"))
job = d["job"]
print(f"job {job['id']}: {job['status']} (phase {job['phase']})")
print(f"test-command runs: {d['runs']}, active time: {job['active_seconds']}s")
print("classifications:")
for c in d["classifications"]:
    print(f"  {c['test_id']}: {c['label']} (confidence {c['confidence']})")
print("patches:")
for p in d["patches"]:
    print(f"  {p['test_id']}: {p['strategy']} -> {p['status']}")
print("log:", d["log_file"])
PY
echo
echo "=== report ==="
JOB=$(python3 -c "import json;print(json.load(open('/tmp/nightcourt-start.json'))['job']['id'])")
python3 -m nightcourt --config "$CONFIG" report "$JOB" | python3 -c "import json,sys;print(json.load(sys.stdin)['report_path'])"
echo
echo "=== the branch Night Court produced (never pushed, never merged) ==="
git -C .nightcourt/worktrees/"$JOB" log --oneline
git -C .nightcourt/worktrees/"$JOB" diff main --stat
