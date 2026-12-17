"""Evidence: every historical claim the agent may make is backed by an item with a traceable ID."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Sequence

from .enums import EvidenceKind, FixGrade, OutcomeResult
from .records import FixHistory, IncidentRecord, OutcomeRecord, make_ref

MAX_EVIDENCE_ITEMS = 12


@dataclass
class EvidenceItem:
    id: str
    kind: EvidenceKind
    text: str
    source: str  # "ledger" | "hindsight"
    grade: Optional[FixGrade] = None
    incident_ref: Optional[str] = None
    fix_ref: Optional[str] = None
    fix_text: Optional[str] = None
    recorded_at: Optional[datetime] = None


@dataclass
class FixAssessment:
    grade: FixGrade
    reason: str


def latest_outcome(history: FixHistory) -> Optional[OutcomeRecord]:
    if not history.outcomes:
        return None
    return max(history.outcomes, key=lambda o: (o.recorded_at, o.id))


def grade_fix(history: FixHistory, now: datetime, window_days: int) -> FixAssessment:
    """PROVEN needs: latest outcome 'held', a named human verifier, the verification window elapsed,
    and no relapse inside that window. Nothing the model says can change this."""
    latest = latest_outcome(history)
    if latest is None:
        return FixAssessment(FixGrade.UNVERIFIED, "no outcome recorded yet")
    if latest.result == OutcomeResult.FAILED:
        return FixAssessment(FixGrade.FAILED, f"recorded as failed by {latest.verified_by or 'unknown'}")
    if not latest.verified_by.strip():
        return FixAssessment(FixGrade.UNVERIFIED, "held outcome has no human verifier")
    early = [r for r in history.relapses if r.within_window]
    if early:
        r = min(early, key=lambda x: x.days_since_fix)
        return FixAssessment(FixGrade.FAILED, f"relapsed {r.days_since_fix} days after the fix ({r.ref}), inside the {window_days}-day window")
    days = (now - latest.recorded_at).days
    if days < window_days:
        return FixAssessment(FixGrade.PENDING_VERIFICATION, f"held for {days} of {window_days} verification days (verified by {latest.verified_by})")
    late = [r for r in history.relapses if not r.within_window]
    tail = f"; later recurred ({', '.join(r.ref for r in late)})" if late else ""
    return FixAssessment(FixGrade.PROVEN, f"held through the {window_days}-day window, verified by {latest.verified_by}{tail}")


def build_ledger_evidence(prior: Sequence[IncidentRecord], histories: Sequence[FixHistory],
                          now: datetime, window_days: int) -> List[EvidenceItem]:
    items: List[EvidenceItem] = []
    seen = set()

    def add(item: EvidenceItem) -> None:
        if item.id not in seen:
            seen.add(item.id)
            items.append(item)

    for inc in prior:
        add(EvidenceItem(inc.ref, EvidenceKind.INCIDENT,
                         f"{inc.ref} on {inc.service} ({inc.opened_at:%Y-%m-%d}): {inc.title}",
                         "ledger", incident_ref=inc.ref, recorded_at=inc.opened_at))
    for h in histories:
        a = grade_fix(h, now, window_days)
        latest = latest_outcome(h)
        inc_ref = make_ref("INC", h.fix.incident_id)
        add(EvidenceItem(latest.ref if latest else h.fix.ref,
                         EvidenceKind.OUTCOME if latest else EvidenceKind.FIX,
                         f'Fix {h.fix.ref} from {inc_ref}: "{h.fix.text}" is {a.grade.value} ({a.reason})',
                         "ledger", grade=a.grade, incident_ref=inc_ref, fix_ref=h.fix.ref,
                         fix_text=h.fix.text, recorded_at=latest.recorded_at if latest else h.fix.recommended_at))
        for r in h.relapses:
            where = "inside" if r.within_window else "after"
            add(EvidenceItem(r.ref, EvidenceKind.RELAPSE,
                             f"{r.ref}: {make_ref('INC', r.new_incident_id)} recurred {r.days_since_fix} days after fix "
                             f"{h.fix.ref} ({where} the {window_days}-day verification window)",
                             "ledger", incident_ref=make_ref("INC", r.new_incident_id), fix_ref=h.fix.ref,
                             recorded_at=r.detected_at))
    items.sort(key=lambda e: e.recorded_at or datetime.min, reverse=True)
    return items[:MAX_EVIDENCE_ITEMS]


def hindsight_evidence(hits) -> List[EvidenceItem]:
    """Semantic-memory hits are CONTEXT only. They can never support a 'proven' claim."""
    return [EvidenceItem(f"MEM:{h.id}", EvidenceKind.MEMORY, h.text[:500], "hindsight", grade=FixGrade.CONTEXT)
            for h in hits]
