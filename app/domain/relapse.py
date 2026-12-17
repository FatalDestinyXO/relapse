"""Relapse rule (the headline feature).

A NEW incident is a relapse iff:
  1. its signature (service + canonical failure mode) equals the signature of an earlier incident, AND
  2. that earlier incident had a fix whose LATEST outcome is 'held', named a human verifier, and was
     recorded before the new incident opened.
The relapse is linked to the original incident AND the remediation. Similar-looking logs alone never qualify.

Verification window (default 14 days, RELAPSE_VERIFICATION_DAYS):
  * days_since_fix <  window -> the fix FAILED to hold (grade becomes FAILED)
  * days_since_fix >= window -> the fix is still PROVEN, but the durability limit is recorded
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence

from .enums import OutcomeResult
from .records import FixHistory


@dataclass
class RelapseFinding:
    original_incident_id: int
    fix_id: int
    outcome_id: int
    days_since_fix: int
    within_window: bool


def detect_relapse(opened_at: datetime, histories: Sequence[FixHistory], window_days: int) -> Optional[RelapseFinding]:
    best = None
    for h in histories:
        eligible = [o for o in h.outcomes if o.recorded_at <= opened_at]
        if not eligible:
            continue
        latest = max(eligible, key=lambda o: (o.recorded_at, o.id))
        if latest.result != OutcomeResult.HELD or not latest.verified_by.strip():
            continue
        if best is None or (latest.recorded_at, latest.id) > (best[0].recorded_at, best[0].id):
            best = (latest, h)
    if best is None:
        return None
    outcome, h = best
    days = (opened_at - outcome.recorded_at).days
    return RelapseFinding(h.fix.incident_id, h.fix.id, outcome.id, days, days < window_days)
