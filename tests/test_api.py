"""API tests (need fastapi + httpx; skipped otherwise). Written but NOT yet executed in the authoring sandbox."""
import pytest

from app.adapters.fakes import FakeGemini, FakeHindsight
from app.config import Settings
from app.ledger.memory import InMemoryLedger
from tests.helpers import POOL_LOGS

PAYLOAD = {"title": "Checkout failing: DB pool exhausted", "service": "payments-api", "logs": POOL_LOGS}


def make_client(api_key=None, gemini=None, hindsight=None, ledger=None, **settings):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from app.main import create_app
    app = create_app(Settings(api_key=api_key, **settings), ledger=ledger or InMemoryLedger(),
                     gemini=gemini or FakeGemini(), hindsight=hindsight or FakeHindsight())
    return TestClient(app)


def test_health_reports_fake_adapters_honestly():
    body = make_client().get("/health").json()
    assert body["status"] == "ok" and body["using_fake_adapters"] is True and body["components"]["ledger"] == "ok"


def test_health_degraded_when_hindsight_down():
    body = make_client(hindsight=FakeHindsight(fail="unavailable")).get("/health").json()
    assert body["status"] == "degraded" and body["components"]["hindsight"] == "unavailable"


def test_api_key_enforced_but_health_is_open():
    c = make_client(api_key="s3cret")
    assert c.get("/health").status_code == 200
    assert c.post("/incidents", json=PAYLOAD).status_code == 401
    assert c.post("/incidents", json=PAYLOAD, headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.post("/incidents", json=PAYLOAD, headers={"X-API-Key": "s3cret"}).status_code == 200


def test_prod_refuses_to_start_without_api_key():
    with pytest.raises(ValueError):
        Settings(app_env="prod").validate()


def test_post_incident_happy_path():
    r = make_client().post("/incidents", json=PAYLOAD)
    assert r.status_code == 200
    b = r.json()
    assert b["incident_ref"] == "INC-0001" and b["status"] == "analyzed" and b["mode"] == "operational"
    assert b["memory"]["backend"] == "fake" and b["triage"]["signature"] == "payments-api:db_connection_pool_exhausted"
    assert b["recommendation"]["steps"][0]["claim"] == "hypothesis"


def test_validation_rejects_bad_input():
    c = make_client()
    assert c.post("/incidents", json={**PAYLOAD, "service": "Bad Service!"}).status_code == 422
    assert c.post("/incidents", json={**PAYLOAD, "title": "x"}).status_code == 422
    assert c.post("/incidents", json={**PAYLOAD, "logs": "a" * 20_001}).status_code == 422


def test_memory_off_is_experimental_and_not_persisted():
    c = make_client()
    b = c.post("/incidents", json={**PAYLOAD, "memory_enabled": False}).json()
    assert b["mode"] == "experimental_no_memory" and b["incident_ref"] is None and b["persisted"] is False
    assert c.get("/incidents").json() == []


def test_needs_info_and_triage_failure():
    b = make_client().post("/incidents", json={"title": "Something odd", "service": "x-api", "logs": "it broke"}).json()
    assert b["status"] == "needs_info" and b["questions"] and b["recommendation"] is None
    r = make_client(gemini=FakeGemini(fail="triage")).post("/incidents", json=PAYLOAD)
    assert r.status_code == 503 and r.json()["error"] == "analysis_unavailable"


def test_degraded_memory_is_reported_not_hidden():
    b = make_client(hindsight=FakeHindsight(fail="unavailable")).post("/incidents", json=PAYLOAD).json()
    assert b["memory"]["hindsight"] == "degraded" and any(w.startswith("hindsight_recall_failed") for w in b["warnings"])


def test_list_incidents_newest_first():
    c = make_client()
    c.post("/incidents", json=PAYLOAD)
    c.post("/incidents", json={**PAYLOAD, "title": "Second pool exhaustion"})
    assert [i["ref"] for i in c.get("/incidents").json()] == ["INC-0002", "INC-0001"]


def test_sql_backed_app_end_to_end():
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from app.main import create_app
    c = TestClient(create_app(Settings(database_url="sqlite://")))
    assert c.post("/incidents", json=PAYLOAD).json()["incident_ref"] == "INC-0001"
    assert len(c.get("/incidents").json()) == 1
