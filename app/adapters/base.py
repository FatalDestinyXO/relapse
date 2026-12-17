"""Adapter interfaces. Fakes and real adapters implement the SAME interface and the SAME contract tests."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Protocol, Sequence

from ..domain.enums import Severity
from ..domain.evidence import EvidenceItem
from ..domain.validation import Recommendation


class AdapterError(Exception):
    """Any failure talking to an external service."""


class AdapterTimeout(AdapterError):
    pass


class AdapterUnavailable(AdapterError):
    pass


@dataclass
class TriageInput:
    title: str
    service: str
    logs: str
    severity_hint: Optional[Severity] = None
    known_failure_modes: List[str] = field(default_factory=list)


@dataclass
class TriageResult:
    failure_mode: str          # canonical snake_case label, or "unknown"
    severity: Severity
    summary: str
    confidence: float          # 0..1
    missing_info: List[str] = field(default_factory=list)


@dataclass
class SynthesisInput:
    title: str
    service: str
    signature: str
    triage: TriageResult
    evidence: List[EvidenceItem]
    relapse_note: Optional[str] = None


@dataclass
class MemoryEvent:
    event_id: str              # stable ID; retaining the same ID twice must not duplicate
    content: str
    tags: List[str]
    timestamp: datetime
    context: str = "incident-ledger"


@dataclass
class MemoryHit:
    id: str
    text: str
    score: float
    tags: List[str] = field(default_factory=list)


class GeminiAdapter(Protocol):
    name: str

    async def triage(self, inp: TriageInput) -> TriageResult: ...
    async def synthesize(self, inp: SynthesisInput) -> Recommendation: ...
    async def ping(self) -> bool: ...


class HindsightAdapter(Protocol):
    name: str

    async def ensure_bank(self) -> None: ...
    async def retain(self, event: MemoryEvent) -> None: ...
    async def recall(self, query: str, *, tags: Optional[Sequence[str]] = None, limit: int = 5) -> List[MemoryHit]: ...
    async def reflect(self, query: str) -> str: ...
    async def ping(self) -> bool: ...
