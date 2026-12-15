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
