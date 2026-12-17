from __future__ import annotations

import secrets
from typing import Optional

from fastapi import Header, HTTPException, Request

from .services.pipeline import IncidentService


def get_service(request: Request) -> IncidentService:
    return request.app.state.service


def require_api_key(request: Request, x_api_key: Optional[str] = Header(default=None)) -> None:
    """The browser never sees this key: the AI Studio server-side proxy adds it. With no key configured
    (APP_ENV=dev only; prod refuses to start without one) requests are allowed."""
    expected = request.app.state.settings.api_key
    if not expected:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid or missing API key")
