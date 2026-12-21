#!/usr/bin/env bash
# Six-hour unattended run, LOCAL mode.
#
# What this is: a real budget on active work, spaced out so the job genuinely
# occupies the window and keeps a timestamped log the whole time.
#
# What this is NOT: the Omega qualification run. The Night Shift gate asks for
# agents running untouched for six hours on Omega with a timestamped log. A
# local run is evidence that the crew can hold the window; it is not that gate.
# See docs/integrations.md.
#
# The budget is on ACTIVE work seconds. To occupy six wall-clock hours, the idle
# time between items is derived from the budget and the expected item count:
#
#   items = sample_runs + candidates * (seeds * judge_isolated_runs
#                                       + judge_in_suite_runs)
#           + patched * (verify_repetitions + 1) + 2
#
# With the defaults (6 + 3 * (5*2 + 4) + 2 * (10 + 1) + 2 = 72) and a 21600s
# budget, that is about 300s between items. Override DUTY to change it.
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG="${CONFIG:-nightcourt.json}"
HOURS="${1:-6}"
BUDGET=$(( HOURS * 3600 ))
DUTY="${2:-300}"

mkdir -p runs
echo "budget ${BUDGET}s of active work, ${DUTY}s idle between items, log in runs/night-shift.log"

python3 -m nightcourt --config "$CONFIG" start \
  --max-duration "$BUDGET" --duty-cycle "$DUTY" --json > /tmp/nc-six-hour.json
JOB=$(python3 -c "import json;print(json.load(open('/tmp/nc-six-hour.json'))['job']['id'])")

python3 -m nightcourt --config "$CONFIG" export-log "$JOB" --out runs/night-shift.log
python3 - "$JOB" <<'PY'
import json, sys
job = sys.argv[1]
d = json.load(open("/tmp/nc-six-hour.json"))
print(f"job {job}: {d['job']['status']} phase {d['job']['phase']}")
print(f"active work: {d['job']['active_seconds']}s, runs: {d['runs']}")
PY
echo "first and last log lines:"
head -6 runs/night-shift.log | tail -2
tail -2 runs/night-shift.log
