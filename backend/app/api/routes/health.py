from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


class IntegrationReadiness(BaseModel):
    gemini_configured: bool
    supabase_configured: bool
    langsmith_enabled: bool


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    integrations: IntegrationReadiness


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness and non-sensitive integration readiness flags."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        integrations=IntegrationReadiness(
            gemini_configured=settings.gemini_configured,
            supabase_configured=settings.supabase_configured,
            langsmith_enabled=settings.langsmith_enabled,
        ),
    )
