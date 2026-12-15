"""Unit tests for the idempotent synthetic demo data seeder."""

from __future__ import annotations

from sqlalchemy import func, select

from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.models.organization import Organization
from backend.app.models.patient import Patient
from scripts.seed_demo_data import seed_demo_environment


def test_seed_demo_environment_is_idempotent(tmp_path) -> None:
    db_file = tmp_path / "seed_test.db"
    cfg = Settings(app_env="test", test_database_url=f"sqlite:///{db_file.as_posix()}")

    first = seed_demo_environment(cfg)
    second = seed_demo_environment(cfg)
    assert first["organization_id"] == second["organization_id"]

    manager = DatabaseManager(cfg)
    with manager.session_scope() as session:
        org_count = session.scalar(select(func.count()).select_from(Organization))
        pat_count = session.scalar(select(func.count()).select_from(Patient))
        assert org_count == 1
        assert pat_count == 1
