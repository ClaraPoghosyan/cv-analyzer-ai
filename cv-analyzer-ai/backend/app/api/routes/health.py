from fastapi import APIRouter

from app.dependencies import SettingsDep
from app.models.analysis import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health(settings: SettingsDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        ai_configured=settings.ai_configured,
        model=settings.anthropic_model,
    )
