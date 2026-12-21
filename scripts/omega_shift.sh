#!/usr/bin/env bash
# The six-hour shift: run the Night Court crew unattended and keep a timestamped
# log that survives the process being killed.
#
# Structure: each crew job is a bounded slice of work on the durable queue. When a
# job finishes, the next one starts; when the process dies, the next start resumes
# the job instead of repeating it. The readable log is appended from the job's
# event table, so nothing is rewritten and nothing is invented.
#
# Environment:
#   WINDOW_S   total shift window (default 21600 = 6 hours)
#   CHUNK_S    active-work budget per crew job (default 1200)
#   DUTY       idle seconds between work items (default 240)
#   LOG        readable log path (default runs/omega-night-shift.log)
#   MARKERS    supervisor marker log (default runs/omega-supervisor.log)
#   CONFIG     nightcourt config (default nightcourt.json)
set -uo pipefail
export TZ="${TZ:-Asia/Calcutta}"
cd "$(dirname "$0")/.."

CONFIG="${CONFIG:-nightcourt.json}"
WINDOW_S="${WINDOW_S:-21600}"
CHUNK_S="${CHUNK_S:-1200}"
DUTY="${DUTY:-240}"
LOG="${LOG:-runs/omega-night-shift.log}"
MARKERS="${MARKERS:-runs/omega-supervisor.log}"
IDFILE="${IDFILE:-runs/.last-event-id}"
MODEL="${MODEL:-ollama:qwen2.5-coder:1.5b}"

mkdir -p "$(dirname "$LOG")" "$(dirname "$MARKERS")" "$(dirname "$IDFILE")"

# One supervisor only: a second instance exits immediately.
exec 9>"runs/.shift.lock"
if ! flock -n 9; then
  printf '%s shift another supervisor already holds the lock; exiting\n' "$(date -Iseconds)" >> "$MARKERS"
  exit 0
fi

log() {
  printf '%s shift %s\n' "$(date -Iseconds)" "$*" >> "$MARKERS"
  printf '%s shift %s\n' "$(date -Iseconds)" "$*" >> "$LOG"
}

export_new() {
  [ -n "${JOB:-}" ] || return 0
  LAST=$(cat "$IDFILE" 2>/dev/null || echo 0)
  OUT=$(python3 -m nightcourt --config "$CONFIG" export-log "$JOB" --out "$LOG" \
        --append --since-id "$LAST" 2>/dev/null)
  NEW=$(printf '%s' "$OUT" | python3 -c "import json,sys; print(json.load(sys.stdin)['last_event_id'])" 2>/dev/null)
  if [ -n "${NEW:-}" ]; then printf '%s\n' "$NEW" > "$IDFILE"; fi
}

job_state() {
  python3 -m nightcourt --config "$CONFIG" status "$1" 2>/dev/null \
    | python3 -c "import json,sys; d=json.load(sys.stdin)['job']; print(d['status'], d['phase'], d['active_seconds'])" 2>/dev/null
}

# The window is anchored in a file so a restart continues the same six hours
# instead of starting a fresh one.
STARTFILE="runs/.shift-start"
if [ -s "$STARTFILE" ]; then
  START=$(cat "$STARTFILE")
else
  START=$(date +%s)
  printf '%s\n' "$START" > "$STARTFILE"
fi
END=$(( START + WINDOW_S ))
log "start (or restart) window=${WINDOW_S}s chunk=${CHUNK_S}s duty=${DUTY}s model=${MODEL} anchored=${START}"
log "crew = Night Court's durable queue; this process runs under Omega"

JOB=""
FIRST=1
while [ "$(date +%s)" -lt "$END" ]; do
  REMAIN=$(( END - $(date +%s) ))
  [ "$REMAIN" -lt 60 ] && break
  BUDGET=$(( REMAIN < CHUNK_S ? REMAIN : CHUNK_S ))

  # Pick up an unfinished job only once, at startup. After that, a finished job
  # is replaced by a new one; the same job is never re-listed.
  if [ "$FIRST" = "1" ] && [ -z "$JOB" ]; then
    FIRST=0
    CANDIDATE=$(python3 -m nightcourt --config "$CONFIG" list 2>/dev/null | head -1 | awk '{print $1}')
    if [ -n "${CANDIDATE:-}" ]; then
      set -- $(job_state "$CANDIDATE")
      if [ "${2:-unknown}" != "done" ] && [ "${1:-unknown}" != "completed" ]; then
        JOB="$CANDIDATE"
        log "found unfinished job $JOB (status=${1:-?} phase=${2:-?}); it will be resumed"
      fi
    fi
  fi

  if [ -z "$JOB" ]; then
    log "starting a new crew job (budget ${BUDGET}s, duty ${DUTY}s)"
    python3 -m nightcourt --config "$CONFIG" start \
      --max-duration "$BUDGET" --duty-cycle "$DUTY" --json > "/workspace/logs/chunk-$$.json" 2>>"$MARKERS"
    JOB=$(python3 -m nightcourt --config "$CONFIG" list 2>/dev/null | head -1 | awk '{print $1}')
  else
    set -- $(job_state "$JOB")
    log "resuming $JOB (status=${1:-?} phase=${2:-?} active=${3:-?}s, budget ${BUDGET}s)"
    python3 -m nightcourt --config "$CONFIG" resume "$JOB" \
      --max-duration "$BUDGET" --json > "/workspace/logs/chunk-$$.json" 2>>"$MARKERS"
  fi

  export_new
  # Snapshot after every chunk: a workspace rollback between wakes would otherwise
  # discard the chunk's work before the next wake can save it.
  bash scripts/shift_snapshot.sh >/dev/null 2>&1 || true

  if [ -n "${JOB:-}" ]; then
    set -- $(job_state "$JOB")
    log "job $JOB chunk done: status=${1:-?} phase=${2:-?} active=${3:-?}s"
    if [ "${2:-}" = "done" ] || [ "${1:-}" = "completed" ]; then
      JOB=""   # next loop starts a fresh job
    fi
  fi
done

export_new
log "window closed after $(( $(date +%s) - START ))s"
