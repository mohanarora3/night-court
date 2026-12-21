"""Fixer strategies and patch safety."""

from helpers import make_config

from nightcourt import patch as gitops
from nightcourt.fixer import Fixer, split_test_id
from nightcourt.logs import StructuredLogger
from nightcourt.store import Store


class NullStore(Store):
    def add_patch(self, *args, **kwargs):  # pragma: no cover - not used here
        return "patch-x"


def make_fixer(tmp_path, repo):
    config = make_config(tmp_path, repo)
    store = Store(str(tmp_path / "state.sqlite3"))
    logger = StructuredLogger("job-test", str(tmp_path / "logs"), store)
    return Fixer(store, logger, config, repo)


def test_split_test_id():
    assert split_test_id("tests/test_a.py::TestK::test_x") == (
        "tests/test_a.py", ["TestK", "test_x"]
    )


def test_wait_for_condition_replaces_sleep_with_bounded_poll(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    proposal, reason = fixer.propose("tests/test_thing.py::test_waits_for_worker")
    assert proposal is not None, reason
    assert proposal.strategy == "wait_for_condition"
    assert "time.sleep(0.001)" not in proposal.new_content
    assert "while not (done)" in proposal.new_content
    assert "assert done" in proposal.new_content  # assertion preserved
    assert "nightcourt_deadline" in proposal.new_content


def test_reset_shared_state_inserts_reset_call(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    proposal, reason = fixer.propose("tests/test_counter.py::test_starts_at_one")
    assert proposal is not None, reason
    assert proposal.strategy == "reset_shared_state"
    assert "counter.reset()" in proposal.new_content
    # inserted inside the function, not at module level
    lines = proposal.new_content.splitlines()
    idx = lines.index("def test_starts_at_one():")
    assert lines[idx + 1].strip() == "counter.reset()"


def test_seed_random_inserts_seed(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    proposal, reason = fixer.propose("tests/test_random.py::test_random_is_small")
    assert proposal is not None, reason
    assert proposal.strategy == "seed_random"
    assert "random.seed(" in proposal.new_content


def test_no_strategy_returns_reason(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    proposal, reason = fixer.propose("tests/test_thing.py::test_other")
    assert proposal is None
    assert "No configured fix strategy" in reason


def test_safety_rejects_removed_assertion(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    old = "def test_x():\n    assert 1 == 1\n"
    new = "def test_x():\n    pass\n"
    problems = fixer._safety_problems(old, new, "tests/test_x.py")
    assert any("removes assertions" in p for p in problems)


def test_safety_rejects_added_skip_marker(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    old = "def test_x():\n    assert 1 == 1\n"
    new = "import pytest\n\n@pytest.mark.skip\ndef test_x():\n    assert 1 == 1\n"
    problems = fixer._safety_problems(old, new, "tests/test_x.py")
    assert any("skip/xfail" in p for p in problems)


def test_apply_and_revert_only_touches_patched_file(tmp_path, demo_repo):
    fixer = make_fixer(tmp_path, demo_repo)
    proposal, reason = fixer.propose("tests/test_counter.py::test_starts_at_one")
    assert proposal is not None, reason
    diff = gitops.apply_content(demo_repo, proposal.file_path, proposal.new_content)
    assert "counter.reset()" in diff
    assert gitops.changed_paths(demo_repo) == ["tests/test_counter.py"]
    gitops.revert_paths(demo_repo, [proposal.file_path])
    assert gitops.changed_paths(demo_repo) == []
