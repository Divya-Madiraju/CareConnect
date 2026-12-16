"""CareConnect FastAPI application factory and router assembly."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.v1.ai import router as ai_router
from backend.app.api.v1.analytics import router as analytics_router
from backend.app.api.v1.appointments import router as appointments_router
from backend.app.api.v1.assets_procurement import router as assets_procurement_router
from backend.app.api.v1.auth import router as auth_router
from backend.app.api.v1.billing import router as billing_router
from backend.app.api.v1.clinical_workflow import router as clinical_workflow_router
from backend.app.api.v1.command_center import router as command_center_router
from backend.app.api.v1.continuity_protocols import router as continuity_protocols_router
from backend.app.api.v1.critical_care import router as critical_care_router
from backend.app.api.v1.ehr import router as ehr_router
from backend.app.api.v1.enterprise import router as enterprise_router
from backend.app.api.v1.fhir_automation import automation_router, fhir_router
from backend.app.api.v1.financial_intelligence import router as financial_intelligence_router
from backend.app.api.v1.governance import router as governance_router
from backend.app.api.v1.health import router as health_router
from backend.app.api.v1.lab_pharmacy import lab_router, pharmacy_router
from backend.app.api.v1.operations import router as operations_router
from backend.app.api.v1.organizations import router as organizations_router
from backend.app.api.v1.patients import router as patients_router
from backend.app.api.v1.prescriptions import router as prescriptions_router
from backend.app.api.v1.radiology_ris import router as radiology_ris_router
from backend.app.api.v1.research_preventive import router as research_preventive_router
from backend.app.api.v1.specialty_care import router as specialty_care_router
from backend.app.api.v1.support_clinical import router as support_clinical_router
from backend.app.core.cache import CacheService
from backend.app.core.config import Settings, get_settings
from backend.app.core.exceptions import register_exception_handlers
from backend.app.core.logging import configure_logging
from backend.app.db.session import DatabaseManager
from backend.app.middleware.request_context import InMemoryRateLimiter, RequestContextMiddleware
from backend.app.workers.task_queue import TaskQueueService


def create_app(
    settings: Settings | None = None,
    *,
    db_manager: DatabaseManager | None = None,
) -> FastAPI:
    """Build and configure the CareConnect FastAPI application."""
    cfg = settings or get_settings()
    configure_logging()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description="Enterprise Healthcare Management, Clinical Operations, and Hospital Intelligence Platform",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.settings = cfg
    app.state.db_manager = db_manager or DatabaseManager(cfg)
    app.state.cache = CacheService(cfg.redis_url, socket_timeout=0.3)
    app.state.task_queue = TaskQueueService(cfg.redis_url, socket_timeout=0.3)

    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        RequestContextMiddleware,
        rate_limiter=InMemoryRateLimiter(max_requests=cfg.rate_limit_per_minute, window_seconds=60),
    )

    api_v1 = APIRouter(prefix=cfg.api_v1_prefix)
    api_v1.include_router(health_router)
    api_v1.include_router(auth_router)
    api_v1.include_router(organizations_router)
    api_v1.include_router(patients_router)
    api_v1.include_router(appointments_router)
    api_v1.include_router(ehr_router)
    api_v1.include_router(prescriptions_router)
    api_v1.include_router(operations_router)
    api_v1.include_router(lab_router)
    api_v1.include_router(pharmacy_router)
    api_v1.include_router(billing_router)
    api_v1.include_router(ai_router)
    api_v1.include_router(fhir_router)
    api_v1.include_router(automation_router)
    api_v1.include_router(enterprise_router)
    api_v1.include_router(radiology_ris_router)
    api_v1.include_router(critical_care_router)
    api_v1.include_router(support_clinical_router)
    api_v1.include_router(specialty_care_router)
    api_v1.include_router(governance_router)
    api_v1.include_router(research_preventive_router)
    api_v1.include_router(continuity_protocols_router)
    api_v1.include_router(clinical_workflow_router)
    api_v1.include_router(command_center_router)
    api_v1.include_router(assets_procurement_router)
    api_v1.include_router(financial_intelligence_router)
    api_v1.include_router(analytics_router)
    app.include_router(api_v1)

    return app


app = create_app()
