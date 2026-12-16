"""Unit tests for CareConnect core configuration, logging, exceptions, pagination, and middleware."""

from __future__ import annotations

import json
import logging

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ClinicalSafetyError,
    ResourceNotFoundError,
    TenantIsolationError,
    ValidationConflictError,
    register_exception_handlers,
)
from backend.app.core.logging import StructuredJsonFormatter, request_id_ctx, tenant_id_ctx
from backend.app.core.pagination import PageParams, build_page_meta, paginate_sequence
from backend.app.core.security import (
    AuthenticatedPrincipal,
    assert_same_tenant,
    create_jwt_token,
    inspect_token_metadata,
    validate_password_policy,
)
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


def test_password_policy_and_token_diagnostics() -> None:
    ok_weak, violations = validate_password_policy("weak pass")
    assert ok_weak is False
    assert len(violations) >= 4

    ok_strong, violations_strong = validate_password_policy("Clinician#2026Strong!")
    assert ok_strong is True
    assert violations_strong == []

    settings = Settings(app_env="test", secret_key="unit-test-secret-key-for-token-diagnostics")
    token, jti, _ = create_jwt_token(
        subject="user-1",
        organization_id="org-1",
        role="doctor",
        token_type="access",
        expires_delta=timedelta(minutes=15),
        settings=settings,
    )
    meta = inspect_token_metadata(token, settings)
    assert meta["subject"] == "user-1"
    assert meta["organization_id"] == "org-1"
    assert meta["jti"] == jti
    assert int(meta["remaining_seconds"]) > 0

    doctor = AuthenticatedPrincipal(
        user_id="user-1",
        organization_id="org-1",
        email="doc@cc.org",
        full_name="Dr. Unit",
        role="doctor",
        permissions=frozenset({"patient:read"}),
    )
    assert_same_tenant(doctor, "org-1")
    with pytest.raises(TenantIsolationError):
        assert_same_tenant(doctor, "org-2")


def test_middleware_security_headers_and_slow_request_threshold(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    middleware = RequestContextMiddleware(
        app, rate_limiter=InMemoryRateLimiter(max_requests=10, window_seconds=60), slow_request_ms=0.0
    )

    @app.get("/api/v1/ping")
    def ping_route() -> dict[str, bool]:
        return {"pong": True}

    client = TestClient(middleware)
    mw_logger = logging.getLogger("careconnect.middleware")
    mw_logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger="careconnect.middleware"):
            res = client.get("/api/v1/ping", headers={"X-Request-ID": "req-slow-check"})
    finally:
        mw_logger.removeHandler(caplog.handler)

    assert res.status_code == 200
    assert res.headers["Permissions-Policy"] == "geolocation=(), payment=(), usb=()"
    assert res.headers["X-Permitted-Cross-Domain-Policies"] == "none"
    assert res.headers["X-Request-ID"] == "req-slow-check"
    assert middleware.slow_requests_logged == 1
    assert any("Slow HTTP request detected" in rec.message for rec in caplog.records)


def test_pagination_boundaries_and_domain_exception_handlers() -> None:
    empty_page = paginate_sequence([], PageParams(page=1, page_size=10))
    assert empty_page.items == []
    assert empty_page.meta.total_items == 0
    assert empty_page.meta.total_pages == 1
    assert empty_page.meta.has_next is False
    assert empty_page.meta.has_previous is False

    params = PageParams(page=3, page_size=25)
    assert params.offset == 50
    meta = build_page_meta(page=3, page_size=25, total_items=60)
    assert meta.total_pages == 3
    assert meta.has_next is False
    assert meta.has_previous is True

    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/auth-fail")
    def auth_fail() -> None:
        raise AuthenticationError("Token expired")

    @app.get("/rbac-fail")
    def rbac_fail() -> None:
        raise AuthorizationError("Insufficient privileges")

    @app.get("/conflict-fail")
    def conflict_fail() -> None:
        raise ValidationConflictError("Duplicate MRN")

    client = TestClient(app)
    assert client.get("/auth-fail").status_code == 401
    assert client.get("/rbac-fail").status_code == 403
    conflict_res = client.get("/conflict-fail")
    assert conflict_res.status_code == 409
    assert conflict_res.json()["error"]["message"] == "Duplicate MRN"
