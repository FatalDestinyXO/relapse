"""Evidence-integrity validator: the last gate between the LLM and the user."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import List, Optional, Sequence, Tuple

from .enums import ClaimLevel, FixGrade, StepKind
from .evidence import EvidenceItem


@dataclass
class RecStep:
    text: str
    kind: StepKind
    claim: ClaimLevel
    evidence_ids: List[str] = field(default_factory=list)
    fix_ref: Optional[str] = None  # filled in when the fix is persisted


@dataclass
class Recommendation:
    summary: str
    steps: List[RecStep]


DOWNGRADE_SUMMARY = ("Some model claims could not be verified against recorded evidence and were downgraded. "
                     "Rely on the per-step evidence labels.")


def validate_recommendation(rec: Recommendation, evidence: Sequence[EvidenceItem]) -> Tuple[Recommendation, List[str]]:
    by_id = {e.id: e for e in evidence}
    warnings: List[str] = []
    steps: List[RecStep] = []
    for i, step in enumerate(rec.steps, 1):
        ids: List[str] = []
        for eid in step.evidence_ids:
            if eid not in by_id:
                warnings.append(f"step {i}: removed unknown evidence id '{eid}'")
            elif eid not in ids:
                ids.append(eid)
        grades = {by_id[e].grade for e in ids}
        claim = step.claim
        if claim == ClaimLevel.PROVEN and FixGrade.PROVEN not in grades:
            warnings.append(f"step {i}: 'proven' claim has no human-verified proven evidence; downgraded to hypothesis")
            claim = ClaimLevel.HYPOTHESIS
        elif claim == ClaimLevel.FAILED_BEFORE and FixGrade.FAILED not in grades:
            warnings.append(f"step {i}: 'failed_before' claim has no failed-fix evidence; downgraded to hypothesis")
            claim = ClaimLevel.HYPOTHESIS
        steps.append(replace(step, evidence_ids=ids, claim=claim))
    summary = rec.summary if not warnings else DOWNGRADE_SUMMARY
    return Recommendation(summary=summary, steps=steps), warnings
