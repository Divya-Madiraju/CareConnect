"""Liveness and readiness health check endpoints including database and Redis status."""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from backend.app.core.cache import CacheService
from backend.app.core.config import Settings, get_settings
from backend.app.db.session import DatabaseManager, get_db_manager
from backend.app.workers.task_queue import TaskQueueService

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


@router.get("/ready", summary="Database and Redis readiness probe")
def readiness(request: Request):
    settings = _get_settings(request)
    db_manager = _get_db_manager(request)
    db_ok = db_manager.check_health()
    cache = getattr(request.app.state, "cache", None) or CacheService(settings.redis_url, socket_timeout=0.3)
    redis_ok = cache.ping()

    payload = {
        "status": "ready" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
        "redis": "connected" if redis_ok else "fallback_memory",
        "environment": settings.app_env,
    }
    code = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=code, content=payload)


@router.get("/telemetry", summary="Cache and runtime subsystem telemetry")
def runtime_telemetry(request: Request) -> dict[str, object]:
    settings = _get_settings(request)
    db_manager = _get_db_manager(request)
    cache = getattr(request.app.state, "cache", None) or CacheService(settings.redis_url, socket_timeout=0.3)
    task_queue = getattr(request.app.state, "task_queue", None) or TaskQueueService(
        settings.redis_url, socket_timeout=0.3
    )
    return {
        "environment": settings.app_env,
        "database": db_manager.pool_diagnostics(),
        "cache": cache.telemetry_summary(),
        "task_queue": task_queue.queue_health(),
    }


@router.get("/db", summary="Database pool and schema health diagnostics")
def database_diagnostics(request: Request) -> dict[str, object]:
    db_manager = _get_db_manager(request)
    return db_manager.pool_diagnostics()
