# runs/

Timestamped run logs. `scripts/six_hour_run.sh` writes `night-shift.log` here.

The log is produced by `nightcourt export-log <job>` from the job's event table:
one line per action with local time, phase, action, outcome and the item or test
it belongs to. Nothing is synthesised.

**The local log is not the Omega qualification log.** The Night Shift gate asks
for a single uninterrupted six-hour run on Omega. A log written here spans six
hours of local work and proves the crew can hold the window; it does not satisfy
that gate, and `docs/status.md` says so.
