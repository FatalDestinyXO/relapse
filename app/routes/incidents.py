from __future__ import annotations

from dataclasses import asdict
from typing import List

from fastapi import APIRouter, Depends, Query, Request

from ..deps import get_service, require_api_key
from ..schemas import IncidentAnalysis, IncidentCreate, IncidentSummary
from ..services.pipeline import AnalyzeInput, IncidentService

router = APIRouter(dependencies=[Depends(require_api_key)])


@router.post("/incidents", response_model=IncidentAnalysis)
async def create_incident(body: IncidentCreate, service: IncidentService = Depends(get_service)) -> IncidentAnalysis:
    result = await service.analyze(AnalyzeInput(body.title, body.service, body.logs, body.severity_hint,
                                                body.memory_enabled))
    return IncidentAnalysis.model_validate(asdict(result))


@router.get("/incidents", response_model=List[IncidentSummary])
async def list_incidents(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> List[IncidentSummary]:
    return [IncidentSummary(ref=i.ref, service=i.service, title=i.title, severity=i.severity, signature=i.signature,
                            opened_at=i.opened_at, hindsight_synced=i.hindsight_synced)
            for i in request.app.state.ledger.list_incidents(limit)]
