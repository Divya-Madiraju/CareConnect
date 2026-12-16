"""Integration tests for record archiving retention/legal hold, workforce compliance, and accreditation."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_archiving_workforce_and_accreditation_readiness() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "GOV-ORG", "name": "CareConnect Gov"}).json()
    u = client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "admin@gov.org", "full_name": "Admin", "password": "Password123!", "role": "hospital_admin"},
    ).json()
    doc_u = client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "doc@gov.org", "full_name": "Doctor", "password": "Password123!", "role": "doctor"},
    ).json()
    admin_tok = client.post("/api/v1/auth/login", json={"organization_id": org["id"], "email": "admin@gov.org", "password": "Password123!"}).json()
    doc_tok = client.post("/api/v1/auth/login", json={"organization_id": org["id"], "email": "doc@gov.org", "password": "Password123!"}).json()

    admin_h = {"Authorization": f"Bearer {admin_tok['access_token']}"}
    doc_h = {"Authorization": f"Bearer {doc_tok['access_token']}"}

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "H1"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "B1"}, headers=admin_h).json()
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Kiran", "last_name": "Desai", "date_of_birth": "1977-03-15", "gender": "male", "phone": "+919822001122"},
        headers=doc_h,
    ).json()

    # Archive record with 7-year retention -> purge must be blocked (409)
    arc = client.post(
        "/api/v1/governance/archive",
        json={"patient_id": patient["id"], "record_category": "inpatient_chart", "retention_years": 7, "legal_hold": True, "payload_summary": "Complete 2026 inpatient chart"},
        headers=admin_h,
    ).json()
    assert client.delete(f"/api/v1/governance/archive/{arc['id']}", headers=admin_h).status_code == 409

    # Workforce credential expiry & shift fatigue alert
    assert client.post(
        "/api/v1/governance/workforce/credentials",
        json={"user_id": doc_u["id"], "credential_type": "medical_license", "license_number": "MCI-EXP-1", "issuing_authority": "NMC", "expires_on": str(date.today() + timedelta(days=20))},
        headers=admin_h,
    ).status_code == 201
    assert len(client.get("/api/v1/governance/workforce/credentials/expiring?within_days=30", headers=admin_h).json()) == 1

    shift = client.post(
        "/api/v1/governance/workforce/shifts",
        json={"user_id": u["id"], "branch_id": br["id"], "week_start_date": str(date.today()), "scheduled_hours": 54.0},
        headers=admin_h,
    ).json()
    assert shift["overtime_hours"] == 14.0
    assert shift["fatigue_alert"] is True

    # Quality accreditation readiness score
    client.post("/api/v1/governance/quality/accreditation", json={"framework": "NABH", "standard_code": "AAC.1", "chapter_title": "Access & Continuity", "compliance_status": "compliant"}, headers=admin_h)
    client.post("/api/v1/governance/quality/accreditation", json={"framework": "NABH", "standard_code": "MOM.2", "chapter_title": "Medication Safety", "compliance_status": "partial"}, headers=admin_h)
    readiness = client.get("/api/v1/governance/quality/accreditation/readiness", headers=admin_h).json()
    assert readiness["readiness_percent"] == 75.0
    assert len(readiness["non_compliant_or_partial_gaps"]) == 1

    fatigue = client.get("/api/v1/governance/workforce/shifts/fatigue-summary", headers=admin_h)
    assert fatigue.status_code == 200
    assert fatigue.json()["fatigue_alert_count"] == 1
    assert fatigue.json()["total_overtime_hours"] == 14.0
