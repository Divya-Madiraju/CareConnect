"""Integration tests for telemedicine, blood bank compatibility, radiology, surgery OT, equipment, and quality."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_enterprise_clinical_modules_workflows() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "ENT-ORG", "name": "CareConnect Enterprise"}).json()

    def reg_login(email: str, role: str):
        u = client.post(
            "/api/v1/auth/register",
            json={"organization_id": org["id"], "email": email, "full_name": f"Staff {role}", "password": "Password123!", "role": role},
        ).json()
        t = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return u["id"], {"Authorization": f"Bearer {t['access_token']}"}

    _, admin_h = reg_login("admin@ent.org", "hospital_admin")
    doc_uid, doc_h = reg_login("doc@ent.org", "doctor")
    _, lab_h = reg_login("lab@ent.org", "lab_tech")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "H1"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "B1"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": br["id"], "code": "SURG", "name": "Surgery"}, headers=admin_h).json()
    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={"user_id": doc_uid, "department_id": dept["id"], "branch_id": br["id"], "full_name": "Dr. Bose", "license_number": "LIC-ENT1", "specialization": "General Surgery"},
        headers=admin_h,
    ).json()
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Diya", "last_name": "Kapoor", "date_of_birth": "1983-06-22", "gender": "female", "phone": "+919877889900"},
        headers=doc_h,
    ).json()

    # Telemedicine requires explicit consent
    assert (
        client.post(
            "/api/v1/enterprise/telemedicine/sessions",
            json={"patient_id": patient["id"], "doctor_id": doctor["id"], "patient_consent_captured": False},
            headers=doc_h,
        ).status_code
        == 422
    )
    tel = client.post(
        "/api/v1/enterprise/telemedicine/sessions",
        json={"patient_id": patient["id"], "doctor_id": doctor["id"], "patient_consent_captured": True},
        headers=doc_h,
    )
    assert tel.status_code == 201
    assert tel.json()["provider_mode"] == "local_demo"

    ready = client.post(
        "/api/v1/enterprise/telemedicine/readiness-check",
        json={"patient_id": patient["id"], "bandwidth_kbps": 1200, "consent_captured": True, "identity_verified": True},
        headers=doc_h,
    )
    assert ready.status_code == 200
    assert ready.json()["ready"] is True
    assert len(client.get("/api/v1/enterprise/telemedicine/sessions?status=active", headers=doc_h).json()) == 1
    assert client.post(f"/api/v1/enterprise/telemedicine/sessions/{tel.json()['id']}/complete", headers=doc_h).json()["status"] == "completed"

    # Blood bank issue requires compatibility verification
    unit = client.post(
        "/api/v1/enterprise/blood-bank/units",
        json={"blood_group": "O+", "component_type": "packed_rbc", "collected_on": str(date.today()), "expires_on": str(date.today() + timedelta(days=30)), "storage_location": "Fridge-A2"},
        headers=lab_h,
    ).json()
    assert client.post(f"/api/v1/enterprise/blood-bank/units/{unit['id']}/issue", json={"patient_id": patient["id"], "compatibility_verified": False}, headers=lab_h).status_code == 422
    assert client.post(f"/api/v1/enterprise/blood-bank/units/{unit['id']}/issue", json={"patient_id": patient["id"], "compatibility_verified": True}, headers=lab_h).json()["status"] == "issued"

    # Second O- unit should be compatible with A+ recipient
    client.post(
        "/api/v1/enterprise/blood-bank/units",
        json={"blood_group": "O-", "component_type": "packed_rbc", "collected_on": str(date.today()), "expires_on": str(date.today() + timedelta(days=5)), "storage_location": "Fridge-A1"},
        headers=lab_h,
    )
    compat = client.get("/api/v1/enterprise/blood-bank/compatibility-check?recipient_group=A%2B&component_type=packed_rbc", headers=lab_h)
    assert compat.status_code == 200
    assert compat.json()["available_unit_count"] == 1
    inv_sum = client.get("/api/v1/enterprise/blood-bank/inventory-summary?within_days=7", headers=lab_h).json()
    assert inv_sum["available_by_group"]["O-"] == 1
    assert inv_sum["expiring_soon_count"] == 1

    # Radiology & Surgery OT conflict check
    rad = client.post("/api/v1/enterprise/radiology/orders", json={"patient_id": patient["id"], "modality": "CT", "body_part": "Chest", "clinical_indication": "Evaluate cough"}, headers=doc_h).json()
    assert client.post(f"/api/v1/enterprise/radiology/orders/{rad['id']}/verify-report", json={"report_findings": "No acute pulmonary infiltrate."}, headers=doc_h).json()["status"] == "verified"

    surg = client.post(
        "/api/v1/enterprise/surgery/schedules",
        json={"patient_id": patient["id"], "lead_surgeon_id": doctor["id"], "theatre_room": "OT-1", "procedure_name": "Laparoscopic Cholecystectomy", "scheduled_start": "2026-12-22T09:00:00Z", "scheduled_end": "2026-12-22T11:00:00Z"},
        headers=doc_h,
    )
    assert surg.status_code == 201
    surg_id = surg.json()["id"]
    assert client.post(
        "/api/v1/enterprise/surgery/schedules",
        json={"patient_id": patient["id"], "lead_surgeon_id": doctor["id"], "theatre_room": "OT-1", "procedure_name": "Appendectomy", "scheduled_start": "2026-12-22T10:00:00Z", "scheduled_end": "2026-12-22T12:00:00Z"},
        headers=doc_h,
    ).status_code == 409

    # WHO Surgical Checklist safety gates & OR utilization
    assert client.post(
        f"/api/v1/enterprise/surgery/schedules/{surg_id}/checklist",
        json={"phase": "sign_in", "patient_identity_confirmed": True, "surgical_site_marked": False, "anesthesia_safety_checked": True},
        headers=doc_h,
    ).status_code == 422
    assert client.post(
        f"/api/v1/enterprise/surgery/schedules/{surg_id}/checklist",
        json={"phase": "sign_in", "patient_identity_confirmed": True, "surgical_site_marked": True, "anesthesia_safety_checked": True},
        headers=doc_h,
    ).json()["status"] == "sign_in_verified"
    assert client.post(
        f"/api/v1/enterprise/surgery/schedules/{surg_id}/checklist",
        json={"phase": "sign_out", "instrument_sponge_count_verified": True},
        headers=doc_h,
    ).json()["status"] == "completed"
    util = client.get("/api/v1/enterprise/surgery/utilization", headers=doc_h).json()
    assert util["completed_cases"] == 1
    assert util["by_theatre_room"]["OT-1"]["scheduled_minutes"] == 120

    # Equipment & Quality incident
    assert client.post("/api/v1/enterprise/equipment", json={"asset_tag": "VENT-01", "name": "ICU Ventilator", "category": "Respiratory", "branch_id": br["id"]}, headers=admin_h).status_code == 201
    assert client.post("/api/v1/enterprise/quality/incidents", json={"category": "medication_near_miss", "severity": "moderate", "description": "Look-alike packaging flagged prior to administration"}, headers=doc_h).status_code == 201
