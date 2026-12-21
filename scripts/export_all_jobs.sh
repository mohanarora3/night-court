#!/usr/bin/env bash
# Append a section to the readable shift log for every crew job that is not in it
# yet. Monotonic: an existing section is never rewritten, so a rolled-back
# database cannot shrink the log.
set -uo pipefail
cd "$(dirname "$0")/.."
OUT="${OUT:-runs/omega-night-shift.log}"
touch "$OUT"
JOBS=$(python3 -m nightcourt --config nightcourt.json list 2>/dev/null | awk '{print $1}' | tac)
ADDED=0
for J in $JOBS; do
  if grep -q "^# Night Court run log, job $J$" "$OUT"; then
    continue
  fi
  printf '\n' >> "$OUT"
  python3 -m nightcourt --config nightcourt.json export-log "$J" --out "$OUT" --append --since-id 0 >/dev/null 2>&1
  ADDED=$(( ADDED + 1 ))
done
printf '%s sections=%s appended=%s\n' "$OUT" "$(grep -c '^# Night Court run log, job ' "$OUT")" "$ADDED"
