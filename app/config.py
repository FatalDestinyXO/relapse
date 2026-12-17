from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class Settings:
    app_env: str = "dev"                      # dev | prod
    api_key: Optional[str] = None             # shared secret expected in X-API-Key (held by the AI Studio proxy)
    database_url: str = "sqlite:///./data/relapse.db"
    verification_days: int = 14               # fix verification window; see domain/relapse.py
    gemini_adapter: str = "fake"
    hindsight_adapter: str = "fake"
    gemini_timeout: float = 30.0
    hindsight_timeout: float = 5.0
    cors_origins: Tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "Settings":
        g = os.environ.get
        return cls(
            app_env=g("APP_ENV", "dev"),
            api_key=g("RELAPSE_API_KEY") or None,
            database_url=g("DATABASE_URL", "sqlite:///./data/relapse.db"),
            verification_days=int(g("RELAPSE_VERIFICATION_DAYS", "14")),
            gemini_adapter=g("GEMINI_ADAPTER", "fake"),
            hindsight_adapter=g("HINDSIGHT_ADAPTER", "fake"),
            gemini_timeout=float(g("GEMINI_TIMEOUT", "30")),
            hindsight_timeout=float(g("HINDSIGHT_TIMEOUT", "5")),
            cors_origins=tuple(o for o in g("CORS_ORIGINS", "").split(",") if o),
        )

    def validate(self) -> None:
        if self.app_env == "prod" and not self.api_key:
            raise ValueError("RELAPSE_API_KEY must be set when APP_ENV=prod")
        if self.verification_days < 1:
            raise ValueError("RELAPSE_VERIFICATION_DAYS must be >= 1")
