from app.domain.enums import OutcomeResult
from app.domain.records import FixHistory, FixRecord, OutcomeRecord
from app.domain.relapse import detect_relapse
from tests.helpers import DAY, T0

W = 14


def h(fix_id, outcomes):
    return FixHistory(FixRecord(fix_id, 1, "x", "x", T0), outcomes, [])


def o(oid, fix_id, result, days, who="alice"):
    return OutcomeRecord(oid, fix_id, result, who, "", T0 + days * DAY)


def test_no_verified_held_fix_means_no_relapse():
    assert detect_relapse(T0 + 5 * DAY, [h(1, [])], W) is None
    assert detect_relapse(T0 + 5 * DAY, [h(1, [o(1, 1, OutcomeResult.FAILED, 1)])], W) is None
    assert detect_relapse(T0 + 5 * DAY, [h(1, [o(1, 1, OutcomeResult.HELD, 1, who="")])], W) is None


def test_within_window_and_links():
    f = detect_relapse(T0 + 5 * DAY, [h(1, [o(7, 1, OutcomeResult.HELD, 1)])], W)
    assert (f.original_incident_id, f.fix_id, f.outcome_id, f.days_since_fix, f.within_window) == (1, 1, 7, 4, True)


def test_window_boundary_is_exclusive():
    held = [h(1, [o(1, 1, OutcomeResult.HELD, 0)])]
    assert detect_relapse(T0 + 13 * DAY, held, W).within_window is True
    assert detect_relapse(T0 + 14 * DAY, held, W).within_window is False


def test_outcomes_recorded_after_the_incident_are_ignored():
    assert detect_relapse(T0, [h(1, [o(1, 1, OutcomeResult.HELD, 3)])], W) is None


def test_most_recent_verified_fix_is_chosen():
    hs = [h(1, [o(1, 1, OutcomeResult.HELD, 1)]), h(2, [o(2, 2, OutcomeResult.HELD, 3)])]
    assert detect_relapse(T0 + 6 * DAY, hs, W).fix_id == 2
