"""Unit tests for organization hierarchy models and immutable audit logging."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.models.organization import Branch, Department, Hospital, Organization
from backend.app.services.audit_service import AuditService


def _setup_manager() -> DatabaseManager:
    manager = DatabaseManager(Settings(app_env="test", test_database_url="sqlite:///:memory:"))
    manager.create_all()
    return manager


def test_organization_hospital_branch_department_hierarchy() -> None:
    manager = _setup_manager()
    with manager.session_scope() as session:
        org = Organization(code="APOLLO-NET", name="Apollo Care Network")
        session.add(org)
        session.flush()

        hospital = Hospital(
            organization_id=org.id,
            organization_ref_id=org.id,
            code="HOSP-HYD",
            name="Apollo Jubilee Hills",
            bed_capacity=450,
        )
        session.add(hospital)
        session.flush()

        branch = Branch(
            organization_id=org.id,
            hospital_id=hospital.id,
            code="MAIN-CAMPUS",
            name="Main Medical Campus",
            is_emergency_enabled=True,
        )
        session.add(branch)
        session.flush()

        dept = Department(
            organization_id=org.id,
            branch_id=branch.id,
            code="CARDIO",
            name="Cardiology",
            department_type="clinical",
        )
        session.add(dept)
        session.flush()

        assert len(org.hospitals) == 1
        assert len(hospital.branches) == 1
        assert len(branch.departments) == 1
        assert dept.organization_id == org.id


def test_duplicate_department_code_within_branch_fails() -> None:
    manager = _setup_manager()
    with manager.session_scope() as session:
        org = Organization(code="ORG-1", name="Metro Health")
        session.add(org)
        session.flush()
        hosp = Hospital(organization_id=org.id, organization_ref_id=org.id, code="H1", name="H1")
        session.add(hosp)
        session.flush()
        br = Branch(organization_id=org.id, hospital_id=hosp.id, code="B1", name="B1")
        session.add(br)
        session.flush()
        session.add(Department(organization_id=org.id, branch_id=br.id, code="ER", name="Emergency"))
        session.flush()
        session.add(Department(organization_id=org.id, branch_id=br.id, code="ER", name="Duplicate ER"))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_audit_service_records_and_filters_break_glass_events() -> None:
    manager = _setup_manager()
    with manager.session_scope() as session:
        audit = AuditService(session)
        audit.record(
            organization_id="org-1",
            actor_id="doc-1",
            actor_role="doctor",
            action="PATIENT_RECORD_VIEW",
            resource_type="Patient",
            resource_id="pat-10",
        )
        audit.record(
            organization_id="org-1",
            actor_id="er-doc-2",
            actor_role="emergency_clinician",
            action="BREAK_GLASS_ACCESS",
            resource_type="Patient",
            resource_id="pat-99",
            is_break_glass=True,
            justification="Unconscious trauma patient in ED Bay 1",
            details={"bay": "ED-1"},
        )
        audit.record(
            organization_id="org-2",
            actor_id="admin-9",
            actor_role="admin",
            action="BREAK_GLASS_ACCESS",
            resource_type="Patient",
            resource_id="pat-55",
            is_break_glass=True,
        )

        org1_all = audit.list_for_organization("org-1")
        assert len(org1_all) == 2

        org1_bg = audit.list_for_organization("org-1", break_glass_only=True)
        assert len(org1_bg) == 1
        assert org1_bg[0].resource_id == "pat-99"
        assert "trauma" in (org1_bg[0].justification or "")

        summary = audit.summarize_for_organization("org-1")
        assert summary["total_events"] == 2
        assert summary["break_glass_count"] == 1
        assert summary["action_counts"]["PATIENT_RECORD_VIEW"] == 1
        assert summary["action_counts"]["BREAK_GLASS_ACCESS"] == 1

        chain_before = audit.compute_integrity_chain_digest("org-1")
        assert chain_before["event_count"] == 2
        audit.record(
            organization_id="org-1",
            actor_id="doc-1",
            actor_role="doctor",
            action="DISCHARGE_SIGNED",
            resource_type="Encounter",
            resource_id="enc-1",
            outcome="denied",
        )
        chain_after = audit.compute_integrity_chain_digest("org-1")
        assert chain_after["event_count"] == 3
        assert chain_after["chain_digest"] != chain_before["chain_digest"]
        assert audit.summarize_for_organization("org-1")["failure_count"] == 1
