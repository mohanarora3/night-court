"""Git provider adapter (pull requests).

GitHub's documented REST endpoint `POST /repos/{owner}/{repo}/pulls` creates a
pull request for a branch. It needs a token with `repo` scope. When no token is
present this adapter refuses instead of pretending, and the local run keeps the
verified commit on its branch.

Night Court never pushes to the base branch and never merges.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request

from .base import AdapterStatus, AdapterUnavailable

DOCS = "https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request"


def parse_remote(repo_path: str, remote: str = "origin") -> tuple[str, str] | None:
    try:
        url = subprocess.run(
            ["git", "-C", repo_path, "remote", "get-url", remote],
            capture_output=True, text=True, timeout=30,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?$", url)
    if not match:
        return None
    return match.group(1), match.group(2)


class GitProviderAdapter:
    name = "git"

    def __init__(self, config):
        self.config = config
        self.provider = config.get("adapters.git.provider", "github") or "github"
        self.token_env = config.get("adapters.git.token_env", "GITHUB_TOKEN") or "GITHUB_TOKEN"
        self.token = os.environ.get(self.token_env, "")
        self.base_branch = config.get("adapters.git.base_branch", "main") or "main"
        self.enabled = bool(config.raw.get("open_pull_request"))

    def status(self, repo_path: str | None = None) -> AdapterStatus:
        remote = parse_remote(repo_path) if repo_path else None
        missing = []
        if not self.token:
            missing.append(f"${self.token_env}")
        if remote is None:
            missing.append("a GitHub remote (origin)")
        if not self.enabled:
            missing.append("open_pull_request=true")
        if missing:
            return AdapterStatus(
                name=self.name, mode="unavailable",
                detail="Pull requests disabled or unconfigured: missing " + ", ".join(missing) + ".",
                docs=DOCS,
                checked={"provider": self.provider, "token_present": bool(self.token),
                         "remote": remote, "enabled": self.enabled},
            )
        assert remote is not None
        return AdapterStatus(
            name=self.name, mode="live",
            detail=f"Ready to open a pull request against {remote[0]}/{remote[1]}.",
            docs=DOCS, checked={"remote": remote},
        )

    def create_pull_request(self, repo_path: str, head: str, title: str, body: str,
                            base: str | None = None, draft: bool = True) -> dict:
        status = self.status(repo_path)
        if status.mode != "live":
            raise AdapterUnavailable(self.name, status.detail,
                                     "set open_pull_request=true and export a token")
        remote = parse_remote(repo_path)
        if remote is None:
            raise AdapterUnavailable(self.name, "no GitHub remote found on the repository")
        owner, repo = remote
        payload = json.dumps(
            {"title": title, "head": head, "base": base or self.base_branch,
             "body": body, "draft": draft}
        ).encode("utf-8")
        request = urllib.request.Request(
            f"https://api.github.com/repos/{owner}/{repo}/pulls",
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:400]
            raise AdapterUnavailable(self.name, f"GitHub API rejected the request: HTTP {exc.code}",
                                     detail) from exc
        except urllib.error.URLError as exc:
            raise AdapterUnavailable(self.name, f"could not reach GitHub: {exc.reason}") from exc
        return {"url": data.get("html_url"), "number": data.get("number"),
                "state": data.get("state"), "draft": data.get("draft")}

    def push_branch(self, repo_path: str, branch: str, remote: str = "origin") -> None:
        """Push the job branch. Never pushes the base branch."""
        if branch == self.base_branch:
            raise AdapterUnavailable(self.name, "refusing to push to the base branch")
        proc = subprocess.run(
            ["git", "-C", repo_path, "push", "-u", remote, branch],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0:
            raise AdapterUnavailable(
                self.name,
                f"git push failed: {(proc.stderr or proc.stdout).strip()[:400]}",
                "check credentials for the remote",
            )
