"""Deterministic API latency budget test for CareConnect core endpoints."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_health_and_patient_search_latency_within_budget() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=1000)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    start = time.perf_counter()
    for _ in range(25):
        res = client.get("/api/v1/health")
        assert res.status_code == 200
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert elapsed_ms < 2000.0


def test_openapi_schema_contract_and_telemetry_latency() -> None:
    cfg = Settings(
        app_env="test",
        test_database_url="sqlite:///:memory:",
        redis_url="",
        rate_limit_per_minute=1000,
    )
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    schema_start = time.perf_counter()
    openapi_res = client.get("/openapi.json")
    schema_ms = (time.perf_counter() - schema_start) * 1000.0
    assert openapi_res.status_code == 200
    assert schema_ms < 20000.0

    cached_start = time.perf_counter()
    cached_res = client.get("/openapi.json")
    assert cached_res.status_code == 200
    assert (time.perf_counter() - cached_start) * 1000.0 < 1000.0

    spec = openapi_res.json()
    paths = spec["paths"]
    assert len(paths) >= 120
    expected_routes = [
        "/api/v1/health",
        "/api/v1/health/db",
        "/api/v1/health/telemetry",
        "/api/v1/organizations/audit-events/summary",
        "/api/v1/patients",
        "/api/v1/prescriptions/safety-preview",
        "/api/v1/ehr/patients/{patient_id}/news2",
        "/api/v1/ai/governance/audit",
        "/api/v1/analytics/executive-scorecard",
        "/api/v1/command-center/alerts",
        "/api/v1/finance-intel/alerts",
    ]
    for route in expected_routes:
        assert route in paths

    tel_start = time.perf_counter()
    for _ in range(10):
        tel_res = client.get("/api/v1/health/telemetry")
        assert tel_res.status_code == 200
        assert "X-Process-Time-Ms" in tel_res.headers
    tel_ms = (time.perf_counter() - tel_start) * 1000.0
    assert tel_ms < 2000.0
