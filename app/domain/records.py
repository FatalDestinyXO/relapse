from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from .enums import OutcomeResult, Severity


def make_ref(prefix: str, n: int) -> str:
    return f"{prefix}-{n:04d}"


def parse_ref(prefix: str, ref: str) -> Optional[int]:
    head = prefix + "-"
    if ref.startswith(head) and ref[len(head):].isdigit():
        return int(ref[len(head):])
    return None


@dataclass
class IncidentRecord:
    id: int
    service: str
    title: str
    logs: str
    severity: Severity
    signature: str
    failure_mode: str
    summary: str
    opened_at: datetime
    hindsight_synced: bool = False

    @property
    def ref(self) -> str:
        return make_ref("INC", self.id)


@dataclass
class FixRecord:
    id: int
    incident_id: int
    text: str
    canonical_key: str
    recommended_at: datetime

    @property
    def ref(self) -> str:
        return make_ref("FIX", self.id)


@dataclass
class OutcomeRecord:
    id: int
    fix_id: int
    result: OutcomeResult
    verified_by: str
    notes: str
    recorded_at: datetime

    @property
    def ref(self) -> str:
        return make_ref("OUT", self.id)


@dataclass
class RelapseRecord:
    id: int
    new_incident_id: int
    original_incident_id: int
    fix_id: int
    outcome_id: int
    days_since_fix: int
    within_window: bool
    detected_at: datetime

    @property
    def ref(self) -> str:
        return make_ref("REL", self.id)


@dataclass
class FixHistory:
    fix: FixRecord
    outcomes: List[OutcomeRecord] = field(default_factory=list)
    relapses: List[RelapseRecord] = field(default_factory=list)
