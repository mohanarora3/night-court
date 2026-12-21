"""SonarQube adapter (quality gate).

Written against the documented SonarQube Web API endpoint
  GET {host}/api/qualitygates/project_status?projectKey={key}
authenticated with a user token (Bearer / basic with the token as username).

This adapter can read a quality gate for a real project once a host, a project
key and a token are supplied. It cannot run an analysis: that needs the scanner
or the CI action, which this build ships as configuration rather than as a live
call. Nothing here reports a gate as green unless the API said so.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .base import AdapterStatus, AdapterUnavailable

DOCS = "https://docs.sonarsource.com/sonarqube-server/latest/analyzing-source-code/analysis-overview/"


class SonarQubeAdapter:
    name = "sonarqube"

    def __init__(self, config):
        self.host = (config.get("adapters.sonarqube.host") or "").rstrip("/")
        self.project_key = config.get("adapters.sonarqube.project_key") or ""
        self.token_env = config.get("adapters.sonarqube.token_env") or "SONAR_TOKEN"
        self.token = os.environ.get(self.token_env, "")

    def status(self) -> AdapterStatus:
        missing = []
        if not self.host:
            missing.append("adapters.sonarqube.host")
        if not self.project_key:
            missing.append("adapters.sonarqube.project_key")
        if not self.token:
            missing.append(f"${self.token_env}")
        if missing:
            return AdapterStatus(
                name=self.name,
                mode="unavailable",
                detail="Not configured: missing " + ", ".join(missing) + ".",
                docs=DOCS,
                checked={"host": self.host, "project_key": self.project_key,
                         "token_env": self.token_env, "token_present": bool(self.token)},
            )
        return AdapterStatus(
            name=self.name, mode="live",
            detail="Configured; quality gate can be read over the Web API.",
            docs=DOCS,
            checked={"host": self.host, "project_key": self.project_key},
        )

    def quality_gate(self, timeout: float = 30.0) -> dict:
        status = self.status()
        if status.mode != "live":
            raise AdapterUnavailable(self.name, status.detail,
                                     "set the host, project key and token env var")
        url = (
            f"{self.host}/api/qualitygates/project_status?"
            + urllib.parse.urlencode({"projectKey": self.project_key})
        )
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise AdapterUnavailable(
                self.name, f"quality gate request failed: HTTP {exc.code}",
                "check the token scope and project key",
            ) from exc
        except urllib.error.URLError as exc:
            raise AdapterUnavailable(self.name, f"could not reach SonarQube: {exc.reason}",
                                     "check adapters.sonarqube.host") from exc
        project_status = payload.get("projectStatus") or {}
        return {
            "status": project_status.get("status"),
            "conditions": project_status.get("conditions") or [],
            "source": url.split("?")[0],
            "observed": True,
        }

    def analysis_commands(self) -> dict:
        """What a real analysis needs. Documentation, not a claim of a run."""
        return {
            "scanner": "sonar-scanner",
            "config_file": "sonar-project.properties",
            "ci": ".github/workflows/ci.yml (SonarSource/sonarqube-scan-action)",
            "note": (
                "This build writes the configuration but has not run an analysis. A green "
                "quality gate is only real once the API above reports status=OK."
            ),
        }
