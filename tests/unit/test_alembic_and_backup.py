"""Tests for Alembic schema migration upgrade/downgrade and backup/restore integrity."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings, get_settings
from backend.app.db.session import DatabaseManager
from scripts.backup_restore_verify import backup_sqlite_database, restore_and_verify_sqlite


def test_alembic_upgrade_head_creates_full_schema(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "alembic_upgrade_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("TEST_DATABASE_URL", db_url)

    get_settings.cache_clear()
    try:
        alembic_cfg = Config("database/alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        command.upgrade(alembic_cfg, "head")

        manager = DatabaseManager(Settings(app_env="test", test_database_url=db_url))
        inspector = inspect(manager.engine)
        tables = set(inspector.get_table_names())
        for expected in (
            "organizations",
            "hospitals",
            "branches",
            "departments",
            "users",
            "patients",
            "appointments",
            "ehr_encounters",
            "prescriptions",
            "admissions",
            "lab_orders",
            "billing_invoices",
            "audit_events",
            "clinical_trial_studies",
            "clinical_workflow_tasks",
            "hospital_command_alerts",
            "hospital_assets",
            "department_budgets",
            "disaster_recovery_drills",
            "lab_qc_runs",
            "radiology_modalities",
            "radiology_schedules",
            "radiology_report_versions",
            "pacs_studies",
            "radiology_critical_findings",
            "alembic_version",
        ):
            assert expected in tables
    finally:
        get_settings.cache_clear()


def test_sqlite_backup_and_restore_integrity(tmp_path: Path) -> None:
    src_db = tmp_path / "careconnect_src.db"
    cfg = Settings(app_env="test", test_database_url=f"sqlite:///{src_db.as_posix()}")
    manager = DatabaseManager(cfg)
    manager.create_all()

    manifest = backup_sqlite_database(src_db, tmp_path / "backups")
    manifest_path = Path(manifest["backup_file"]).with_suffix(".manifest.json")
    restored = restore_and_verify_sqlite(manifest_path, tmp_path / "restored.db")
    assert restored["checksum_verified"] is True
    assert restored["sqlite_integrity"] == "ok"
