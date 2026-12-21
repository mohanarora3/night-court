#!/usr/bin/env bash
# The unattended-run configuration the Night Shift gate asks for.
#
# `max_duration_s` is the *active work* budget; `--duty-cycle` spaces work out so
# the job genuinely occupies the window instead of finishing in a minute. The
# durable queue means a kill at hour three resumes at hour three.
#
# Usage: scripts/run_unattended.sh [hours] [seconds-between-items]
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG="${CONFIG:-nightcourt.json}"
HOURS="${1:-6}"
DUTY="${2:-240}"

BUDGET=$(( HOURS * 3600 ))
echo "budget ${BUDGET}s of active work, ${DUTY}s idle between items"
python3 -m nightcourt --config "$CONFIG" start --max-duration "$BUDGET" --duty-cycle "$DUTY" --json \
  > /tmp/nc-unattended.json
python3 -c "import json;d=json.load(open('/tmp/nc-unattended.json'));print(d['job']['id'], d['job']['status'], d['job']['active_seconds'])"
