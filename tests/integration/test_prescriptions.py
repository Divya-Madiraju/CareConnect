"""Integration tests for digital prescriptions, safety alerts, RBAC prescriber check, and PDF export."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_prescription_safety_checks_pharmacist_verify_and_pdf() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "RX-ORG", "name": "CareConnect Pharmacy Net"}).json()

    def reg_login(email: str, role: str):
        client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org["id"],
                "email": email,
                "full_name": f"Dr/Staff {role}",
                "password": "Password123!",
                "role": role,
            },
        )
        t = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return {"Authorization": f"Bearer {t['access_token']}"}

    doc_h = reg_login("doc@rx.org", "doctor")
    pharm_h = reg_login("pharm@rx.org", "pharmacist")
    nurse_h = reg_login("nurse@rx.org", "nurse")

    # Seed curated medication reference and interaction reference
    assert (
        client.post(
            "/api/v1/prescriptions/references/medications",
            json={"generic_name": "amoxicillin", "drug_class": "penicillin", "min_daily_dose_mg": 500, "max_daily_dose_mg": 3000},
            headers=pharm_h,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/prescriptions/references/interactions",
            json={
                "drug_a_generic": "warfarin",
                "drug_b_generic": "aspirin",
                "severity": "major",
                "clinical_effect": "Increased bleeding risk",
                "management_guidance": "Monitor INR closely or select alternative",
            },
            headers=pharm_h,
        ).status_code
        == 201
    )

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Suresh",
            "last_name": "Reddy",
            "date_of_birth": "1972-09-10",
            "gender": "male",
            "phone": "+919844556677",
        },
        headers=doc_h,
    ).json()

    # Record allergy to amoxicillin
    assert (
        client.post(
            f"/api/v1/ehr/patients/{patient['id']}/allergies",
            json={"substance": "amoxicillin", "category": "medication", "severity": "severe", "reaction": "Urticaria"},
            headers=doc_h,
        ).status_code
        == 201
    )

    # Nurse must not be allowed to issue a prescription
    assert (
        client.post(
            "/api/v1/prescriptions",
            json={
                "patient_id": patient["id"],
                "items": [{"medication_name": "Paracetamol 500mg", "generic_name": "acetaminophen", "dosage_mg": 500, "dosage_display": "500mg", "frequency": "BID"}],
            },
            headers=nurse_h,
        ).status_code
        == 403
    )

    # Prescribing amoxicillin triggers clinical safety block (422) without override justification
    blocked = client.post(
        "/api/v1/prescriptions",
        json={
            "patient_id": patient["id"],
            "items": [
                {
                    "medication_name": "Amoxil 500",
                    "generic_name": "amoxicillin",
                    "dosage_mg": 500,
                    "dosage_display": "500mg",
                    "frequency": "TID",
                    "doses_per_day": 3,
                }
            ],
        },
        headers=doc_h,
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "CLINICAL_SAFETY_CHECK_FAILED"

    # Safe prescription with warfarin + aspirin triggers interaction alert, allowed with explicit override justification
    rx1 = client.post(
        "/api/v1/prescriptions",
        json={
            "patient_id": patient["id"],
            "items": [
                {"medication_name": "Warfarin 5mg", "generic_name": "warfarin", "dosage_mg": 5, "dosage_display": "5mg", "frequency": "OD"},
                {"medication_name": "Ecosprin 75mg", "generic_name": "aspirin", "dosage_mg": 75, "dosage_display": "75mg", "frequency": "OD"},
            ],
            "override_warnings": True,
            "override_justification": "Cardiology dual therapy approved with weekly INR monitoring",
        },
        headers=doc_h,
    )
    assert rx1.status_code == 201
    rx_data = rx1.json()
    assert len(rx_data["warnings"]) == 1
    assert rx_data["warnings"][0]["warning_type"] == "drug_interaction"

    # Transmit to pharmacy -> pharmacist verifies -> PDF export works
    assert client.post(f"/api/v1/prescriptions/{rx_data['id']}/transmit", headers=doc_h).json()["status"] == "transmitted"
    assert client.post(f"/api/v1/prescriptions/{rx_data['id']}/verify", headers=pharm_h).json()["status"] == "verified"

    pdf_res = client.get(f"/api/v1/prescriptions/{rx_data['id']}/pdf", headers=doc_h)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")

    # Curated reference listing and pediatric safety preview
    assert len(client.get("/api/v1/prescriptions/references/medications", headers=doc_h).json()) == 1
    assert len(client.get("/api/v1/prescriptions/references/interactions", headers=doc_h).json()) == 1

    peds_patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Aarav",
            "last_name": "Nair",
            "date_of_birth": "2018-04-12",
            "gender": "male",
            "phone": "+919844556688",
        },
        headers=doc_h,
    ).json()
    preview = client.post(
        "/api/v1/prescriptions/safety-preview",
        json={
            "patient_id": peds_patient["id"],
            "items": [{"medication_name": "Aspirin 75mg", "generic_name": "aspirin", "dosage_mg": 75, "dosage_display": "75mg", "frequency": "OD"}],
        },
        headers=doc_h,
    )
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["is_pediatric"] is True
    assert pdata["requires_override"] is True
    assert any(w["warning_type"] == "pediatric_caution" for w in pdata["warnings"])
