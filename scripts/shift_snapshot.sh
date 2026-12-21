#!/usr/bin/env bash
# Protect the shift's durable state and log against this host's habit of
# restoring /workspace from a snapshot and dropping files written since it.
#
# What it does, in order:
#   1. checkpoint the SQLite WAL so the copy is consistent
#   2. copy the database and the logs into runs/ (git-tracked) and a second
#      directory outside the repo
#   3. commit runs/ only, so nothing else in the tree is swept in
#   4. if the database is missing entirely (a restore took it), restore the last
#      snapshot before anything tries to use it
set -uo pipefail
cd "$(dirname "$0")/.."

SNAP_DIR="runs"
BACKUP_DIR="${BACKUP_DIR:-/workspace/night-shift-artifact}"
DB=".nightcourt/state.sqlite3"

mkdir -p "$SNAP_DIR" "$BACKUP_DIR"

# Restore the snapshot when the live database is missing OR has fewer jobs than
# the snapshot (a restore can hand back a stale copy rather than nothing).
restore_needed=0
if [ ! -f "$DB" ] && [ -f "$SNAP_DIR/state-snapshot.sqlite3" ]; then
  restore_needed=1
elif [ -f "$DB" ] && [ -f "$SNAP_DIR/state-snapshot.sqlite3" ]; then
  LIVE=$(python3 -c "import sqlite3;print(sqlite3.connect('$DB').execute('select count(*) from jobs').fetchone()[0])" 2>/dev/null || echo 0)
  SNAP=$(python3 -c "import sqlite3;print(sqlite3.connect('$SNAP_DIR/state-snapshot.sqlite3').execute('select count(*) from jobs').fetchone()[0])" 2>/dev/null || echo 0)
  if [ "${SNAP:-0}" -gt "${LIVE:-0}" ]; then restore_needed=1; fi
fi
if [ "$restore_needed" = "1" ] && [ -f "$SNAP_DIR/state-snapshot.sqlite3" ]; then
  mkdir -p .nightcourt
  rm -f "$DB-wal" "$DB-shm"
  BEST=$(ls -1 "$SNAP_DIR"/state-snapshots/*.sqlite3 2>/dev/null | sort -n | tail -1)
  [ -n "${BEST:-}" ] || BEST="$SNAP_DIR/state-snapshot.sqlite3"
  cp "$BEST" "$DB"
  echo "restored state from ${BEST:-runs/state-snapshot.sqlite3}"
fi

if [ -f "$DB" ]; then
  python3 - "$DB" <<'PY'
import sqlite3, sys
try:
    c = sqlite3.connect(sys.argv[1])
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.close()
except Exception as exc:  # a busy or half-written database is not fatal here
    print("checkpoint skipped:", exc)
PY
  # Keep every snapshot under its own timestamp: a workspace rollback rewrites
  # the working tree, so an overwritten single file cannot be trusted to be the
  # newest. The highest-numbered file that opens is the one to restore from.
  mkdir -p "$SNAP_DIR/state-snapshots"
  cp "$DB" "$SNAP_DIR/state-snapshots/$(date +%s).sqlite3"
  cp "$DB" "$SNAP_DIR/state-snapshot.sqlite3"
  cp "$DB" "$BACKUP_DIR/state-snapshot.sqlite3"
fi

# Rebuild the readable log from the event table so it is complete and duplicate
# free even after a restore rewound the incremental id file.
if [ -f "$DB" ]; then
  bash scripts/export_all_jobs.sh >/dev/null 2>&1 || echo "log rebuild skipped"
fi

for f in "$SNAP_DIR"/omega-night-shift.log "$SNAP_DIR"/omega-supervisor.log; do
  [ -f "$f" ] && cp "$f" "$BACKUP_DIR/$(basename "$f")"
done

git add runs/ >/dev/null 2>&1
if ! git diff --cached --quiet >/dev/null 2>&1; then
  git -c user.name="Night Court shift" -c user.email="shift@localhost" \
      commit -q -m "shift: state and log snapshot $(date -Iseconds)" >/dev/null 2>&1 \
    && echo "committed snapshot $(date -Iseconds)" \
    || echo "commit failed (object store may be damaged by a restore)"
fi
