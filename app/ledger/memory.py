"""Pure-Python ledger. Same behaviour as SqlLedger (see tests/test_ledger_contract.py)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Dict, List, Optional

from ..domain.enums import OutcomeResult, Severity
from ..domain.records import FixHistory, FixRecord, IncidentRecord, OutcomeRecord, RelapseRecord


class InMemoryLedger:
    def __init__(self) -> None:
        self.incidents: Dict[int, IncidentRecord] = {}
        self.fixes: Dict[int, FixRecord] = {}
        self.outcomes: Dict[int, OutcomeRecord] = {}
        self.relapses: Dict[int, RelapseRecord] = {}

    def ping(self) -> bool:
        return True

    @staticmethod
    def _next(d: dict) -> int:
        return max(d, default=0) + 1

    def create_incident(self, *, service, title, logs, severity: Severity, signature, failure_mode, summary,
                        opened_at: datetime) -> IncidentRecord:
        rec = IncidentRecord(self._next(self.incidents), service, title, logs, severity, signature,
                             failure_mode, summary, opened_at, False)
        self.incidents[rec.id] = rec
        return replace(rec)

    def get_incident(self, incident_id: int) -> Optional[IncidentRecord]:
        r = self.incidents.get(incident_id)
        return replace(r) if r else None

    def list_incidents(self, limit: int = 50) -> List[IncidentRecord]:
        rows = sorted(self.incidents.values(), key=lambda i: (i.opened_at, i.id), reverse=True)
        return [replace(r) for r in rows[:limit]]

    def incidents_by_signature(self, signature: str) -> List[IncidentRecord]:
        rows = sorted((i for i in self.incidents.values() if i.signature == signature), key=lambda i: (i.opened_at, i.id))
        return [replace(r) for r in rows]

    def failure_modes(self) -> List[str]:
        return sorted({i.failure_mode for i in self.incidents.values()})

    def add_fix(self, *, incident_id, text, canonical_key, recommended_at) -> FixRecord:
        if incident_id not in self.incidents:
            raise KeyError(f"unknown incident {incident_id}")
        rec = FixRecord(self._next(self.fixes), incident_id, text, canonical_key, recommended_at)
        self.fixes[rec.id] = rec
        return replace(rec)

    def get_fix(self, fix_id: int) -> Optional[FixRecord]:
        r = self.fixes.get(fix_id)
        return replace(r) if r else None

    def add_outcome(self, *, fix_id, result: OutcomeResult, verified_by, notes, recorded_at) -> OutcomeRecord:
        if fix_id not in self.fixes:
            raise KeyError(f"unknown fix {fix_id}")
        rec = OutcomeRecord(self._next(self.outcomes), fix_id, result, verified_by, notes, recorded_at)
        self.outcomes[rec.id] = rec
        return replace(rec)

    def add_relapse(self, *, new_incident_id, original_incident_id, fix_id, outcome_id, days_since_fix,
                    within_window, detected_at) -> RelapseRecord:
        rec = RelapseRecord(self._next(self.relapses), new_incident_id, original_incident_id, fix_id,
                            outcome_id, days_since_fix, within_window, detected_at)
        self.relapses[rec.id] = rec
        return replace(rec)

    def fix_histories(self, signature: str) -> List[FixHistory]:
        out = []
        for fix in sorted(self.fixes.values(), key=lambda f: f.id):
            if self.incidents[fix.incident_id].signature != signature:
                continue
            outs = sorted((o for o in self.outcomes.values() if o.fix_id == fix.id), key=lambda o: (o.recorded_at, o.id))
            rels = sorted((r for r in self.relapses.values() if r.fix_id == fix.id), key=lambda r: r.id)
            out.append(FixHistory(replace(fix), [replace(o) for o in outs], [replace(r) for r in rels]))
        return out

    def mark_synced(self, incident_id: int) -> None:
        self.incidents[incident_id].hindsight_synced = True
