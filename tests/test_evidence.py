from datetime import timedelta

from app.domain.enums import FixGrade, OutcomeResult
from app.domain.evidence import grade_fix
from app.domain.records import FixHistory, FixRecord, OutcomeRecord, RelapseRecord
from tests.helpers import DAY, T0

W = 14


def hist(outcomes=(), relapses=()):
    return FixHistory(FixRecord(1, 1, "raise pool limit", "raise pool limit", T0), list(outcomes), list(relapses))


def out(result, days, who="alice", oid=1):
    return OutcomeRecord(oid, 1, result, who, "", T0 + days * DAY)


def rel(days, within, rid=1):
    return RelapseRecord(rid, 2, 1, 1, 1, days, within, T0)


def test_no_outcome_is_unverified():
    assert grade_fix(hist(), T0, W).grade == FixGrade.UNVERIFIED


def test_failed_outcome():
    assert grade_fix(hist([out(OutcomeResult.FAILED, 1)]), T0 + 5 * DAY, W).grade == FixGrade.FAILED


def test_held_without_verifier_is_unverified():
    assert grade_fix(hist([out(OutcomeResult.HELD, 1, who=" ")]), T0 + 30 * DAY, W).grade == FixGrade.UNVERIFIED


def test_pending_then_proven_at_window_boundary():
    h = hist([out(OutcomeResult.HELD, 0)])
    assert grade_fix(h, T0 + 13 * DAY, W).grade == FixGrade.PENDING_VERIFICATION
    assert grade_fix(h, T0 + 14 * DAY, W).grade == FixGrade.PROVEN


def test_relapse_inside_window_fails_the_fix():
    a = grade_fix(hist([out(OutcomeResult.HELD, 0)], [rel(4, True)]), T0 + 40 * DAY, W)
    assert a.grade == FixGrade.FAILED and "REL-0001" in a.reason


def test_relapse_after_window_keeps_proven_but_notes_it():
    a = grade_fix(hist([out(OutcomeResult.HELD, 0)], [rel(30, False)]), T0 + 40 * DAY, W)
    assert a.grade == FixGrade.PROVEN and "later recurred" in a.reason


def test_latest_outcome_wins():
    h = hist([out(OutcomeResult.HELD, 0, oid=1), out(OutcomeResult.FAILED, 2, oid=2)])
    assert grade_fix(h, T0 + 30 * DAY, W).grade == FixGrade.FAILED
