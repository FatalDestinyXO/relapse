"""Incident analysis workflow (fixed pipeline, not a free-roaming agent).

 triage -> signature -> [memory ON: relapse check, persist, evidence] -> recall -> synthesize
        -> validate -> persist fixes -> retain to Hindsight
Memory OFF (experimental mode): no ledger reads, no Hindsight calls, no persistent writes of any kind.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Awaitable, Callable, List, Optional, TypeVar

from ..adapters.base import (AdapterError, AdapterTimeout, GeminiAdapter, HindsightAdapter, MemoryEvent,
                             SynthesisInput, TriageInput, TriageResult)
from ..domain.clock import utcnow
from ..domain.enums import AnalysisStatus, ComponentStatus, Mode, Severity, StepKind
from ..domain.evidence import EvidenceItem, build_ledger_evidence, hindsight_evidence
from ..domain.records import make_ref
from ..domain.relapse import RelapseFinding, detect_relapse
from ..domain.signature import UNKNOWN_FAILURE_MODE, canonical_fix_key, make_signature
from ..domain.validation import Recommendation, validate_recommendation
from ..ledger.base import Ledger

log = logging.getLogger("relapse.pipeline")
T = TypeVar("T")


class AnalysisUnavailable(Exception):
    """Triage (the one step we cannot do without) failed."""


@dataclass
class AnalyzeInput:
    title: str
    service: str
    logs: str
    severity_hint: Optional[Severity] = None
    memory_enabled: bool = True
    opened_at: Optional[datetime] = None


@dataclass
class MemoryState:
    hindsight: ComponentStatus
    ledger: ComponentStatus
    backend: str
    notes: List[str] = field(default_factory=list)


@dataclass
class TriageOut:
    failure_mode: str
    signature: str
    severity: Severity
    summary: str
    confidence: float


@dataclass
class RelapseOut:
    relapse_ref: Optional[str]
    original_incident_ref: str
    fix_ref: str
    outcome_ref: str
    days_since_fix: int
    within_window: bool
    verification_days: int


@dataclass
class AnalysisResult:
    incident_ref: Optional[str]
    mode: Mode
    status: AnalysisStatus
    persisted: bool
    memory: MemoryState
    triage: TriageOut
    relapse: Optional[RelapseOut]
    evidence: List[EvidenceItem]
    recommendation: Optional[Recommendation]
    questions: List[str]
    warnings: List[str]


class IncidentService:
    def __init__(self, ledger: Ledger, gemini: GeminiAdapter, hindsight: HindsightAdapter, *,
                 verification_days: int = 14, gemini_timeout: float = 30.0, hindsight_timeout: float = 5.0,
                 clock: Callable[[], datetime] = utcnow):
        self.ledger, self.gemini, self.hindsight = ledger, gemini, hindsight
        self.window, self.gemini_timeout, self.hindsight_timeout, self.clock = (
            verification_days, gemini_timeout, hindsight_timeout, clock)

    @staticmethod
    async def _call(coro: Awaitable[T], timeout: float) -> T:
        try:
            return await asyncio.wait_for(coro, timeout)
        except asyncio.TimeoutError as exc:
            raise AdapterTimeout(f"timed out after {timeout}s") from exc
        except AdapterError:
            raise
        except Exception as exc:  # never let a vendor SDK exception escape unclassified
            raise AdapterError(f"{type(exc).__name__}: {exc}") from exc

    async def analyze(self, inp: AnalyzeInput) -> AnalysisResult:
        now = inp.opened_at or self.clock()
        memory_on = inp.memory_enabled
        mode = Mode.OPERATIONAL if memory_on else Mode.EXPERIMENTAL
        warnings: List[str] = []
        mem = MemoryState(ComponentStatus.OK if memory_on else ComponentStatus.DISABLED,
                          ComponentStatus.OK if memory_on else ComponentStatus.DISABLED, self.hindsight.name)
        if not memory_on:
            mem.notes.append("Experimental mode: no historical context is read and nothing is written.")

        known = self.ledger.failure_modes() if memory_on else []
        try:
            triage = await self._call(self.gemini.triage(TriageInput(
                inp.title, inp.service, inp.logs, inp.severity_hint, known)), self.gemini_timeout)
        except AdapterError as exc:
            raise AnalysisUnavailable(f"triage failed: {exc}") from exc

        signature = make_signature(inp.service, triage.failure_mode)
        tri_out = TriageOut(triage.failure_mode, signature, triage.severity, triage.summary, triage.confidence)

        if triage.missing_info or triage.failure_mode == UNKNOWN_FAILURE_MODE:
            # Not persisted: an 'unknown' signature must never be able to relapse-match anything.
            return AnalysisResult(None, mode, AnalysisStatus.NEEDS_INFO, False, mem, tri_out, None, [], None,
                                  triage.missing_info or ["Please provide the error message or stack trace."], warnings)

        evidence: List[EvidenceItem] = []
        relapse_out: Optional[RelapseOut] = None
        incident = None
        finding: Optional[RelapseFinding] = None

        if memory_on:
            finding = detect_relapse(now, self.ledger.fix_histories(signature), self.window)
            incident = self.ledger.create_incident(
                service=inp.service, title=inp.title, logs=inp.logs, severity=triage.severity,
                signature=signature, failure_mode=triage.failure_mode, summary=triage.summary, opened_at=now)
            rel_rec = None
            if finding:
                rel_rec = self.ledger.add_relapse(
                    new_incident_id=incident.id, original_incident_id=finding.original_incident_id,
                    fix_id=finding.fix_id, outcome_id=finding.outcome_id, days_since_fix=finding.days_since_fix,
                    within_window=finding.within_window, detected_at=now)
                relapse_out = RelapseOut(rel_rec.ref, make_ref("INC", finding.original_incident_id),
                                         make_ref("FIX", finding.fix_id), make_ref("OUT", finding.outcome_id),
                                         finding.days_since_fix, finding.within_window, self.window)
            prior = [i for i in self.ledger.incidents_by_signature(signature) if i.id != incident.id]
            evidence += build_ledger_evidence(prior, self.ledger.fix_histories(signature), now, self.window)
            try:
                hits = await self._call(self.hindsight.recall(
                    f"{inp.service} {triage.failure_mode.replace('_', ' ')} {inp.title}", limit=5), self.hindsight_timeout)
                evidence += hindsight_evidence(hits)
            except AdapterError as exc:
                mem.hindsight = ComponentStatus.DEGRADED
                mem.notes.append("Semantic memory retrieval FAILED; showing ledger evidence only.")
                warnings.append(f"hindsight_recall_failed: {exc}")
                log.warning("hindsight recall failed: %s", exc)

        recommendation: Optional[Recommendation] = None
        try:
            note = None
            if relapse_out:
                where = "inside" if relapse_out.within_window else "after"
                note = (f"Relapse of {relapse_out.original_incident_ref}: fix {relapse_out.fix_ref} recurred "
                        f"{relapse_out.days_since_fix} days later, {where} the {self.window}-day window.")
            raw = await self._call(self.gemini.synthesize(SynthesisInput(
                inp.title, inp.service, signature, triage, evidence, note)), self.gemini_timeout)
            recommendation, vwarn = validate_recommendation(raw, evidence)
            warnings += vwarn
        except AdapterError as exc:
            warnings.append(f"synthesis_unavailable: {exc}")
            log.warning("synthesis failed: %s", exc)

        if memory_on and incident is not None:
            if recommendation:
                for step in recommendation.steps:
                    if step.kind == StepKind.FIX:
                        fix = self.ledger.add_fix(incident_id=incident.id, text=step.text,
                                                  canonical_key=canonical_fix_key(step.text), recommended_at=now)
                        step.fix_ref = fix.ref
            await self._retain(incident, now, signature, triage, recommendation, relapse_out, mem, warnings)

        return AnalysisResult(incident.ref if incident else None, mode, AnalysisStatus.ANALYZED,
                              incident is not None, mem, tri_out, relapse_out, evidence, recommendation, [], warnings)

    async def _retain(self, incident, now, signature, triage: TriageResult, rec, relapse_out, mem: MemoryState,
                      warnings: List[str]) -> None:
        tags = [f"service:{incident.service}", f"sig:{signature}", f"incident:{incident.ref}"]
        events = [MemoryEvent(f"{incident.ref}:opened",
                              f"Incident {incident.ref} on {incident.service}: {incident.title}. Failure mode "
                              f"{triage.failure_mode.replace('_', ' ')}, severity {triage.severity.value}.",
                              tags + ["kind:incident_opened"], now)]
        if relapse_out:
            events.append(MemoryEvent(f"{incident.ref}:relapse",
                                      f"{incident.ref} is a RELAPSE of {relapse_out.original_incident_ref}: fix "
                                      f"{relapse_out.fix_ref} recurred {relapse_out.days_since_fix} days after it was "
                                      f"verified ({'inside' if relapse_out.within_window else 'after'} the "
                                      f"{relapse_out.verification_days}-day window).",
                                      tags + ["kind:relapse"], now))
        fixes = [s for s in (rec.steps if rec else []) if s.fix_ref]
        if fixes:
            events.append(MemoryEvent(f"{incident.ref}:recommendation",
                                      f"Recommended for {incident.ref}: " + "; ".join(f"{s.fix_ref} {s.text}" for s in fixes) + ". Outcome not yet recorded.",
                                      tags + ["kind:recommendation"], now))
        try:
            for ev in events:
                await self._call(self.hindsight.retain(ev), self.hindsight_timeout)
            self.ledger.mark_synced(incident.id)
        except AdapterError as exc:
            mem.hindsight = ComponentStatus.DEGRADED
            mem.notes.append("Incident saved to the ledger but NOT to semantic memory (will need re-sync).")
            warnings.append(f"hindsight_retain_failed: {exc}")
            log.warning("hindsight retain failed: %s", exc)
