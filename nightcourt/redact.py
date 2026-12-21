"""Credential redaction.

Logs, reports and evidence bundles must never carry secrets. Every string that
reaches a log file, the event table or a report goes through `redact_text`.
"""

from __future__ import annotations

import re
from typing import Any

# Keys whose values are always masked, whatever they look like.
SENSITIVE_KEYS = {
    "token",
    "access_token",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "client_secret",
    "authorization",
    "auth",
    "cookie",
    "private_key",
    "sonar_token",
    "github_token",
    "omega_api_key",
    "openai_api_key",
}

# Value shapes that are secret wherever they appear.
_VALUE_PATTERNS = [
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsqu_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{12,}"),
    re.compile(r"(?i)\b(token|api[_-]?key|password|secret)\s*[=:]\s*([^\s,;\"']{6,})"),
]

_MASK = "***REDACTED***"


def redact_text(value: str) -> str:
    """Mask secret-looking substrings in one string."""
    if not isinstance(value, str):
        return value
    out = value
    for pattern in _VALUE_PATTERNS:
        if pattern.groups >= 2:
            out = pattern.sub(lambda m: f"{m.group(1)}={_MASK}", out)
        else:
            out = pattern.sub(_MASK, out)
    return out


def redact_obj(obj: Any) -> Any:
    """Recursively mask secrets in a JSON-shaped object."""
    if isinstance(obj, dict):
        out = {}
        for key, val in obj.items():
            if isinstance(key, str) and key.lower() in SENSITIVE_KEYS:
                out[key] = _MASK
            else:
                out[key] = redact_obj(val)
        return out
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj
