import pytest

from app.adapters.fakes import FakeGemini, FakeHindsight
from app.domain.enums import (AnalysisStatus, ClaimLevel, ComponentStatus, FixGrade, Mode, OutcomeResult)
from app.services.pipeline import AnalysisUnavailable
from tests.helpers import DAY, T0, first_fix_ref, inp, make_service, run


def grades(result):
    return {e.id: e.grade for e in result.evidence}


# 1. completely new incident
def test_new_incident_is_persisted_and_recommendations_are_hypotheses():
    s = make_service()
    r = run(s.svc.analyze(inp()))
    assert r.status == AnalysisStatus.ANALYZED and r.incident_ref == "INC-0001" and r.persisted
    assert r.triage.signature == "payments-api:db_connection_pool_exhausted"
    assert r.relapse is None and r.evidence == []
    assert r.recommendation.steps and all(st.claim == ClaimLevel.HYPOTHESIS for st in r.recommendation.steps)
    assert "INC-0001:opened" in s.hs.store and s.ledger.incidents[1].hindsight_synced is True
    assert first_fix_ref(r) == "FIX-0001"


# 2. incident that has occurred before (no recorded outcome => not a relapse, fix unverified)
def test_repeat_incident_surfaces_history_but_is_not_a_relapse():
    s = make_service()
    run(s.svc.analyze(inp(at=T0)))
    r = run(s.svc.analyze(inp(at=T0 + 3 * DAY)))
    assert r.relapse is None
    assert "INC-0001" in grades(r) and grades(r)["FIX-0001"] == FixGrade.UNVERIFIED
    assert any(e.id.startswith("MEM:") and e.grade == FixGrade.CONTEXT for e in r.evidence)


# 3a. resolved incident returns INSIDE the window => relapse, fix becomes FAILED
def test_relapse_inside_window():
    s = make_service()
    a = run(s.svc.analyze(inp(at=T0)))
    out = s.ledger.add_outcome(fix_id=1, result=OutcomeResult.HELD, verified_by="alice", notes="", recorded_at=T0 + DAY)
    r = run(s.svc.analyze(inp(at=T0 + 5 * DAY)))
    assert r.relapse.relapse_ref == "REL-0001" and r.relapse.original_incident_ref == "INC-0001"
    assert (r.relapse.fix_ref, r.relapse.outcome_ref, r.relapse.days_since_fix, r.relapse.within_window) == ("FIX-0001", out.ref, 4, True)
    assert grades(r)[out.ref] == FixGrade.FAILED and "REL-0001" in grades(r)
    failed_steps = [st for st in r.recommendation.steps if st.claim == ClaimLevel.FAILED_BEFORE]
    assert failed_steps and failed_steps[0].evidence_ids == [out.ref]
    assert s.ledger.relapses[1].new_incident_id == 2 and "INC-0002:relapse" in s.hs.store


# 3b. resolved incident returns AFTER the window => still a relapse record, but the fix stays proven
def test_relapse_after_window_keeps_fix_proven():
    s = make_service()
    run(s.svc.analyze(inp(at=T0)))
    out = s.ledger.add_outcome(fix_id=1, result=OutcomeResult.HELD, verified_by="alice", notes="", recorded_at=T0 + DAY)
    r = run(s.svc.analyze(inp(at=T0 + 30 * DAY)))
    assert r.relapse.within_window is False and grades(r)[out.ref] == FixGrade.PROVEN
    proven = [st for st in r.recommendation.steps if st.claim == ClaimLevel.PROVEN]
    assert proven and proven[0].evidence_ids == [out.ref] and proven[0].fix_ref == "FIX-0002"


# 4. previously recommended fix failed
def test_failed_fix_is_flagged_and_no_relapse_is_declared():
    s = make_service()
    run(s.svc.analyze(inp(at=T0)))
    out = s.ledger.add_outcome(fix_id=1, result=OutcomeResult.FAILED, verified_by="bob", notes="no effect", recorded_at=T0 + DAY)
    r = run(s.svc.analyze(inp(at=T0 + 2 * DAY)))
    assert r.relapse is None and grades(r)[out.ref] == FixGrade.FAILED
    assert any(st.claim == ClaimLevel.FAILED_BEFORE for st in r.recommendation.steps)


def test_different_failure_mode_or_service_never_relapses():
    s = make_service()
    run(s.svc.analyze(inp(at=T0)))
    s.ledger.add_outcome(fix_id=1, result=OutcomeResult.HELD, verified_by="alice", notes="", recorded_at=T0 + DAY)
    other_mode = run(s.svc.analyze(inp(title="disk full", logs="ERROR no space left on device", at=T0 + 3 * DAY)))
    other_service = run(s.svc.analyze(inp(service="orders-api", at=T0 + 3 * DAY)))
    assert other_mode.relapse is None and other_service.relapse is None


