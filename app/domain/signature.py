"""Deterministic incident identity.

A relapse is only declared when the *signature* matches (service + canonical failure mode),
never because two log blobs look alike. The log fingerprint is a secondary, informational signal.
"""
from __future__ import annotations

import hashlib
import re

UNKNOWN_FAILURE_MODE = "unknown"

_SUBS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?z?\b", re.I), "<ts>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<ip>"),
    (re.compile(r"\b0x[0-9a-f]+\b", re.I), "<hex>"),
    (re.compile(r"\d+"), "<n>"),
]
_ERRORISH = re.compile(r"error|exception|fatal|fail|timeout|timed out|refused|killed|oom|exhaust|panic", re.I)
_STOP = {"the", "a", "an", "to", "for", "of", "and", "with", "on", "in", "it", "up"}


def normalize_log_line(line: str) -> str:
    out = line.strip().lower()
    for rx, token in _SUBS:
        out = rx.sub(token, out)
    return re.sub(r"\s+", " ", out)


def log_fingerprint(logs: str, max_lines: int = 200) -> str:
    """Stable hash of the distinct error-like lines, ignoring ids, timestamps and numbers."""
    lines = {normalize_log_line(l) for l in logs.splitlines()[:max_lines] if _ERRORISH.search(l)}
    if not lines:
        return ""
    return hashlib.sha1("\n".join(sorted(lines)).encode("utf-8")).hexdigest()[:12]


def slug_service(service: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", service.strip().lower()).strip("-")


def slug_failure_mode(mode: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", mode.strip().lower()).strip("_") or UNKNOWN_FAILURE_MODE


def make_signature(service: str, failure_mode: str) -> str:
    return f"{slug_service(service)}:{slug_failure_mode(failure_mode)}"


def canonical_fix_key(text: str) -> str:
    """Normalised fix text so the same remediation can be aggregated across incidents."""
    words = re.sub(r"[^a-z0-9\s]", " ", text.lower()).split()
    return " ".join(w for w in words if w not in _STOP)
