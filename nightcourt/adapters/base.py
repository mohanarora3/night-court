"""Shared adapter plumbing: status reporting and the unavailable error."""

from __future__ import annotations

from dataclasses import dataclass, field


class AdapterUnavailable(RuntimeError):
    """Raised when an adapter cannot act because it is not configured or missing.

    Carries the exact blocker so it can be logged and reported verbatim.
    """

    def __init__(self, adapter: str, reason: str, remedy: str = ""):
        self.adapter = adapter
        self.reason = reason
        self.remedy = remedy
        super().__init__(f"{adapter} unavailable: {reason}" + (f" ({remedy})" if remedy else ""))


@dataclass
class AdapterStatus:
    name: str
    mode: str  # live | unavailable
    detail: str = ""
    docs: str | None = None
    checked: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "mode": self.mode,
            "detail": self.detail,
            "docs": self.docs,
            "checked": self.checked,
        }
