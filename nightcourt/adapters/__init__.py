"""External adapters.

Each external service sits behind one narrow boundary with two states: a live
mode that only runs against a documented interface and real credentials, and an
explicitly unavailable mode that raises `AdapterUnavailable` with the exact
reason. There is no third state where a mock pretends to be live.

See docs/integrations.md for the documentation each adapter was written against
and the verification status of each one.
"""

from .base import AdapterStatus, AdapterUnavailable
from .git_provider import GitProviderAdapter
from .omega import OmegaAdapter
from .sonarqube import SonarQubeAdapter
from .tirion import TirionAdapter

__all__ = [
    "AdapterStatus",
    "AdapterUnavailable",
    "GitProviderAdapter",
    "OmegaAdapter",
    "SonarQubeAdapter",
    "TirionAdapter",
]
