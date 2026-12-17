"""Independent Hindsight verification spike. Imports NOTHING from app/.

  pip install hindsight-client
  export HINDSIGHT_BASE_URL=...   HINDSIGHT_API_KEY=...   (key optional for a local server)
  python scripts/hindsight_spike.py write     # bank, retain, recall, tags/metadata probes, outcome retention, errors
  python scripts/hindsight_spike.py read      # run in a NEW process: proves separate-session persistence

It records the REAL method signatures via introspection, so the Phase 2 adapter uses only what exists.
Output: data/spike_report.json. Exit code 1 if a required check fails.
"""
from __future__ import annotations

import inspect
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
STATE, REPORT = DATA / "spike_state.json", DATA / "spike_report.json"
QUERY = "payments-api database connection pool exhausted checkout failing"
OPTIONAL_RETAIN = {"tags": ["service:payments-api", "sig:payments-api:db_connection_pool_exhausted"],
                   "metadata": {"incident": "INC-0001"}, "document_id": "INC-0001:opened",
                   "context": "incident-ledger", "timestamp": datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)}
report: dict = {"checks": {}, "signatures": {}}


def check(name: str, fn, required: bool = False):
    t0 = time.time()
    try:
        detail = fn()
        report["checks"][name] = {"ok": True, "seconds": round(time.time() - t0, 2), "detail": detail, "required": required}
    except Exception as exc:
        report["checks"][name] = {"ok": False, "seconds": round(time.time() - t0, 2),
                                  "error": f"{type(exc).__name__}: {exc}", "required": required}
    print(f"[{'OK' if report['checks'][name]['ok'] else 'FAIL'}] {name}")


def new_client(base_url: str | None = None, **extra):
    from hindsight_client import Hindsight
    kw = {"base_url": base_url or os.environ["HINDSIGHT_BASE_URL"], **extra}
    key = os.environ.get("HINDSIGHT_API_KEY")
    if key and "api_key" in inspect.signature(Hindsight.__init__).parameters:
        kw["api_key"] = key
    return Hindsight(**kw)


def texts(res) -> list:
    return [getattr(r, "text", str(r)) for r in getattr(res, "results", res)]


def finish() -> None:
    DATA.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    failed = [n for n, c in report["checks"].items() if c["required"] and not c["ok"]]
    print(f"\nreport -> {REPORT}\nrequired failures: {failed or 'none'}")
    sys.exit(1 if failed else 0)


def write_phase() -> None:
    from hindsight_client import Hindsight
    for m in ("__init__", "create_bank", "retain", "retain_batch", "recall", "reflect"):
        fn = getattr(Hindsight, m, None)
        report["signatures"][m] = str(inspect.signature(fn)) if fn else "MISSING"
    params = {m: set(inspect.signature(getattr(Hindsight, m)).parameters) for m in ("retain", "recall") if hasattr(Hindsight, m)}
    bank = f"relapse-spike-{uuid.uuid4().hex[:8]}"
    client = new_client()
    check("create_bank", lambda: client.create_bank(bank_id=bank, name="Relapse spike") and "created", required=True)
    check("retain_minimal", lambda: client.retain(bank_id=bank, content="INC-0001 on payments-api: database connection pool exhausted, checkout failing.") and "ok" or "ok", required=True)
    for opt, val in OPTIONAL_RETAIN.items():
        if opt in params.get("retain", ()):
            check(f"retain_with_{opt}", lambda opt=opt, val=val: client.retain(
                bank_id=bank, content=f"INC-0001 retained with {opt} support probe.", **{opt: val}) and "ok" or "ok")
        else:
            report["checks"][f"retain_with_{opt}"] = {"ok": False, "error": "parameter not in retain() signature", "required": False}
    kw = {k: v for k, v in OPTIONAL_RETAIN.items() if k in params.get("retain", ())}
    check("retain_outcome", lambda: client.retain(
        bank_id=bank, content="Outcome: fix FIX-0001 'raise the pool limit' for INC-0001 FAILED; the incident recurred after 2 days.",
        **{k: v for k, v in kw.items() if k in ("tags", "context")}) and "ok" or "ok", required=True)

    def poll():
        t0 = time.time()
        while time.time() - t0 < 90:
            res = client.recall(bank_id=bank, query=QUERY)
            ts = texts(res)
            if any("INC-0001" in t for t in ts):
                first = res.results[0]
                return {"visible_after_s": round(time.time() - t0, 1), "hits": len(ts),
                        "result_attrs": sorted(a for a in dir(first) if not a.startswith("_"))}
            time.sleep(2)
        raise TimeoutError("retained memory not recalled within 90s")
    check("recall_after_retain", poll, required=True)
    if "tags" in params.get("recall", ()):
        check("recall_tag_filter", lambda: len(texts(client.recall(bank_id=bank, query=QUERY, tags=["service:orders-api"]))))
    else:
        report["checks"]["recall_tag_filter"] = {"ok": False, "error": "no tags parameter on recall()", "required": False}

    def timeout_behaviour():
        t0 = time.time()
        dead = new_client("http://127.0.0.1:9")
        try:
            dead.recall(bank_id=bank, query=QUERY)
        except Exception as exc:
            return {"raised": type(exc).__name__, "after_s": round(time.time() - t0, 2),
                    "client_timeout_kwarg": "timeout" in inspect.signature(__import__("hindsight_client").Hindsight.__init__).parameters}
        raise AssertionError("recall against a dead server did not raise")
    check("error_handling_unreachable_server", timeout_behaviour)
    DATA.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({"bank": bank}), encoding="utf-8")
    print(f"bank {bank} saved. Now run:  python scripts/hindsight_spike.py read   (new process)")
    finish()


def read_phase() -> None:
    bank = json.loads(STATE.read_text(encoding="utf-8"))["bank"]
    client = new_client()  # fresh client in a fresh process

    def persisted():
        ts = texts(client.recall(bank_id=bank, query=QUERY))
        assert any("INC-0001" in t for t in ts), "memories from the earlier process were not found"
        return {"hits": len(ts), "outcome_recalled": any("FAILED" in t for t in ts)}
    check("separate_session_persistence", persisted, required=True)
    finish()


if __name__ == "__main__":
    (read_phase if (sys.argv[1:] or ["write"])[0] == "read" else write_phase)()
