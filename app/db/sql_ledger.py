from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import Engine, select
from sqlalchemy import text as sql_text
from sqlalchemy.orm import sessionmaker

from ..domain.enums import OutcomeResult, Severity
from ..domain.records import FixHistory, FixRecord, IncidentRecord, OutcomeRecord, RelapseRecord
from .models import FixRow, IncidentRow, OutcomeRow, RelapseRow


def _inc(r: IncidentRow) -> IncidentRecord:
    return IncidentRecord(r.id, r.service, r.title, r.logs, Severity(r.severity), r.signature, r.failure_mode,
                          r.summary, r.opened_at, bool(r.hindsight_synced))


def _fix(r: FixRow) -> FixRecord:
    return FixRecord(r.id, r.incident_id, r.text, r.canonical_key, r.recommended_at)


def _out(r: OutcomeRow) -> OutcomeRecord:
    return OutcomeRecord(r.id, r.fix_id, OutcomeResult(r.result), r.verified_by, r.notes, r.recorded_at)


def _rel(r: RelapseRow) -> RelapseRecord:
    return RelapseRecord(r.id, r.new_incident_id, r.original_incident_id, r.fix_id, r.outcome_id,
                         r.days_since_fix, bool(r.within_window), r.detected_at)


class SqlLedger:
    def __init__(self, engine: Engine) -> None:
        self._sf = sessionmaker(engine, expire_on_commit=False)

    def ping(self) -> bool:
        try:
            with self._sf() as s:
                s.execute(sql_text("SELECT 1"))
            return True
        except Exception:
            return False

    def create_incident(self, *, service, title, logs, severity: Severity, signature, failure_mode, summary,
                        opened_at: datetime) -> IncidentRecord:
        with self._sf() as s, s.begin():
            row = IncidentRow(service=service, title=title, logs=logs, severity=severity.value, signature=signature,
                              failure_mode=failure_mode, summary=summary, opened_at=opened_at, hindsight_synced=False)
            s.add(row)
            s.flush()
            return _inc(row)

    def get_incident(self, incident_id: int) -> Optional[IncidentRecord]:
        with self._sf() as s:
            row = s.get(IncidentRow, incident_id)
            return _inc(row) if row else None

    def list_incidents(self, limit: int = 50) -> List[IncidentRecord]:
        with self._sf() as s:
            rows = s.scalars(select(IncidentRow).order_by(IncidentRow.opened_at.desc(), IncidentRow.id.desc()).limit(limit))
            return [_inc(r) for r in rows]

    def incidents_by_signature(self, signature: str) -> List[IncidentRecord]:
        with self._sf() as s:
            rows = s.scalars(select(IncidentRow).where(IncidentRow.signature == signature)
                             .order_by(IncidentRow.opened_at, IncidentRow.id))
            return [_inc(r) for r in rows]

    def failure_modes(self) -> List[str]:
        with self._sf() as s:
            return sorted(s.scalars(select(IncidentRow.failure_mode).distinct()))

    def add_fix(self, *, incident_id, text, canonical_key, recommended_at) -> FixRecord:
        with self._sf() as s, s.begin():
            row = FixRow(incident_id=incident_id, text=text[:500], canonical_key=canonical_key[:200],
                         recommended_at=recommended_at)
            s.add(row)
            s.flush()
            return _fix(row)

    def get_fix(self, fix_id: int) -> Optional[FixRecord]:
        with self._sf() as s:
            row = s.get(FixRow, fix_id)
            return _fix(row) if row else None

    def add_outcome(self, *, fix_id, result: OutcomeResult, verified_by, notes, recorded_at) -> OutcomeRecord:
        with self._sf() as s, s.begin():
            row = OutcomeRow(fix_id=fix_id, result=result.value, verified_by=verified_by, notes=notes,
                             recorded_at=recorded_at)
            s.add(row)
            s.flush()
            return _out(row)

    def add_relapse(self, *, new_incident_id, original_incident_id, fix_id, outcome_id, days_since_fix,
                    within_window, detected_at) -> RelapseRecord:
        with self._sf() as s, s.begin():
            row = RelapseRow(new_incident_id=new_incident_id, original_incident_id=original_incident_id,
                             fix_id=fix_id, outcome_id=outcome_id, days_since_fix=days_since_fix,
                             within_window=within_window, detected_at=detected_at)
            s.add(row)
            s.flush()
            return _rel(row)

    def fix_histories(self, signature: str) -> List[FixHistory]:
        with self._sf() as s:
            fixes = list(s.scalars(select(FixRow).join(IncidentRow, FixRow.incident_id == IncidentRow.id)
                                   .where(IncidentRow.signature == signature).order_by(FixRow.id)))
            if not fixes:
                return []
            ids = [f.id for f in fixes]
            outs: Dict[int, List[OutcomeRecord]] = {i: [] for i in ids}
            for o in s.scalars(select(OutcomeRow).where(OutcomeRow.fix_id.in_(ids))
                               .order_by(OutcomeRow.recorded_at, OutcomeRow.id)):
                outs[o.fix_id].append(_out(o))
            rels: Dict[int, List[RelapseRecord]] = {i: [] for i in ids}
            for r in s.scalars(select(RelapseRow).where(RelapseRow.fix_id.in_(ids)).order_by(RelapseRow.id)):
                rels[r.fix_id].append(_rel(r))
            return [FixHistory(_fix(f), outs[f.id], rels[f.id]) for f in fixes]

    def mark_synced(self, incident_id: int) -> None:
        with self._sf() as s, s.begin():
            row = s.get(IncidentRow, incident_id)
            if row is not None:
                row.hindsight_synced = True
