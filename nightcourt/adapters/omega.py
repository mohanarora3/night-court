"""Future AGI Omega adapter.

Written against Omega's documented durable-run surface
  https://docs.futureagi.com/docs/omega/orchestration/durable-runs/
  https://docs.futureagi.com/docs/omega/how-to/workflows/run-background-jobs/
  https://docs.futureagi.com/docs/omega/how-to/workflows/resume-after-a-crash/

Documented facts this adapter relies on (read from those pages):
  * Packages: `@future-agi/omega` (CLI) and `@future-agi/omega-core` (SDK), npm.
  * CLI verbs `omega run --durable`, `omega worker`, `omega runs`; the CLI's
    default run store is `.omega/runs.json`.
  * A durable run is submitted, claimed by a worker, and recorded with status and
    result; stale recovery hands a dead worker's run to another worker.
  * `OMEGA_TRACE_FILE` makes a process write trace events to a JSON file; a run's
    trace goes from `run.started` to `run.finished`.
  * Checkpoints are taken after every superstep; resuming continues from the last
    checkpoint.

Status in this build: the Omega CLI is not installed and no provider key is
configured, so nothing is submitted to Omega. `export_trace_bundle` writes a
local, clearly labelled event bundle in the documented trace shape, which is the
input a real Omega run would need. It is not an Omega run and is never described
as one.
"""

from __future__ import annotations

import json
import os
import shutil

from .base import AdapterStatus, AdapterUnavailable

DOCS = "https://docs.futureagi.com/docs/omega/orchestration/durable-runs/"
INSTALL = 'npm i -g @future-agi/omega --prefix "$HOME/.local"'


class OmegaAdapter:
    name = "omega"

    def __init__(self, config):
        self.config = config
        self.enabled = bool(config.get("adapters.omega.enabled", False))
        self.cli = config.get("adapters.omega.cli", "omega") or "omega"
        self.run_store = config.get("adapters.omega.run_store", ".omega/runs.json")
        self.trace_file = config.get("adapters.omega.trace_file", ".omega/night-court-trace.json")

    def status(self) -> AdapterStatus:
        path = shutil.which(self.cli)
        if not path:
            return AdapterStatus(
                name=self.name, mode="unavailable",
                detail=(
                    "Omega CLI is not installed, so no run can be submitted. It needs no "
                    "account or API key: it is an open-source npm CLI. The crew's own queue "
                    "and state store are the durable layer in local mode."
                ),
                docs=DOCS,
                checked={"cli": self.cli, "found": None, "enabled": self.enabled,
                         "install": INSTALL},
            )
        if not self.enabled:
            return AdapterStatus(
                name=self.name, mode="unavailable",
                detail="Omega CLI found but adapters.omega.enabled is false.",
                docs=DOCS,
                checked={"cli": self.cli, "found": path, "enabled": False},
            )
        return AdapterStatus(
            name=self.name, mode="live",
            detail="Omega CLI present and enabled; submitting needs a configured provider key.",
            docs=DOCS, checked={"cli": self.cli, "found": path, "enabled": True},
        )

    def submit_run(self, manifest: dict) -> dict:
        status = self.status()
        if status.mode != "live":
            raise AdapterUnavailable(self.name, status.detail, f"install: {INSTALL}")
        raise AdapterUnavailable(
            self.name,
            "submitting a durable run needs an Omega agent spec and a provider key, neither of "
            "which is available in this build",
            "configure a provider and adapters.omega.enabled=true",
        )

    def export_trace_bundle(self, job: dict, events: list[dict], out_path: str | None = None) -> str:
        """Write a local event bundle in Omega's documented trace shape.

        Labelled `producer: nightcourt-local` on purpose: this is the input a real
        Omega run would consume, not evidence of one.
        """
        path = out_path or self.trace_file
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        lines = [
            {
                "type": "run.started",
                "producer": "nightcourt-local",
                "job_id": job["id"],
                "at": job.get("started_at"),
                "note": "local bundle, not an Omega run",
            }
        ]
        for event in events:
            lines.append(
                {
                    "type": "job.event",
                    "producer": "nightcourt-local",
                    "job_id": job["id"],
                    "at": event.get("ts"),
                    "phase": event.get("phase"),
                    "action": event.get("action"),
                    "outcome": event.get("outcome"),
                    "item_id": event.get("item_id"),
                    "test_id": event.get("test_id"),
                }
            )
        lines.append(
            {
                "type": "run.finished",
                "producer": "nightcourt-local",
                "job_id": job["id"],
                "at": job.get("finished_at"),
                "active_seconds": job.get("active_seconds"),
            }
        )
        with open(path, "w", encoding="utf-8") as fh:
            for line in lines:
                fh.write(json.dumps(line, sort_keys=True) + "\n")
        return path
