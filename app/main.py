"""Run:  uvicorn app.main:create_app --factory --reload"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .adapters.factory import build_gemini, build_hindsight
from .config import Settings
from .routes import health, incidents
from .services.pipeline import AnalysisUnavailable, IncidentService

log = logging.getLogger("relapse")


def create_app(settings: Optional[Settings] = None, *, ledger=None, gemini=None, hindsight=None) -> FastAPI:
    if settings is None:
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        settings = Settings.from_env()
    settings.validate()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    if ledger is None:
        from .db.session import init_db, make_engine
        from .db.sql_ledger import SqlLedger
        engine = make_engine(settings.database_url)
        init_db(engine)
        ledger = SqlLedger(engine)
    gemini = gemini or build_gemini(settings)
    hindsight = hindsight or build_hindsight(settings)
    service = IncidentService(ledger, gemini, hindsight, verification_days=settings.verification_days,
                              gemini_timeout=settings.gemini_timeout, hindsight_timeout=settings.hindsight_timeout)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            await hindsight.ensure_bank()
        except Exception as exc:  # the app must still start (degraded) if memory is down
            log.warning("hindsight bank check failed at startup: %s", exc)
        try:
            yield
        finally:
            for adapter in (hindsight, gemini):
                close = getattr(adapter, "aclose", None)
                if close:
                    try:
                        await close()
                    except Exception:
                        log.warning("adapter cleanup failed")

    app = FastAPI(title="Relapse", version=health.VERSION, lifespan=lifespan)
    app.state.settings, app.state.ledger, app.state.gemini = settings, ledger, gemini
    app.state.hindsight, app.state.service = hindsight, service
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                           allow_methods=["GET", "POST"], allow_headers=["X-API-Key", "Content-Type"])

    @app.exception_handler(AnalysisUnavailable)
    async def _analysis_unavailable(_request, exc: AnalysisUnavailable):
        return JSONResponse(status_code=503, content={"error": "analysis_unavailable", "detail": str(exc)})

    app.include_router(health.router)
    app.include_router(incidents.router)
    return app
