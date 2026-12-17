from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from ..schemas import HealthOut

router = APIRouter()
VERSION = "0.1.0"


async def _probe(fn) -> str:
    try:
        return "ok" if await asyncio.wait_for(fn(), 2.0) else "unavailable"
    except Exception:
        return "unavailable"


@router.get("/health", response_model=HealthOut)
async def health(request: Request) -> HealthOut:
    st = request.app.state
    components = {
        "ledger": "ok" if st.ledger.ping() else "unavailable",
        "hindsight": await _probe(st.hindsight.ping),
        "gemini": await _probe(st.gemini.ping),
    }
    adapters = {"hindsight": st.hindsight.name, "gemini": st.gemini.name}
    return HealthOut(
        status="ok" if all(v == "ok" for v in components.values()) else "degraded",
        version=VERSION, app_env=st.settings.app_env, verification_days=st.settings.verification_days,
        components=components, adapters=adapters, using_fake_adapters="fake" in adapters.values())
