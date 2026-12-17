"""Runs against InMemoryLedger always, and SqlLedger when SQLAlchemy is installed."""
from app.domain.enums import OutcomeResult, Severity
from app.ledger.memory import InMemoryLedger
from tests.helpers import DAY, T0


def ledger_factories():
    fs = [InMemoryLedger]
    try:
        from app.db.session import init_db, make_engine
        from app.db.sql_ledger import SqlLedger

        def make_sql():
            engine = make_engine("sqlite://")
            init_db(engine)
            return SqlLedger(engine)
        fs.append(make_sql)
    except ImportError:
        pass
    return fs


def mk(ledger, sig="s:a", mode="a", at=T0, title="t"):
    return ledger.create_incident(service="s", title=title, logs="l", severity=Severity.HIGH, signature=sig,
                                  failure_mode=mode, summary="sum", opened_at=at)


def test_incident_crud_ordering_and_sync_flag():
    for make in ledger_factories():
        L = make()
        assert L.ping()
        a, b = mk(L, at=T0), mk(L, at=T0 + DAY, title="later")
        assert (a.ref, b.ref) == ("INC-0001", "INC-0002")
        assert [i.id for i in L.list_incidents()] == [2, 1]
        assert [i.id for i in L.incidents_by_signature("s:a")] == [1, 2]
        assert L.get_incident(1).severity == Severity.HIGH and L.get_incident(99) is None
        assert L.failure_modes() == ["a"] and L.get_incident(1).hindsight_synced is False
        L.mark_synced(1)
        assert L.get_incident(1).hindsight_synced is True and L.get_incident(2).hindsight_synced is False


def test_fix_outcome_relapse_history_is_scoped_by_signature():
    for make in ledger_factories():
        L = make()
        a, other = mk(L, sig="s:a"), mk(L, sig="s:b", mode="b")
        f1 = L.add_fix(incident_id=a.id, text="raise limit", canonical_key="raise limit", recommended_at=T0)
        L.add_fix(incident_id=other.id, text="other", canonical_key="other", recommended_at=T0)
        o1 = L.add_outcome(fix_id=f1.id, result=OutcomeResult.FAILED, verified_by="x", notes="n", recorded_at=T0 + DAY)
        o2 = L.add_outcome(fix_id=f1.id, result=OutcomeResult.HELD, verified_by="y", notes="", recorded_at=T0 + 2 * DAY)
        new = mk(L, at=T0 + 5 * DAY)
        r = L.add_relapse(new_incident_id=new.id, original_incident_id=a.id, fix_id=f1.id, outcome_id=o2.id,
                          days_since_fix=3, within_window=True, detected_at=T0 + 5 * DAY)
        hist = L.fix_histories("s:a")
        assert len(hist) == 1 and hist[0].fix.ref == "FIX-0001"
        assert [o.id for o in hist[0].outcomes] == [o1.id, o2.id] and hist[0].outcomes[1].result == OutcomeResult.HELD
        assert [x.ref for x in hist[0].relapses] == [r.ref] and hist[0].relapses[0].within_window is True
        assert len(L.fix_histories("s:b")) == 1 and L.fix_histories("nope") == []
        assert L.get_fix(f1.id).text == "raise limit"


def test_foreign_keys_are_enforced():
    for make in ledger_factories():
        L = make()
        for bad in (lambda: L.add_fix(incident_id=99, text="x", canonical_key="x", recommended_at=T0),
                    lambda: L.add_outcome(fix_id=99, result=OutcomeResult.HELD, verified_by="a", notes="", recorded_at=T0)):
            try:
                bad()
            except Exception:
                continue
            raise AssertionError("expected failure for dangling foreign key")
