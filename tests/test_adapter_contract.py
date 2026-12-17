"""Contract tests run against EVERY adapter factory. Phase 2 adds the real adapters to these lists
(set RELAPSE_CONTRACT_REAL=1) so the same assertions cover fake and real implementations."""
from app.adapters.base import MemoryEvent, SynthesisInput, TriageInput, TriageResult
from app.adapters.fakes import FakeGemini, FakeHindsight
from app.domain.enums import ClaimLevel, Severity
from app.domain.validation import Recommendation
from tests.helpers import POOL_LOGS, T0, run

HINDSIGHT_FACTORIES = [FakeHindsight]
GEMINI_FACTORIES = [FakeGemini]


def test_hindsight_retain_recall_roundtrip_filters_and_idempotency():
    for make in HINDSIGHT_FACTORIES:
        hs = make()
        run(hs.ensure_bank())
        run(hs.retain(MemoryEvent("E1", "payments-api connection pool exhausted checkout failing", ["service:payments-api"], T0)))
        run(hs.retain(MemoryEvent("E2", "orders-api disk full no space left", ["service:orders-api"], T0)))
        run(hs.retain(MemoryEvent("E1", "payments-api connection pool exhausted checkout failing", ["service:payments-api"], T0)))
        hits = run(hs.recall("payments connection pool", limit=5))
        assert [h.id for h in hits].count("E1") == 1 and hits[0].id == "E1"
        assert all(h.id != "E2" for h in run(hs.recall("connection pool", tags=["service:payments-api"])))
        assert run(hs.ping()) is True


def test_gemini_triage_and_synthesis_contract():
    for make in GEMINI_FACTORIES:
        g = make()
        t = run(g.triage(TriageInput("Checkout failing", "payments-api", POOL_LOGS)))
        assert isinstance(t, TriageResult) and 0.0 <= t.confidence <= 1.0 and isinstance(t.severity, Severity)
        assert t.failure_mode == t.failure_mode.lower() and " " not in t.failure_mode
        rec = run(g.synthesize(SynthesisInput("Checkout failing", "payments-api", "payments-api:x", t, [])))
        assert isinstance(rec, Recommendation) and rec.steps
        assert all(isinstance(s.claim, ClaimLevel) and isinstance(s.evidence_ids, list) for s in rec.steps)
