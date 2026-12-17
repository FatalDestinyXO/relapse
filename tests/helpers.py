import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.adapters.fakes import FakeGemini, FakeHindsight
from app.ledger.memory import InMemoryLedger
from app.services.pipeline import AnalyzeInput, IncidentService

T0 = datetime(2026, 12, 1, 10, 0)
POOL_LOGS = "ERROR FATAL: remaining connection slots are reserved\nERROR connection pool exhausted after 30s (pool=20)"
DAY = timedelta(days=1)


def run(coro):
    return asyncio.run(coro)


def make_service(*, ledger=None, gemini=None, hindsight=None, window=14, hs_timeout=5.0):
    ledger = ledger or InMemoryLedger()
    gemini = gemini or FakeGemini()
    hindsight = hindsight or FakeHindsight()
    svc = IncidentService(ledger, gemini, hindsight, verification_days=window, hindsight_timeout=hs_timeout)
    return SimpleNamespace(svc=svc, ledger=ledger, gemini=gemini, hs=hindsight)


def inp(*, title="Checkout failing: DB pool exhausted", service="payments-api", logs=POOL_LOGS,
        memory=True, at=T0, severity=None):
    return AnalyzeInput(title, service, logs, severity, memory, at)


def first_fix_ref(result):
    return next(s.fix_ref for s in result.recommendation.steps if s.fix_ref)
