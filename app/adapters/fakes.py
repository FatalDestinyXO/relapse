"""Deterministic fakes with failure injection. They are labelled 'fake' everywhere they surface
(health, analysis responses) so a demo can never pass them off as the real services."""
from __future__ import annotations

import asyncio
import re
from typing import Dict, List, Optional, Sequence

from ..domain.enums import ClaimLevel, FixGrade, Severity, StepKind
from ..domain.signature import UNKNOWN_FAILURE_MODE
from ..domain.validation import RecStep, Recommendation
from .base import (AdapterTimeout, AdapterUnavailable, MemoryEvent, MemoryHit, SynthesisInput,
                   TriageInput, TriageResult)

_RULES = [
    ("db_connection_pool_exhausted", ["connection pool", "pool exhausted", "too many connections", "remaining connection slots"]),
    ("out_of_memory", ["outofmemory", "out of memory", "oomkilled", "oom-kill", "killed process"]),
    ("upstream_timeout", ["timed out", "timeout", "deadline exceeded"]),
    ("disk_full", ["no space left", "disk full"]),
    ("tls_certificate_expired", ["certificate has expired", "x509", "certificate expired"]),
]

_GENERIC_STEPS: Dict[str, List[tuple]] = {
    "db_connection_pool_exhausted": [
        (StepKind.INVESTIGATE, "Check active vs idle connections and look for leaked connections or long-running queries."),
        (StepKind.FIX, "Raise the pool limit temporarily and add a connection-acquire timeout."),
    ],
    "out_of_memory": [
        (StepKind.INVESTIGATE, "Compare memory growth against the last deploy and capture a heap profile."),
        (StepKind.FIX, "Raise the memory limit as a stopgap and roll back the most recent change if memory grows after deploy."),
    ],
    "upstream_timeout": [
        (StepKind.INVESTIGATE, "Identify which upstream dependency is slow and check its status."),
        (StepKind.FIX, "Add a circuit breaker and tune client timeouts and retries."),
    ],
    "disk_full": [
        (StepKind.INVESTIGATE, "Find the largest directories and confirm log rotation is running."),
        (StepKind.FIX, "Free space by pruning old logs and add disk usage alerting."),
    ],
    "tls_certificate_expired": [
        (StepKind.FIX, "Renew the certificate and verify the full chain is served."),
    ],
}


class FakeGemini:
    name = "fake"

    def __init__(self, fail: Optional[str] = None, misbehave: Optional[str] = None):
        self.fail = fail            # None | "triage" | "synthesize" | "all"
        self.misbehave = misbehave  # None | "hallucinate" | "overclaim"
        self.triage_calls = 0
        self.synthesize_calls = 0

    async def ping(self) -> bool:
        return self.fail != "all"

    async def triage(self, inp: TriageInput) -> TriageResult:
        self.triage_calls += 1
        if self.fail in ("triage", "all"):
            raise AdapterUnavailable("fake gemini triage failure")
        text = f"{inp.title}\n{inp.logs}".lower()
        mode = UNKNOWN_FAILURE_MODE
        for label, needles in _RULES:
            if any(n in text for n in needles):
                mode = label
                break
        missing: List[str] = []
        if mode == UNKNOWN_FAILURE_MODE:
            missing = ["Which error message or stack trace did you observe?",
                       "When did it start, and what changed (deploys, config, traffic)?"]
        sev = inp.severity_hint or (Severity.HIGH if mode in ("db_connection_pool_exhausted", "out_of_memory") else Severity.MEDIUM)
        return TriageResult(mode, sev, f"{inp.service}: {mode.replace('_', ' ')}", 0.9 if mode != UNKNOWN_FAILURE_MODE else 0.2, missing)

    async def synthesize(self, inp: SynthesisInput):
        self.synthesize_calls += 1
        if self.fail in ("synthesize", "all"):
            raise AdapterUnavailable("fake gemini synthesis failure")
        if self.misbehave == "hallucinate":
            return Recommendation("This fix is proven.", [
                RecStep("Apply the proven fix", StepKind.FIX, ClaimLevel.PROVEN, ["OUT-9999"])])
        if self.misbehave == "overclaim":
            cited = [e.id for e in inp.evidence][:1]
            return Recommendation("Proven.", [RecStep("Do the thing", StepKind.FIX, ClaimLevel.PROVEN, cited)])
        steps: List[RecStep] = []
        for e in inp.evidence:
            if e.grade == FixGrade.PROVEN and e.fix_text:
                steps.append(RecStep(e.fix_text, StepKind.FIX, ClaimLevel.PROVEN, [e.id]))
            elif e.grade == FixGrade.FAILED and e.fix_text:
                steps.append(RecStep(f"Do not repeat: {e.fix_text}", StepKind.INVESTIGATE, ClaimLevel.FAILED_BEFORE, [e.id]))
        for kind, text in _GENERIC_STEPS.get(inp.triage.failure_mode, []):
            steps.append(RecStep(text, kind, ClaimLevel.HYPOTHESIS, []))
        if not steps:
            steps.append(RecStep("Gather more diagnostics before changing anything.", StepKind.INVESTIGATE, ClaimLevel.HYPOTHESIS, []))
        return Recommendation(f"Recommended actions for {inp.triage.failure_mode.replace('_', ' ')}.", steps)


_TOKEN = re.compile(r"[a-z0-9_]+")


def _tokens(text: str) -> set:
    return set(_TOKEN.findall(text.lower()))


class FakeHindsight:
    name = "fake"

    def __init__(self, store: Optional[Dict[str, dict]] = None, fail: Optional[str] = None, delay: float = 0.0):
        self.store: Dict[str, dict] = store if store is not None else {}  # share to simulate separate sessions
        self.fail = fail      # None | "unavailable" | "timeout"
        self.delay = delay
        self.retain_calls = 0
        self.recall_calls = 0

    async def _gate(self) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail == "unavailable":
            raise AdapterUnavailable("fake hindsight unavailable")
        if self.fail == "timeout":
            raise AdapterTimeout("fake hindsight timeout")

    async def ping(self) -> bool:
        return self.fail is None

    async def ensure_bank(self) -> None:
        await self._gate()

    async def retain(self, event: MemoryEvent) -> None:
        self.retain_calls += 1
        await self._gate()
        self.store[event.event_id] = {"content": event.content, "tags": list(event.tags), "timestamp": event.timestamp}

    async def recall(self, query: str, *, tags: Optional[Sequence[str]] = None, limit: int = 5) -> List[MemoryHit]:
        self.recall_calls += 1
        await self._gate()
        q = _tokens(query)
        hits = []
        for eid, rec in self.store.items():
            if tags and not set(tags) <= set(rec["tags"]):
                continue
            overlap = len(q & _tokens(rec["content"]))
            if overlap and q:
                hits.append(MemoryHit(eid, rec["content"], overlap / len(q), list(rec["tags"])))
        hits.sort(key=lambda h: (-h.score, h.id))
        return hits[:limit]

    async def reflect(self, query: str) -> str:
        await self._gate()
        return f"[fake reflect] {len(self.store)} memories on file; no real reasoning performed."
