"""Shared helpers for Night Court's own test suite (imported by the tests)."""

from __future__ import annotations

import os
import subprocess

from nightcourt.config import DEFAULT_CONFIG, Config, _deep_merge


def make_config(tmp_path, repo_path, **overrides) -> Config:
    raw = _deep_merge(DEFAULT_CONFIG, {
        "repo_path": str(repo_path),
        "state_dir": str(tmp_path / "state"),
        "log_dir": str(tmp_path / "logs"),
        "report_dir": str(tmp_path / "reports"),
    })
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(raw.get(key), dict):
            raw[key] = _deep_merge(raw[key], value)
        else:
            raw[key] = value
    return Config(raw=raw, path=None)


def git_repo(tmp_path, files: dict[str, str]) -> str:
    """Create a real git repo containing `files` and commit it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    env = {
        "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", str(tmp_path)),
    }
    for args in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"],
                 ["git", "commit", "-q", "-m", "fixture"]):
        proc = subprocess.run(args, cwd=repo, env=env, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
    return str(repo)


def demo_repo(tmp_path):
    return git_repo(tmp_path, {
        "tests/test_thing.py": (
            "import threading\n"
            "import time\n"
            "\n"
            "\n"
            "def test_waits_for_worker():\n"
            "    done = []\n"
            "    worker = threading.Thread(target=lambda: (time.sleep(0.01), done.append(1)))\n"
            "    worker.start()\n"
            "    time.sleep(0.001)\n"
            "    assert done, \"worker not finished after 1ms\"\n"
            "\n"
            "\n"
            "def test_other():\n"
            "    assert 1 + 1 == 2\n"
        ),
        "src/pkg/counter.py": (
            "class Counter:\n"
            "    def __init__(self):\n"
            "        self.value = 0\n"
            "\n"
            "    def increment(self):\n"
            "        self.value += 1\n"
            "        return self.value\n"
            "\n"
            "    def reset(self):\n"
            "        self.value = 0\n"
            "\n"
            "\n"
            "counter = Counter()\n"
        ),
        "tests/test_counter.py": (
            "from pkg.counter import counter\n"
            "\n"
            "\n"
            "def test_starts_at_one():\n"
            "    assert counter.increment() == 1\n"
        ),
        "tests/test_random.py": (
            "import random\n"
            "\n"
            "\n"
            "def test_random_is_small():\n"
            "    assert random.random() < 1.0\n"
        ),
    })
