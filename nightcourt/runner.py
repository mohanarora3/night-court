"""Test-runner adapter.

One narrow boundary between the crew and whatever actually executes a Python
test suite. The default is pytest, invoked in a way that loads our recording
plugin; a `custom` command is supported when it honours NIGHTCOURT_JUNIT_FILE.

Nothing here shells out through a string: commands are argument lists, and each
run gets its own process group so a timeout kills the whole tree.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field

from . import parser
from .config import Config
from .logs import now_iso
from .models import RunResult, TestOutcome

PKG_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEST_CONFIG_FILES = (
    "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "conftest.py",
    "noxfile.py", "requirements.txt", "setup.py",
)


@dataclass
class RepoInfo:
    path: str
    is_git: bool = False
    git_root: str | None = None
    base_commit: str | None = None
    branch: str | None = None
    dirty: bool = False
    python_files: int = 0
    test_files: int = 0
    config_files: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "is_git": self.is_git,
            "git_root": self.git_root,
            "base_commit": self.base_commit,
            "branch": self.branch,
            "dirty": self.dirty,
            "python_files": self.python_files,
            "test_files": self.test_files,
            "config_files": self.config_files,
            "problems": self.problems,
        }


def _git(repo: str, *args: str) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", "-C", repo, *args], capture_output=True, text=True, timeout=60
    )
    return proc.returncode, (proc.stdout or "").strip()


def inspect_repo(path: str) -> RepoInfo:
    """Validate the target as a Python repository and capture its revision."""
    info = RepoInfo(path=os.path.abspath(path))
    if not os.path.isdir(info.path):
        info.problems.append(f"repository path does not exist: {info.path}")
        return info

    code, root = _git(info.path, "rev-parse", "--show-toplevel")
    if code == 0 and root:
        info.is_git = True
        info.git_root = root
        _, commit = _git(info.path, "rev-parse", "HEAD")
        info.base_commit = commit or None
        _, branch = _git(info.path, "rev-parse", "--abbrev-ref", "HEAD")
        info.branch = branch or None
        _, status = _git(info.path, "status", "--porcelain")
        info.dirty = bool(status)
    else:
        info.problems.append(
            "target is not a git repository; Night Court needs git to isolate its work"
        )

    python_files = 0
    test_files = 0
    for _base, dirs, files in os.walk(info.path):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv", "venv",
                                                "__pycache__", ".nightcourt", ".tox")]
        for name in files:
            if name.endswith(".py"):
                python_files += 1
                if name.startswith("test_") or name.endswith("_test.py"):
                    test_files += 1
    info.python_files = python_files
    info.test_files = test_files
    info.config_files = [f for f in TEST_CONFIG_FILES if os.path.exists(os.path.join(info.path, f))]
    if python_files == 0:
        info.problems.append("no Python files found in the target repository")
    if test_files == 0 and not os.path.isdir(os.path.join(info.path, "tests")):
        info.problems.append("no test files (test_*.py) and no tests/ directory found")
    return info


class TestRunner:
    def __init__(self, repo_path: str, config: Config, tmp_dir: str | None = None,
                 python_exec: str | None = None):
        self.repo_path = os.path.abspath(repo_path)
        self.config = config
        self.python_exec = python_exec or sys.executable
        self.tmp_dir = tmp_dir or os.path.join(config.state_dir, "tmp")
        os.makedirs(self.tmp_dir, exist_ok=True)
        self.runner_kind = config.raw.get("runner", "pytest")

    # ------------------------------------------------------------------ setup
    def _base_command(self) -> list[str]:
        cmd = list(self.config.raw["test_command"])
        if cmd and cmd[0] in ("python", "python3"):
            cmd[0] = self.python_exec
        return cmd

    def _command(self, tests: list[str] | None, results_path: str,
                 junit_path: str) -> list[str]:
        cmd = self._base_command()
        if self.runner_kind == "pytest":
            cmd += [
                "-p", "nightcourt.ordering_plugin",
                "-q", "--no-header",
                "--tb=short",
                f"--junitxml={junit_path}",
            ]
            if tests:
                cmd += list(tests)
        else:
            if tests:
                cmd += list(tests)
        return cmd

    def _env(self, seed: int | None, order_mode: str, results_path: str,
             order_path: str, order_seed: int | None = None) -> dict:
        env = dict(os.environ)
        env["NIGHTCOURT_RESULTS_FILE"] = results_path
        env["NIGHTCOURT_JUNIT_FILE"] = os.path.join(self.tmp_dir, "custom-junit.xml")
        env["NIGHTCOURT_ORDER"] = order_mode
        env["NIGHTCOURT_ORDER_FILE"] = order_path
        env["NIGHTCOURT_TEST_TIMEOUT"] = str(self.config.raw["per_test_timeout_s"])
        env["PYTHONPATH"] = os.pathsep.join(
            [p for p in (PKG_PARENT, env.get("PYTHONPATH", "")) if p]
        )
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if seed is not None:
            env["NIGHTCOURT_SEED"] = str(seed)
        else:
            env.pop("NIGHTCOURT_SEED", None)
        if order_seed is not None:
            env["NIGHTCOURT_ORDER_SEED"] = str(order_seed)
        else:
            env.pop("NIGHTCOURT_ORDER_SEED", None)
        return env

    # -------------------------------------------------------------------- run
    def run(
        self,
        tests: list[str] | None = None,
        seed: int | None = None,
        order_mode: str = "as-is",
        timeout_s: float | None = None,
        run_number: int | None = None,
        order_seed: int | None = None,
    ) -> RunResult:
        token = f"{int(time.time() * 1000)}-{os.getpid()}-{run_number or 0}"
        results_path = os.path.join(self.tmp_dir, f"results-{token}.json")
        order_path = os.path.join(self.tmp_dir, f"order-{token}.json")
        junit_path = os.path.join(self.tmp_dir, f"junit-{token}.xml")
        for path in (results_path, order_path, junit_path):
            if os.path.exists(path):
                os.remove(path)

        cmd = self._command(tests, results_path, junit_path)
        env = self._env(seed, order_mode, results_path, order_path, order_seed)
        timeout_s = float(timeout_s or self.config.raw["whole_run_timeout_s"])

        started_at = now_iso()
        t0 = time.monotonic()
        timed_out = False
        proc = subprocess.Popen(
            cmd,
            cwd=self.repo_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()
            stdout, stderr = proc.communicate()
        duration = time.monotonic() - t0

        outcomes: list[TestOutcome] = []
        collected = 0
        if self.runner_kind == "pytest" and os.path.exists(results_path):
            outcomes, meta = parser.parse_results_json(results_path)
            collected = meta.get("collected") or 0
        elif self.runner_kind == "custom":
            custom_junit = env["NIGHTCOURT_JUNIT_FILE"]
            if os.path.exists(custom_junit):
                outcomes, meta = parser.parse_junit(custom_junit)
                collected = meta.get("collected") or 0
        elif os.path.exists(junit_path):
            outcomes, meta = parser.parse_junit(junit_path)
            collected = meta.get("collected") or 0

        result = RunResult(
            exit_code=proc.returncode if proc.returncode is not None else -9,
            timed_out=timed_out,
            duration_s=duration,
            order_mode=order_mode,
            seed=seed,
            scope="subset" if tests else "suite",
            outcomes=outcomes,
            command=cmd,
            stdout_tail=(stdout or "")[-4000:],
            stderr_tail=(stderr or "")[-4000:],
            results_path=results_path if os.path.exists(results_path) else None,
            collected=collected,
        )
        result.started_at = started_at  # type: ignore[attr-defined]
        result.ended_at = now_iso()  # type: ignore[attr-defined]
        return result

    def doctor(self) -> dict:
        """What the runner needs, and whether it is here."""
        info = inspect_repo(self.repo_path)
        cmd = self._base_command()
        found = shutil.which(cmd[0]) if cmd else None
        return {
            "repo": info.to_dict(),
            "runner": self.runner_kind,
            "command": cmd,
            "command_executable": found,
            "python": sys.version.split()[0],
            "git": shutil.which("git"),
        }
