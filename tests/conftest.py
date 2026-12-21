"""pytest fixtures for Night Court's own test suite."""

import pytest
from helpers import demo_repo as _demo_repo


@pytest.fixture()
def demo_repo(tmp_path):
    return _demo_repo(tmp_path)
