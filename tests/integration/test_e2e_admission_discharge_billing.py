"""End-to-end integration workflow: registration -> admission -> EHR/NEWS2 -> discharge -> billing & settlement."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_e2e_patient_admission_ehr_discharge_and_billing_settlement() -> None:
    cfg = Settings(
        app_env="test",
        test_database_url="sqlite:///:memory:",
        redis_url="",
        rate_limit_per_minute=500,
    )
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post(
        "/api/v1/organizations",
        json={"code": "E2E-CARE", "name": "CareConnect Flagship Hospital"},
    ).json()

    def reg_login(email: str, role: str) -> tuple[str, dict[str, str]]:
        user = client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org["id"],
                "email": email,
                "full_name": f"Staff {role}",
                "password": "Password123!",
                "role": role,
            },
        ).json()
        tok = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return user["id"], {"Authorization": f"Bearer {tok['access_token']}"}

    _, admin_h = reg_login("admin@e2ecare.org", "hospital_admin")
    _, recep_h = reg_login("desk@e2ecare.org", "receptionist")
    doc_uid, doc_h = reg_login("doc@e2ecare.org", "doctor")
    _, nurse_h = reg_login("nurse@e2ecare.org", "nurse")
    _, bill_h = reg_login("billing@e2ecare.org", "billing_staff")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H-MAIN", "name": "Main Center"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B-MAIN", "name": "North Wing"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": br["id"], "code": "MED", "name": "Internal Medicine"}, headers=admin_h).json()
    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={
            "user_id": doc_uid,
            "department_id": dept["id"],
            "branch_id": br["id"],
            "full_name": "Dr. Vikram Deshmukh",
            "license_number": "LIC-E2E-1",
            "specialization": "Internal Medicine",
        },
        headers=admin_h,
    ).json()

    ward = client.post("/api/v1/operations/wards", json={"branch_id": br["id"], "code": "W-MED", "name": "Med Ward", "ward_type": "general"}, headers=admin_h).json()
    room = client.post("/api/v1/operations/rooms", json={"ward_id": ward["id"], "room_number": "R-204"}, headers=admin_h).json()
    bed = client.post("/api/v1/operations/beds", json={"ward_id": ward["id"], "room_id": room["id"], "bed_number": "B-204A"}, headers=admin_h).json()

    # 1. Reception registers patient
    patient_res = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Ananya",
            "last_name": "Kulkarni",
            "date_of_birth": "1982-09-14",
            "gender": "female",
            "phone": "+919845011223",
        },
        headers=recep_h,
    )
    assert patient_res.status_code == 201
    patient = patient_res.json()

    # 2. Admit patient to Med Ward bed
    adm_res = client.post(
        "/api/v1/operations/admissions",
        json={
            "patient_id": patient["id"],
            "admitting_doctor_id": doctor["id"],
            "ward_id": ward["id"],
            "bed_id": bed["id"],
            "admission_reason": "Community-acquired pneumonia observation",
        },
        headers=doc_h,
    )
    assert adm_res.status_code == 201
    admission_id = adm_res.json()["id"]
    assert client.get("/api/v1/operations/beds/available", headers=nurse_h).json() == []

    # 3. EHR encounter + nurse vitals + structured SOAP note + ICD-10 condition
    enc = client.post(
        "/api/v1/ehr/encounters",
        json={"patient_id": patient["id"], "doctor_id": doctor["id"], "chief_complaint": "Fever and productive cough"},
        headers=doc_h,
    ).json()
    assert (
        client.post(
            f"/api/v1/ehr/patients/{patient['id']}/vitals",
            json={"encounter_id": enc["id"], "temperature_c": 38.4, "heart_rate_bpm": 96, "spo2_percent": 96.0},
            headers=nurse_h,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/ehr/notes",
            json={
                "encounter_id": enc["id"],
                "note_type": "soap",
                "subjective": "3 days of fever and mild dyspnea.",
                "objective": "Right lower zone crackles; afebrile after IV antibiotics.",
                "assessment": "Community-acquired pneumonia responding to therapy.",
                "plan": "Step down to oral therapy and discharge home.",
                "content": "Structured inpatient SOAP summary.",
                "sign_immediately": True,
            },
            headers=doc_h,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/ehr/patients/{patient['id']}/conditions",
            json={"encounter_id": enc["id"], "icd10_code": "J18.9", "description": "Pneumonia, unspecified organism"},
            headers=doc_h,
        ).status_code
        == 201
    )
    assert client.post(f"/api/v1/ehr/encounters/{enc['id']}/complete", json={"follow_up_instructions": "OPD review in 7 days"}, headers=doc_h).status_code == 200

    completeness = client.get(f"/api/v1/ehr/encounters/{enc['id']}/completeness", headers=doc_h).json()
    assert completeness["completeness_score_pct"] == 100
    assert client.get(f"/api/v1/ehr/patients/{patient['id']}/news2", headers=doc_h).status_code == 200

    # 4. Discharge frees bed
    dis = client.post(
        f"/api/v1/operations/admissions/{admission_id}/discharge",
        json={"discharge_summary": "Clinically stable; step-down oral antibiotics."},
        headers=doc_h,
    )
    assert dis.status_code == 200
    assert len(client.get("/api/v1/operations/beds/available", headers=nurse_h).json()) == 1

    # 5. Billing invoice, payment, and zero remaining balance
    inv = client.post(
        "/api/v1/billing/invoices",
        json={
            "patient_id": patient["id"],
            "encounter_id": enc["id"],
            "admission_id": admission_id,
            "items": [
                {"service_category": "admission", "description": "Med Ward 2 Days", "quantity": 2, "unit_price": 2500, "tax_rate_percent": 0},
                {"service_category": "consultation", "description": "Inpatient Rounds", "quantity": 1, "unit_price": 1500, "tax_rate_percent": 0},
            ],
            "discount_amount": 500,
        },
        headers=bill_h,
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    assert inv.json()["total_amount"] == 6000.0

    assert client.post(f"/api/v1/billing/invoices/{inv_id}/payments", json={"amount": 6000, "payment_method": "card"}, headers=bill_h).status_code == 201
    prov = client.post("/api/v1/billing/insurance/providers", json={"code": "E2E-INS", "name": "CareInsure", "payer_type": "private"}, headers=bill_h).json()
    pol = client.post(
        "/api/v1/billing/insurance/policies",
        json={"patient_id": patient["id"], "provider_id": prov["id"], "policy_number": "POL-E2E-1", "coverage_limit": 200000, "valid_until": str(date.today() + timedelta(days=90))},
        headers=bill_h,
    ).json()
    assert pol["policy_number"] == "POL-E2E-1"

    summary = client.get("/api/v1/billing/summary", headers=bill_h).json()
    assert summary["total_billed"] == 6000.0
    assert summary["total_collected"] == 6000.0
    assert summary["total_outstanding"] == 0.0

    audit_summary = client.get("/api/v1/organizations/audit-events/summary", headers=admin_h)
    assert audit_summary.status_code == 200
    assert audit_summary.json()["total_events"] >= 1
