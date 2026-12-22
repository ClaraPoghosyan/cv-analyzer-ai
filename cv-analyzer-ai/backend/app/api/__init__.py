from fastapi import APIRouter

from app.api.routes import analysis, health, ml

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(analysis.router)
api_router.include_router(ml.router)

__all__ = ["api_router"]
