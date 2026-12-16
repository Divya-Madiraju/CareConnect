"""Integration tests for EHR encounters, non-destructive note versioning, vitals, allergies, and conditions."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_ehr_encounter_and_non_destructive_note_versioning() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "EHR-ORG", "name": "EHR Medical"}).json()

    def reg_login(email: str, role: str):
        u = client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org["id"],
                "email": email,
                "full_name": f"User {role}",
                "password": "Password123!",
                "role": role,
            },
        ).json()
        t = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return u["id"], {"Authorization": f"Bearer {t['access_token']}"}

    _, admin_h = reg_login("admin@ehr.org", "hospital_admin")
    doc_uid, doc_h = reg_login("doc@ehr.org", "doctor")
    _, nurse_h = reg_login("nurse@ehr.org", "nurse")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "Hosp"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "Br"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": br["id"], "code": "GEN", "name": "General"}, headers=admin_h).json()

    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={
            "user_id": doc_uid,
            "department_id": dept["id"],
            "branch_id": br["id"],
            "full_name": "Dr. Rao",
            "license_number": "LIC-7788",
            "specialization": "Internal Medicine",
        },
        headers=admin_h,
    ).json()

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Kavya",
            "last_name": "Menon",
            "date_of_birth": "1994-02-20",
            "gender": "female",
            "phone": "+919822334455",
        },
        headers=doc_h,
    ).json()

    # Start encounter
    enc = client.post(
        "/api/v1/ehr/encounters",
        json={"patient_id": patient["id"], "doctor_id": doctor["id"], "chief_complaint": "Persistent cough"},
        headers=doc_h,
    )
    assert enc.status_code == 201
    enc_id = enc.json()["id"]

    # Nurse records vitals
    vit = client.post(
        f"/api/v1/ehr/patients/{patient['id']}/vitals",
        json={"encounter_id": enc_id, "temperature_c": 38.1, "heart_rate_bpm": 88, "spo2_percent": 98.0},
        headers=nurse_h,
    )
    assert vit.status_code == 201

    # Doctor creates clinical note v1 and revises it to v2 without overwriting v1
    v1 = client.post(
        "/api/v1/ehr/notes",
        json={"encounter_id": enc_id, "note_type": "soap", "content": "Initial assessment: mild bronchitis."},
        headers=doc_h,
    ).json()
    assert v1["version_number"] == 1
    assert v1["is_current_version"] is True

    v2 = client.post(
        f"/api/v1/ehr/notes/{v1['note_group_id']}/revise",
        json={"content": "Updated assessment after chest auscultation: acute viral bronchitis.", "sign_immediately": True},
        headers=doc_h,
    ).json()
    assert v2["version_number"] == 2
    assert v2["previous_version_id"] == v1["id"]
    assert v2["is_signed"] is True

    versions = client.get(f"/api/v1/ehr/notes/{v1['note_group_id']}/versions", headers=doc_h).json()
    assert len(versions) == 2
    assert versions[0]["is_current_version"] is False
    assert versions[1]["is_current_version"] is True

    # Add allergy & condition, complete encounter, inspect longitudinal record
    assert client.post(
        f"/api/v1/ehr/patients/{patient['id']}/allergies",
        json={"substance": "Penicillin", "category": "medication", "severity": "severe", "reaction": "Anaphylaxis"},
        headers=doc_h,
    ).status_code == 201
    assert client.post(
        f"/api/v1/ehr/patients/{patient['id']}/conditions",
        json={"encounter_id": enc_id, "icd10_code": "J20.9", "description": "Acute bronchitis, unspecified"},
        headers=doc_h,
    ).status_code == 201
    assert client.post(
        f"/api/v1/ehr/encounters/{enc_id}/complete",
        json={"follow_up_instructions": "Hydration and review in 5 days"},
        headers=doc_h,
    ).json()["status"] == "completed"

    record = client.get(f"/api/v1/ehr/patients/{patient['id']}/record", headers=doc_h).json()
    assert len(record["encounters"]) == 1
    assert len(record["current_notes"]) == 1
    assert len(record["allergies"]) == 1
    assert len(record["conditions"]) == 1
    assert len(record["vitals"]) == 1

    # NEWS2 advisory vitals scoring and encounter completeness audit
    news2 = client.get(f"/api/v1/ehr/patients/{patient['id']}/news2", headers=doc_h)
    assert news2.status_code == 200
    assert news2.json()["total_score"] >= 1
    assert news2.json()["risk_band"] in {"low", "low_medium", "medium", "high"}

    comp = client.get(f"/api/v1/ehr/encounters/{enc_id}/completeness", headers=doc_h)
    assert comp.status_code == 200
    assert comp.json()["has_vitals"] is True
    assert comp.json()["has_signed_note"] is True
    assert comp.json()["has_coded_condition"] is True
    assert "complete_soap_sections" in comp.json()["missing_items"]
    assert comp.json()["completeness_score_pct"] == 75
