"""Integration tests for rehab, physio, maternal/neonatal, dialysis, oncology, dental, and mental health."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_specialty_clinical_modules_workflows() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "SPC-ORG", "name": "CareConnect Specialty"}).json()
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "doc@spc.org", "full_name": "Dr. Spec", "password": "Password123!", "role": "doctor"},
    )
    tok = client.post("/api/v1/auth/login", json={"organization_id": org["id"], "email": "doc@spc.org", "password": "Password123!"}).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Anjali", "last_name": "Verma", "date_of_birth": "1991-09-17", "gender": "female", "phone": "+919833445566"},
        headers=headers,
    ).json()

    # Rehab & Physiotherapy
    plan = client.post(
        "/api/v1/specialty/rehab/plans",
        json={"patient_id": patient["id"], "diagnosis_summary": "Post-ACL reconstruction", "baseline_mobility_score": 45, "target_mobility_score": 90},
        headers=headers,
    ).json()
    assert client.post(
        "/api/v1/specialty/rehab/physio-sessions",
        json={"rehab_plan_id": plan["id"], "patient_id": patient["id"], "modality_used": "Quadriceps strengthening & ROM", "achieved_mobility_score": 65},
        headers=headers,
    ).status_code == 201

    # Maternal & Neonatal (NICU auto-flag on low birth weight)
    obs = client.post(
        "/api/v1/specialty/maternal/obstetric",
        json={"patient_id": patient["id"], "gravida": 1, "para": 0, "gestational_weeks": 36, "expected_delivery_date": str(date.today() + timedelta(days=20)), "risk_category": "high_risk"},
        headers=headers,
    ).json()
    deliv = client.post(
        "/api/v1/specialty/maternal/delivery",
        json={"obstetric_record_id": obs["id"], "delivery_mode": "cesarean", "birth_weight_grams": 2200, "apgar_1min": 7, "apgar_5min": 8},
        headers=headers,
    ).json()
    assert deliv["nicu_admission_required"] is True

    # Dialysis adequacy
    dial = client.post(
        "/api/v1/specialty/dialysis/sessions",
        json={"patient_id": patient["id"], "dry_weight_kg": 58.0, "pre_weight_kg": 60.2, "post_weight_kg": 58.1, "ultrafiltration_ml": 2100, "kt_v_achieved": 1.45},
        headers=headers,
    ).json()
    assert dial["adequate"] is True

    # Oncology chemo >10% overdose guard
    onc = client.post(
        "/api/v1/specialty/oncology/cases",
        json={"patient_id": patient["id"], "primary_site": "Breast", "tnm_stage": "IIA", "regimen_name": "AC-T", "body_surface_area_m2": 1.65},
        headers=headers,
    ).json()
    assert client.post(
        "/api/v1/specialty/oncology/cycles",
        json={"oncology_case_id": onc["id"], "cycle_number": 1, "planned_dose_mg": 100, "administered_dose_mg": 125},
        headers=headers,
    ).status_code == 422
    assert client.post(
        "/api/v1/specialty/oncology/cycles",
        json={"oncology_case_id": onc["id"], "cycle_number": 1, "planned_dose_mg": 100, "administered_dose_mg": 100},
        headers=headers,
    ).status_code == 201

    # Dental & Mental health
    assert client.post(
        "/api/v1/specialty/dental/procedures",
        json={"patient_id": patient["id"], "fdi_tooth_number": 36, "procedure_name": "Composite restoration", "tooth_surface": "MOD"},
        headers=headers,
    ).status_code == 201
    mh = client.post(
        "/api/v1/specialty/mental-health/assessments",
        json={"patient_id": patient["id"], "phq9_score": 16, "gad7_score": 11, "safety_plan_active": True},
        headers=headers,
    ).json()
    assert mh["depression_severity"] == "moderately_severe"
    assert mh["confidentiality_restricted"] is True

    dial_sum = client.get(f"/api/v1/specialty/dialysis/patients/{patient['id']}/summary", headers=headers)
    assert dial_sum.status_code == 200
    assert dial_sum.json()["adequacy_rate_pct"] == 100.0

    onc_sum = client.get(f"/api/v1/specialty/oncology/cases/{onc['id']}/summary", headers=headers)
    assert onc_sum.status_code == 200
    assert onc_sum.json()["cycles_administered"] == 1
    assert onc_sum.json()["total_administered_dose_mg"] == 100.0
