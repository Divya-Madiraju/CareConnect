"""Integration tests for Clinical Trials, Research Consent Governance, Preventive Care, and Immunization Campaigns."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _login_headers(client: TestClient, org_id: str, email: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org_id, "email": email, "password": password},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_clinical_trial_consent_guard_preventive_programs_and_immunization_recalls() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "RES-ORG", "name": "CareConnect Research"}).json()
    org_id = org["id"]
    for email, role, pw in (
        ("admin@res.org", "hospital_admin", "AdminPass123!"),
        ("doctor@res.org", "doctor", "DoctorPass123!"),
        ("nurse@res.org", "nurse", "NursePass123!"),
    ):
        reg = client.post(
            "/api/v1/auth/register",
            json={"organization_id": org_id, "email": email, "full_name": role, "password": pw, "role": role},
        )
        assert reg.status_code == 201

    admin_hdr = _login_headers(client, org_id, "admin@res.org", "AdminPass123!")
    doc_hdr = _login_headers(client, org_id, "doctor@res.org", "DoctorPass123!")
    nurse_hdr = _login_headers(client, org_id, "nurse@res.org", "NursePass123!")

    # Second tenant for isolation check
    org2 = client.post("/api/v1/organizations", json={"code": "RES-OTHER", "name": "Other Hospital"}).json()
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org2["id"], "email": "doc2@res.org", "full_name": "Doc2", "password": "DoctorPass123!", "role": "doctor"},
    )
    doc2_hdr = _login_headers(client, org2["id"], "doc2@res.org", "DoctorPass123!")

    # Register synthetic patient
    pat_res = client.post(
        "/api/v1/patients",
        headers=doc_hdr,
        json={
            "first_name": "Kavya",
            "last_name": "Menon",
            "date_of_birth": "1986-04-19",
            "gender": "female",
            "phone": "+919820011223",
        },
    )
    assert pat_res.status_code == 201
    patient_id = pat_res.json()["id"]

    # Doctor creates IRB-approved clinical trial
    trial_res = client.post(
        "/api/v1/programs/trials",
        headers=doc_hdr,
        json={
            "study_code": "CT-HTN-2026",
            "title": "Community Hypertension Adherence Observational Study",
            "phase": "observational",
            "therapeutic_area": "Cardiology",
            "sponsor_name": "CareConnect Clinical Research Foundation",
            "irb_approval_number": "IRB-2026-0412",
            "status": "recruiting",
            "target_enrollment": 120,
        },
    )
    assert trial_res.status_code == 201
    study_id = trial_res.json()["id"]

    # Tenant isolation: doc2 cannot see org1's trials or enroll org1 patients
    assert client.get("/api/v1/programs/trials", headers=doc2_hdr).json() == []
    cross_tenant = client.post(
        f"/api/v1/programs/trials/{study_id}/enroll",
        headers=doc2_hdr,
        json={"patient_id": patient_id, "consent_signed": True, "arm_assignment": "cohort_a"},
    )
    assert cross_tenant.status_code == 403

    # Enrollment MUST be blocked without explicit consent signature
    unconsented = client.post(
        f"/api/v1/programs/trials/{study_id}/enroll",
        headers=doc_hdr,
        json={"patient_id": patient_id, "consent_signed": False, "arm_assignment": "cohort_a"},
    )
    assert unconsented.status_code == 422

    # Enrollment succeeds once signed consent is present
    enrolled = client.post(
        f"/api/v1/programs/trials/{study_id}/enroll",
        headers=doc_hdr,
        json={"patient_id": patient_id, "consent_signed": True, "arm_assignment": "cohort_a"},
    )
    assert enrolled.status_code == 201
    assert enrolled.json()["consent_signed"] is True

    # Duplicate enrollment in same study is rejected
    dup = client.post(
        f"/api/v1/programs/trials/{study_id}/enroll",
        headers=doc_hdr,
        json={"patient_id": patient_id, "consent_signed": True, "arm_assignment": "cohort_a"},
    )
    assert dup.status_code == 409

    # Hospital Admin creates Preventive Immunization Campaign (doctor forbidden from org:write)
    doc_prog = client.post(
        "/api/v1/programs/preventive",
        headers=doc_hdr,
        json={
            "program_code": "IMM-FLU-2026",
            "name": "Seasonal Influenza Drive",
            "screening_category": "immunization_drive",
        },
    )
    assert doc_prog.status_code == 403

    admin_prog = client.post(
        "/api/v1/programs/preventive",
        headers=admin_hdr,
        json={
            "program_code": "IMM-FLU-2026",
            "name": "Seasonal Influenza Drive",
            "screening_category": "immunization_drive",
            "target_age_min": 18,
            "target_age_max": 85,
            "recommended_interval_days": 365,
        },
    )
    assert admin_prog.status_code == 201
    program_id = admin_prog.json()["id"]

    # Nurse forbidden from ehr:write immunization dose recording; doctor records it
    due_yesterday = (date.today() - timedelta(days=1)).isoformat()
    nurse_attempt = client.post(
        "/api/v1/programs/immunizations",
        headers=nurse_hdr,
        json={
            "program_id": program_id,
            "patient_id": patient_id,
            "vaccine_name": "Quadrivalent Influenza Vaccine",
            "cvx_code": "158",
            "dose_number": 1,
            "lot_number": "FLU-26-881",
            "next_due_date": due_yesterday,
        },
    )
    assert nurse_attempt.status_code == 403

    dose_res = client.post(
        "/api/v1/programs/immunizations",
        headers=doc_hdr,
        json={
            "program_id": program_id,
            "patient_id": patient_id,
            "vaccine_name": "Quadrivalent Influenza Vaccine",
            "cvx_code": "158",
            "dose_number": 1,
            "lot_number": "FLU-26-881",
            "next_due_date": due_yesterday,
        },
    )
    assert dose_res.status_code == 201

    recalls = client.get("/api/v1/programs/immunizations/recalls", headers=nurse_hdr)
    assert recalls.status_code == 200
    assert any(r["patient_id"] == patient_id and r["cvx_code"] == "158" for r in recalls.json())

    # Audit log records clinical trial enrollment & immunization dosing
    audits = client.get("/api/v1/organizations/audit-events/list", headers=admin_hdr)
    assert audits.status_code == 200
    actions = {ev["action"] for ev in audits.json()}
    assert {"CLINICAL_TRIAL_REGISTERED", "TRIAL_PATIENT_ENROLLED", "IMMUNIZATION_DOSE_RECORDED"}.issubset(actions)

    prog = client.get(f"/api/v1/programs/trials/{study_id}/progress", headers=doc_hdr)
    assert prog.status_code == 200
    assert prog.json()["current_enrollment"] == 1
    assert prog.json()["by_arm"]["cohort_a"] == 1

    elig = client.get(f"/api/v1/programs/preventive/eligible/{patient_id}", headers=doc_hdr)
    assert elig.status_code == 200
    assert len(elig.json()) == 1