# 5. insufficient information
def test_insufficient_info_asks_questions_and_persists_nothing():
    s = make_service()
    r = run(s.svc.analyze(inp(title="Something is off", logs="it broke")))
    assert r.status == AnalysisStatus.NEEDS_INFO and r.recommendation is None and r.questions
    assert not r.persisted and s.ledger.incidents == {} and s.hs.store == {} and s.gemini.synthesize_calls == 0


# 6. memory disabled
def test_memory_off_reads_and_writes_nothing():
    s = make_service()
    run(s.svc.analyze(inp(at=T0)))
    store_before, retains, recalls = dict(s.hs.store), s.hs.retain_calls, s.hs.recall_calls
    r = run(s.svc.analyze(inp(at=T0 + 2 * DAY, memory=False)))
    assert r.mode == Mode.EXPERIMENTAL and r.incident_ref is None and not r.persisted
    assert r.evidence == [] and r.relapse is None
    assert r.memory.hindsight == ComponentStatus.DISABLED and r.memory.ledger == ComponentStatus.DISABLED
    assert s.hs.recall_calls == recalls  # Hindsight was not even queried
    assert s.hs.retain_calls == retains and s.hs.store == store_before and len(s.ledger.incidents) == 1
    assert all(st.claim == ClaimLevel.HYPOTHESIS for st in r.recommendation.steps)


# 7. memory service unavailable (error) and slow (timeout)
def test_hindsight_down_degrades_but_ledger_evidence_remains():
    s = make_service()
    run(s.svc.analyze(inp(at=T0)))
    s.hs.fail = "unavailable"
    r = run(s.svc.analyze(inp(at=T0 + 2 * DAY)))
    assert r.status == AnalysisStatus.ANALYZED and r.memory.hindsight == ComponentStatus.DEGRADED
    assert "INC-0001" in grades(r) and not any(e.id.startswith("MEM:") for e in r.evidence)
    assert any(w.startswith("hindsight_recall_failed") for w in r.warnings)
    assert any(w.startswith("hindsight_retain_failed") for w in r.warnings)
    assert s.ledger.incidents[2].hindsight_synced is False and s.ledger.incidents[1].hindsight_synced is True


def test_hindsight_timeout_is_enforced():
    s = make_service(hindsight=FakeHindsight(delay=0.3), hs_timeout=0.05)
    r = run(s.svc.analyze(inp()))
    assert r.memory.hindsight == ComponentStatus.DEGRADED
    assert any("timed out" in w for w in r.warnings)


def test_synthesis_failure_still_records_the_incident():
    s = make_service(gemini=FakeGemini(fail="synthesize"))
    r = run(s.svc.analyze(inp()))
    assert r.recommendation is None and r.persisted and any(w.startswith("synthesis_unavailable") for w in r.warnings)


def test_triage_failure_raises():
    s = make_service(gemini=FakeGemini(fail="triage"))
    with pytest.raises(AnalysisUnavailable):
        run(s.svc.analyze(inp()))
    assert s.ledger.incidents == {}


# evidence integrity
def test_hallucinated_evidence_ids_are_removed_and_claims_downgraded():
    s = make_service(gemini=FakeGemini(misbehave="hallucinate"))
    r = run(s.svc.analyze(inp()))
    step = r.recommendation.steps[0]
    assert step.evidence_ids == [] and step.claim == ClaimLevel.HYPOTHESIS
    assert any("unknown evidence id 'OUT-9999'" in w for w in r.warnings)
    assert "downgraded" in r.recommendation.summary


def test_proven_claim_needs_proven_ledger_evidence_not_context_or_unverified():
    s = make_service(gemini=FakeGemini(misbehave="overclaim"))
    run(s.svc.analyze(inp(at=T0)))
    r = run(s.svc.analyze(inp(at=T0 + 2 * DAY)))  # evidence exists, but nothing is proven
    assert all(st.claim != ClaimLevel.PROVEN for st in r.recommendation.steps)
    assert any("no human-verified proven evidence" in w for w in r.warnings)


def test_separate_session_persistence_with_shared_stores():
    store = {}
    s1 = make_service(hindsight=FakeHindsight(store=store))
    run(s1.svc.analyze(inp(at=T0)))
    s2 = make_service(ledger=s1.ledger, hindsight=FakeHindsight(store=store))  # "new process", same stores
    r = run(s2.svc.analyze(inp(at=T0 + DAY)))
    assert "INC-0001" in grades(r) and any(e.id.startswith("MEM:INC-0001") for e in r.evidence)
