"""Unit tests for CareConnect database engine, tenant repository, and health endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.config import Settings
from backend.app.core.exceptions import ResourceNotFoundError, TenantIsolationError
from backend.app.db.base import Base, SoftDeleteMixin, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app
from backend.app.repositories.base import TenantScopedRepository


class SampleDepartment(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "test_sample_departments"

    name: Mapped[str] = mapped_column(String(120), nullable=False)


def test_tenant_scoped_repository_enforces_isolation_and_soft_delete() -> None:
    manager = DatabaseManager(Settings(app_env="test", test_database_url="sqlite:///:memory:"))
    manager.create_all()

    with manager.session_scope() as session:
        repo = TenantScopedRepository(SampleDepartment, session)
        dept_a = repo.create(SampleDepartment(organization_id="org-1", name="Cardiology"))
        dept_b = repo.create(SampleDepartment(organization_id="org-2", name="Oncology"))

        items_org1, total_org1 = repo.list("org-1")
        assert total_org1 == 1
        assert items_org1[0].name == "Cardiology"

        with pytest.raises(TenantIsolationError):
            repo.get_by_id(dept_b.id, "org-1")

        repo.soft_delete(dept_a.id, "org-1", actor_id="admin-1")
        items_after, total_after = repo.list("org-1")
        assert total_after == 0
        assert items_after == []

        with pytest.raises(ResourceNotFoundError):
            repo.get_by_id(dept_a.id, "org-1")


def test_health_endpoints_return_liveness_and_readiness() -> None:
    app = create_app(Settings(app_env="test", test_database_url="sqlite:///:memory:"))
    client = TestClient(app)

    live = client.get("/api/v1/health")
    assert live.status_code == 200
    assert live.json()["status"] == "healthy"

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"

    app.state.db_manager.create_all()
    db_diag = client.get("/api/v1/health/db")
    assert db_diag.status_code == 200
    diag_body = db_diag.json()
    assert diag_body["connected"] is True
    assert diag_body["dialect"] == "sqlite"
    assert diag_body["live_table_count"] >= 10
    assert diag_body["registered_metadata_tables"] >= diag_body["live_table_count"]

    telemetry = client.get("/api/v1/health/telemetry")
    assert telemetry.status_code == 200
    tel_body = telemetry.json()
    assert "database" in tel_body
    assert "cache" in tel_body
    assert "task_queue" in tel_body
