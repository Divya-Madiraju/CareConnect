"""Integration tests for infection control, allergen-safe meal orders, and biomedical waste."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_infection_control_nutrition_allergy_guard_and_waste() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "IPC-ORG", "name": "CareConnect Hygiene"}).json()

    def reg_login(email: str, role: str):
        client.post(
            "/api/v1/auth/register",
            json={"organization_id": org["id"], "email": email, "full_name": f"User {role}", "password": "Password123!", "role": role},
        )
        t = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return {"Authorization": f"Bearer {t['access_token']}"}

    admin_h = reg_login("admin@ipc.org", "hospital_admin")
    doc_h = reg_login("doc@ipc.org", "doctor")
    nurse_h = reg_login("nurse@ipc.org", "nurse")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "H1"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "B1"}, headers=admin_h).json()
    ward = client.post("/api/v1/operations/wards", json={"branch_id": br["id"], "code": "W1", "name": "Med Ward"}, headers=admin_h).json()

    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Tara", "last_name": "Singh", "date_of_birth": "1986-04-08", "gender": "female", "phone": "+919811223344"},
        headers=doc_h,
    ).json()
    client.post(
        f"/api/v1/ehr/patients/{patient['id']}/allergies",
        json={"substance": "peanuts", "category": "food", "severity": "life_threatening", "reaction": "Anaphylaxis"},
        headers=doc_h,
    )

    # Infection control case + hand hygiene audit
    ipc = client.post(
        "/api/v1/support-clinical/infection/cases",
        json={"patient_id": patient["id"], "ward_id": ward["id"], "infection_category": "CAUTI", "isolation_precaution": "contact"},
        headers=doc_h,
    )
    assert ipc.status_code == 201
    hh = client.post(
        "/api/v1/support-clinical/infection/hand-hygiene",
        json={"ward_id": ward["id"], "opportunities_observed": 20, "compliant_actions": 19},
        headers=nurse_h,
    )
    assert hh.status_code == 201
    assert hh.json()["compliance_percent"] == 95.0

    # Meal containing peanuts must be blocked (422)
    blocked_meal = client.post(
        "/api/v1/support-clinical/nutrition/meals",
        json={"patient_id": patient["id"], "diet_type": "diabetic", "ingredients_tags": ["oats", "peanuts"]},
        headers=nurse_h,
    )
    assert blocked_meal.status_code == 422

    safe_meal = client.post(
        "/api/v1/support-clinical/nutrition/meals",
        json={"patient_id": patient["id"], "diet_type": "diabetic", "ingredients_tags": ["oats", "almonds"]},
        headers=nurse_h,
    )
    assert safe_meal.status_code == 201

    # Bio-medical waste manifest collection -> disposal
    waste = client.post(
        "/api/v1/support-clinical/waste/batches",
        json={"branch_id": br["id"], "ward_id": ward["id"], "waste_category": "yellow_infectious", "weight_kg": 14.5, "treatment_method": "incineration"},
        headers=nurse_h,
    ).json()
    disposed = client.post(f"/api/v1/support-clinical/waste/batches/{waste['id']}/dispose", headers=nurse_h).json()
    assert disposed["status"] == "treated_disposed"

    ipc_sum = client.get("/api/v1/support-clinical/infection/summary", headers=doc_h)
    assert ipc_sum.status_code == 200
    assert ipc_sum.json()["total_cases"] == 1
    assert ipc_sum.json()["average_hand_hygiene_compliance_pct"] == 95.0

    waste_sum = client.get("/api/v1/support-clinical/waste/summary", headers=nurse_h)
    assert waste_sum.status_code == 200
    assert waste_sum.json()["disposed_batches"] == 1
    assert waste_sum.json()["total_weight_kg"] == 14.5
