"""Unit tests for the idempotent synthetic demo data seeder."""

from __future__ import annotations

from sqlalchemy import func, select

from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.models.enterprise import BloodUnit
from backend.app.models.lab_pharmacy import MedicineBatch, MedicineInventoryItem
from backend.app.models.organization import Organization
from backend.app.models.patient import Patient
from backend.app.models.radiology_ris import RadiologyModality
from scripts.seed_demo_data import seed_demo_environment


def test_seed_demo_environment_is_idempotent(tmp_path) -> None:
    db_file = tmp_path / "seed_test.db"
    cfg = Settings(app_env="test", test_database_url=f"sqlite:///{db_file.as_posix()}")

    first = seed_demo_environment(cfg)
    second = seed_demo_environment(cfg)
    assert first["organization_id"] == second["organization_id"]
    assert "blood_bank" in second["demo_modules"]

    manager = DatabaseManager(cfg)
    with manager.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Organization)) == 1
        assert session.scalar(select(func.count()).select_from(Patient)) == 1
        assert session.scalar(select(func.count()).select_from(MedicineInventoryItem)) == 1
        assert session.scalar(select(func.count()).select_from(MedicineBatch)) == 1
        assert session.scalar(select(func.count()).select_from(RadiologyModality)) == 1
        assert session.scalar(select(func.count()).select_from(BloodUnit)) == 2
