"""Liveness and readiness health check endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from backend.app.core.config import Settings, get_settings
from backend.app.db.session import DatabaseManager, get_db_manager

router = APIRouter(prefix="/health", tags=["health"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def _get_db_manager(request: Request) -> DatabaseManager:
    return getattr(request.app.state, "db_manager", None) or get_db_manager()


@router.get("", summary="Service liveness probe")
def liveness(request: Request) -> dict[str, str]:
    settings = _get_settings(request)
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }


@router.get("/ready", summary="Database and dependency readiness probe")
def readiness(request: Request):
    settings = _get_settings(request)
    db_manager = _get_db_manager(request)
    db_ok = db_manager.check_health()
    payload = {
        "status": "ready" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
        "environment": settings.app_env,
    }
    code = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=code, content=payload)
