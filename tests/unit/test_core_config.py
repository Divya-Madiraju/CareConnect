"""Unit tests for CareConnect core configuration, logging, exceptions, pagination, and middleware."""

from __future__ import annotations

import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.exceptions import (
    ClinicalSafetyError,
    ResourceNotFoundError,
    register_exception_handlers,
)
from backend.app.core.logging import StructuredJsonFormatter, request_id_ctx, tenant_id_ctx
from backend.app.core.pagination import PageParams, paginate_sequence
from backend.app.middleware.request_context import InMemoryRateLimiter, RequestContextMiddleware


def test_settings_test_env_selects_test_database() -> None:
    settings = Settings(app_env="test", test_database_url="sqlite:///./unit_test.db")
    assert settings.effective_database_url == "sqlite:///./unit_test.db"
    assert settings.is_sqlite is True
    assert settings.cors_origin_list == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_structured_json_formatter_includes_correlation_fields() -> None:
    formatter = StructuredJsonFormatter()
    tok_req = request_id_ctx.set("req-123")
    tok_ten = tenant_id_ctx.set("org-abc")
    try:
        record = logging.LogRecord(
            name="careconnect.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="Patient lookup completed",
            args=(),
            exc_info=None,
        )
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-123"
        assert parsed["tenant_id"] == "org-abc"
        assert parsed["message"] == "Patient lookup completed"
    finally:
        request_id_ctx.reset(tok_req)
        tenant_id_ctx.reset(tok_ten)


def test_pagination_helper_computes_metadata() -> None:
    items = list(range(1, 56))
    result = paginate_sequence(items, PageParams(page=2, page_size=20))
    assert result.items == list(range(21, 41))
    assert result.meta.total_items == 55
    assert result.meta.total_pages == 3
    assert result.meta.has_next is True
    assert result.meta.has_previous is True


def test_exception_handlers_and_request_middleware() -> None:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware, rate_limiter=InMemoryRateLimiter(max_requests=3, window_seconds=60))

    @app.get("/api/v1/ok")
    def ok_route() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/missing")
    def missing_route() -> None:
        raise ResourceNotFoundError("Patient not found", details={"patient_id": "p-1"})

    @app.get("/api/v1/safety")
    def safety_route() -> None:
        raise ClinicalSafetyError("Allergy conflict detected")

    client = TestClient(app)
    r1 = client.get("/api/v1/ok")
    assert r1.status_code == 200
    assert r1.headers["X-Content-Type-Options"] == "nosniff"
    assert r1.headers["Cache-Control"] == "no-store"

    r2 = client.get("/api/v1/missing")
    assert r2.status_code == 404
    assert r2.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    r3 = client.get("/api/v1/safety")
    assert r3.status_code == 422
    assert r3.json()["error"]["code"] == "CLINICAL_SAFETY_CHECK_FAILED"

    r4 = client.get("/api/v1/ok")
    assert r4.status_code == 429
    assert r4.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
