"""Tirion adapter (headless coding agent).

Written against Tirion's documented headless reference:
  https://www.tirioncode.com/reference/automate/headless/
  https://www.tirioncode.com/reference/getting-started/install/

Documented facts this adapter relies on (verified by reading those pages):
  * `tirion --prompt "..."` runs one non-interactive turn, answer on stdout.
  * `--cd DIR` chooses the workspace; `-p/--prompt` repeats for multiple turns.
  * `--format result-json` emits one object with `final_text` and `outcome.status`;
    `--result-file FILE` saves it.
  * `--prompt-permission-mode fail-on-ask` makes an unattended run fail rather
    than wait for approval.
  * A provider key must be configured first; without one the CLI exits with
    "no provider is configured". Installing needs no account (verified: tirion
    0.5.0.983). For a subscription login, the provider profile must exist in
    ~/.tirion/config/user-settings.toml before `tirion auth login` starts.
  * Exit codes: 75 provider connection lost (safe to retry), 130/143 cancelled.

Status in this build: NOT installed and NOT configured, so the live path is
unavailable and Fixer uses its deterministic local strategies instead. Nothing
in the logs or report claims a live Tirion run happened.
"""

from __future__ import annotations

import json
import shutil
import subprocess

from .base import AdapterStatus, AdapterUnavailable

DOCS = "https://www.tirioncode.com/reference/automate/headless/"
INSTALL = 'curl -fsSL https://raw.githubusercontent.com/tirioncode/tirion/main/install.sh | sh'


class TirionAdapter:
    name = "tirion"

    def __init__(self, config):
        self.config = config
        self.binary = config.get("fixer.tirion_binary", "tirion") or "tirion"
        self.enabled = bool(config.get("fixer.tirion_enabled", False))

    def status(self) -> AdapterStatus:
        path = shutil.which(self.binary)
        if not path:
            return AdapterStatus(
                name=self.name,
                mode="unavailable",
                detail=(
                    "Tirion CLI is not installed on this machine, so no headless run can be "
                    "made. Fixer is using its deterministic local strategies instead."
                ),
                docs=DOCS,
                checked={"binary": self.binary, "found": None, "enabled": self.enabled,
                         "install": INSTALL},
            )
        if not self.enabled:
            return AdapterStatus(
                name=self.name,
                mode="unavailable",
                detail=(
                    "Tirion CLI is installed but fixer.tirion_enabled is false, and a provider "
                    "key would be required for a live turn."
                ),
                docs=DOCS,
                checked={"binary": self.binary, "found": path, "enabled": False},
            )
        return AdapterStatus(
            name=self.name,
            mode="live",
            detail="Tirion CLI present and enabled; a live turn needs a configured provider key.",
            docs=DOCS,
            checked={"binary": self.binary, "found": path, "enabled": True},
        )

    # ------------------------------------------------------------------- live
    def run_prompt(self, prompt: str, cwd: str, timeout: float = 600.0) -> dict:
        status = self.status()
        if status.mode != "live":
            raise AdapterUnavailable(self.name, status.detail, f"install: {INSTALL}")
        cmd = [
            self.binary,
            "--prompt", prompt,
            "--cd", cwd,
            "--prompt-permission-mode", "fail-on-ask",
            "--format", "result-json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        if proc.returncode != 0:
            raise AdapterUnavailable(
                self.name,
                f"tirion exited {proc.returncode}: {(proc.stderr or proc.stdout or '').strip()[:400]}",
                "configure a provider key (see tirion doctor)",
            )
        try:
            return json.loads(proc.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise AdapterUnavailable(
                self.name, f"tirion did not return result-json: {exc}",
                "check the installed Tirion version",
            ) from exc

    def propose_patch(self, test_id: str, evidence: dict, cwd: str) -> dict | None:
        prompt = (
            "You are the Fixer in Night Court. Propose the smallest honest fix for the flaky "
            f"test {test_id}. Do not delete or weaken assertions, do not add skip/xfail, do not "
            "change unrelated code. Evidence:\n"
            + json.dumps(evidence, indent=1)[:6000]
            + "\nAnswer with a unified diff only."
        )
        return self.run_prompt(prompt, cwd=cwd)
