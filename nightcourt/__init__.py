"""Night Court: an unattended, resumable agent crew that investigates and fixes
flaky tests in Python repositories.

Local mode is the default and needs nothing but Python and git.
"""

from .models import Classification, PatchProposal, RunResult, TestOutcome

__version__ = "0.1.0"

__all__ = ["Classification", "PatchProposal", "RunResult", "TestOutcome", "__version__"]
