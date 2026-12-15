"""Database concurrency, rollback atomicity, constraint, index, and pooling tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager, create_db_engine
from backend.app.models.organization import Organization
from backend.app.models.patient import Patient


def test_postgresql_engine_pooling_and_schema_indexes() -> None:
    # Verify PostgreSQL engine pooling configuration without opening a live socket
    pg_engine = create_db_engine("postgresql+psycopg://careconnect:careconnect@localhost:5432/careconnect")
    assert pg_engine.pool.size() == 10
    assert pg_engine.dialect.name == "postgresql"
    pg_engine.dispose()

    manager = DatabaseManager(Settings(app_env="test", test_database_url="sqlite:///:memory:"))
    manager.create_all()
    insp = inspect(manager.engine)

    pat_indexes = {idx["name"] for idx in insp.get_indexes("patients")}
    assert any("mrn" in name for name in pat_indexes)
    assert any("organization_id" in name for name in pat_indexes)

    pat_uniques = {uc["name"] for uc in insp.get_unique_constraints("patients")}
    assert "uq_patients_org_mrn" in pat_uniques


def test_transaction_rollback_and_foreign_key_enforcement(tmp_path: Path) -> None:
    db_file = tmp_path / "tx_test.db"
    manager = DatabaseManager(Settings(app_env="test", test_database_url=f"sqlite:///{db_file.as_posix()}"))
    manager.create_all()

    # Rollback atomicity when exception occurs mid-transaction
    with pytest.raises(RuntimeError):
        with manager.session_scope() as session:
            org = Organization(code="TX-ORG", name="Transaction Hospital")
            session.add(org)
            session.flush()
            raise RuntimeError("Simulated mid-transaction failure")

    with manager.session_scope() as session:
        assert session.query(Organization).count() == 0

    # Foreign key constraint enforcement on child table
    with pytest.raises(IntegrityError):
        with manager.session_scope() as session:
            from backend.app.models.organization import Hospital

            session.add(
                Hospital(
                    organization_id="non-existent",
                    organization_ref_id="non-existent",
                    code="H-BAD",
                    name="Orphan Hospital",
                )
            )
            session.flush()


def test_concurrent_database_writes_across_threads(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent.db"
    manager = DatabaseManager(Settings(app_env="test", test_database_url=f"sqlite:///{db_file.as_posix()}"))
    manager.create_all()

    with manager.session_scope() as session:
        org = Organization(code="CONC-ORG", name="Concurrent Medical")
        session.add(org)
        session.flush()
        org_id = org.id

    def insert_patient(idx: int) -> str:
        with manager.session_scope() as session:
            pat = Patient(
                organization_id=org_id,
                mrn=f"MRN-CONC-{idx:04d}",
                first_name=f"Patient{idx}",
                last_name="Concurrent",
                date_of_birth=date(1990, 1, 1),
                gender="other",
                phone=f"+91980000{idx:04d}",
            )
            session.add(pat)
            session.flush()
            return pat.id

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(insert_patient, range(12)))

    assert len(set(ids)) == 12
    with manager.session_scope() as session:
        assert session.query(Patient).count() == 12
