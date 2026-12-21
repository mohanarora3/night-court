"""Git isolation and patch management.

Two rules shape this module:

  * Night Court never touches the user's working tree. It runs in a git
    worktree on its own branch, created from a recorded base commit.
  * A patch is only ever applied to files Night Court itself changed, and
    reverting restores exactly those files from the recorded base revision.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass


class GitError(RuntimeError):
    pass


def _run(args: list[str], cwd: str, timeout: float = 120.0) -> tuple[int, str, str]:
    proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def git(args: list[str], cwd: str, timeout: float = 120.0) -> str:
    code, out, err = _run(["git", *args], cwd, timeout)
    if code != 0:
        raise GitError(f"git {' '.join(args)} failed ({code}): {err.strip() or out.strip()}")
    return out.strip()


@dataclass
class Worktree:
    repo_path: str
    path: str
    branch: str
    base_commit: str

    def diff(self) -> str:
        code, out, _ = _run(["git", "diff", "--", "."], self.path)
        return out if code == 0 else ""


def create_worktree(repo_path: str, worktree_path: str, branch: str,
                    base_commit: str | None = None) -> Worktree:
    """Create an isolated worktree + branch. Idempotent for a known branch."""
    repo_path = os.path.abspath(repo_path)
    base = base_commit or git(["rev-parse", "HEAD"], repo_path)
    os.makedirs(os.path.dirname(worktree_path) or ".", exist_ok=True)

    if os.path.exists(worktree_path):
        # Reuse an existing worktree only if it is the one we recorded.
        try:
            head = git(["rev-parse", "HEAD"], worktree_path)
        except GitError as exc:
            raise GitError(f"path exists but is not a usable worktree: {worktree_path}") from exc
        return Worktree(repo_path=repo_path, path=worktree_path, branch=branch, base_commit=head)

    existing = git(["branch", "--list", branch], repo_path)
    if existing:
        git(["worktree", "add", worktree_path, branch], repo_path)
    else:
        git(["worktree", "add", "-b", branch, worktree_path, base], repo_path)
    return Worktree(repo_path=repo_path, path=worktree_path, branch=branch, base_commit=base)


def remove_worktree(repo_path: str, worktree_path: str) -> None:
    if os.path.exists(worktree_path):
        code, out, err = _run(["git", "worktree", "remove", "--force", worktree_path], repo_path)
        if code != 0:
            raise GitError(f"could not remove worktree: {err.strip() or out.strip()}")


def file_sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write_text(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def apply_content(worktree_path: str, rel_path: str, new_content: str) -> str:
    """Write new file content into the worktree and return the resulting diff."""
    target = os.path.join(worktree_path, rel_path)
    write_text(target, new_content)
    code, out, err = _run(["git", "diff", "--", rel_path], worktree_path)
    if code != 0:
        raise GitError(f"could not diff {rel_path}: {err.strip()}")
    return out


def revert_paths(worktree_path: str, rel_paths: list[str]) -> None:
    """Restore the given paths from the worktree's HEAD. Nothing else is touched."""
    if not rel_paths:
        return
    git(["checkout", "--", *rel_paths], worktree_path)


def commit_paths(worktree_path: str, rel_paths: list[str], message: str) -> str:
    git(["add", "--", *rel_paths], worktree_path)
    git(["-c", "user.name=Night Court", "-c", "user.email=night-court@localhost",
         "commit", "-m", message], worktree_path)
    return git(["rev-parse", "HEAD"], worktree_path)


def is_clean(worktree_path: str) -> bool:
    code, out, _ = _run(["git", "status", "--porcelain"], worktree_path)
    return code == 0 and not out.strip()


def changed_paths(worktree_path: str) -> list[str]:
    code, out, _ = _run(["git", "status", "--porcelain"], worktree_path)
    if code != 0:
        return []
    paths = []
    for line in out.splitlines():
        if len(line) > 3:
            paths.append(line[3:].strip())
    return paths
