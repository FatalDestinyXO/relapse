"""Pydantic API contract. Field names mirror the pipeline dataclasses so results convert with model_validate(asdict(x))."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .domain.enums import (AnalysisStatus, ClaimLevel, ComponentStatus, EvidenceKind, FixGrade, Mode,
                           Severity, StepKind)

MAX_LOG_CHARS = 20_000


class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    service: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    logs: str = Field(default="", max_length=MAX_LOG_CHARS)
    severity_hint: Optional[Severity] = None
    memory_enabled: bool = True

    @field_validator("service", mode="before")
    @classmethod
    def _service(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("title", "logs", mode="before")
    @classmethod
    def _clean(cls, v):
        return v.replace("\x00", "").strip() if isinstance(v, str) else v


class _Out(BaseModel):
    model_config = ConfigDict(use_enum_values=True)


class MemoryStateOut(_Out):
    hindsight: ComponentStatus
    ledger: ComponentStatus
    backend: str
    notes: List[str] = []


class TriageOut(_Out):
    failure_mode: str
    signature: str
    severity: Severity
    summary: str
    confidence: float


class RelapseOut(_Out):
    relapse_ref: Optional[str]
    original_incident_ref: str
    fix_ref: str
    outcome_ref: str
    days_since_fix: int
    within_window: bool
    verification_days: int


class EvidenceOut(_Out):
    id: str
    kind: EvidenceKind
    text: str
    source: str
    grade: Optional[FixGrade] = None
    incident_ref: Optional[str] = None
    fix_ref: Optional[str] = None
    fix_text: Optional[str] = None
    recorded_at: Optional[datetime] = None


class StepOut(_Out):
    text: str
    kind: StepKind
    claim: ClaimLevel
    evidence_ids: List[str] = []
    fix_ref: Optional[str] = None


class RecommendationOut(_Out):
    summary: str
    steps: List[StepOut]


class IncidentAnalysis(_Out):
    incident_ref: Optional[str]
    mode: Mode
    status: AnalysisStatus
    persisted: bool
    memory: MemoryStateOut
    triage: TriageOut
    relapse: Optional[RelapseOut] = None
    evidence: List[EvidenceOut] = []
    recommendation: Optional[RecommendationOut] = None
    questions: List[str] = []
    warnings: List[str] = []


class IncidentSummary(_Out):
    ref: str
    service: str
    title: str
    severity: Severity
    signature: str
    opened_at: datetime
    hindsight_synced: bool


class HealthOut(BaseModel):
    status: str
    version: str
    app_env: str
    verification_days: int
    components: dict
    adapters: dict
    using_fake_adapters: bool
