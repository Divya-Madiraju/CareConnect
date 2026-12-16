"""Integration tests for ICU stay/ventilator/flowsheet and ambulance EMS handover to ED."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_icu_ventilator_flowsheet_and_ambulance_handover() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "ICU-ORG", "name": "CareConnect Critical"}).json()

    def reg_login(email: str, role: str):
        u = client.post(
            "/api/v1/auth/register",
            json={"organization_id": org["id"], "email": email, "full_name": f"User {role}", "password": "Password123!", "role": role},
        ).json()
        t = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return u["id"], {"Authorization": f"Bearer {t['access_token']}"}

    _, admin_h = reg_login("admin@icu.org", "hospital_admin")
    doc_uid, doc_h = reg_login("doc@icu.org", "doctor")
    _, nurse_h = reg_login("nurse@icu.org", "nurse")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "H1"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "B1"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": br["id"], "code": "ICU", "name": "ICU"}, headers=admin_h).json()
    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={"user_id": doc_uid, "department_id": dept["id"], "branch_id": br["id"], "full_name": "Dr. Critical", "license_number": "LIC-ICU1", "specialization": "Pulmonology"},
        headers=admin_h,
    ).json()
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Ramesh", "last_name": "Babu", "date_of_birth": "1959-10-03", "gender": "male", "phone": "+919899887766"},
        headers=doc_h,
    ).json()

    stay = client.post(
        "/api/v1/critical-care/icu/stays",
        json={"patient_id": patient["id"], "attending_doctor_id": doctor["id"], "icu_unit_type": "medical", "acuity_level": "critical"},
        headers=doc_h,
    )
    assert stay.status_code == 201
    stay_id = stay.json()["id"]

    vent = client.post(
        f"/api/v1/critical-care/icu/stays/{stay_id}/ventilator",
        json={"ventilation_mode": "PSV", "fio2_percent": 35, "peep_cmh2o": 5.0, "tidal_volume_ml": 460, "respiratory_rate_set": 14, "spo2_percent": 97.0},
        headers=nurse_h,
    )
    assert vent.status_code == 201
    assert vent.json()["weaning_candidate"] is True

    flow = client.post(
        f"/api/v1/critical-care/icu/stays/{stay_id}/flowsheet",
        json={"fluid_intake_ml": 1200, "urine_output_ml": 900, "gcs_score": 14, "map_mmhg": 78},
        headers=nurse_h,
    )
    assert flow.status_code == 201
    assert flow.json()["net_balance_ml"] == 300.0

    # Register ambulance -> dispatch -> handover automatically creates ED triage entry and frees unit
    amb = client.post(
        "/api/v1/critical-care/ambulances",
        json={"vehicle_number": "TS-09-EMS-108", "unit_type": "ALS", "branch_id": br["id"], "crew_lead_name": "Paramedic Arun"},
        headers=admin_h,
    ).json()
    dispatch_res = client.post(
        "/api/v1/critical-care/ambulances/dispatch",
        json={"ambulance_id": amb["id"], "destination_branch_id": br["id"], "caller_contact": "108", "pickup_location": "NH-65 Km 14", "chief_complaint": "Road traffic polytrauma"},
        headers=nurse_h,
    )
    assert dispatch_res.status_code == 201
    dispatch = dispatch_res.json()
    assert len(client.get("/api/v1/critical-care/ambulances/available", headers=nurse_h).json()) == 0

    handover = client.post(
        f"/api/v1/critical-care/ambulances/dispatch/{dispatch['id']}/handover",
        json={"pre_hospital_vitals": {"hr": 112, "spo2": 93}, "triage_level": 1, "create_ed_encounter": True},
        headers=nurse_h,
    )
    assert handover.status_code == 200
    assert handover.json()["handover_ed_encounter_id"] is not None
    assert len(client.get("/api/v1/critical-care/ambulances/available", headers=nurse_h).json()) == 1

    icu_sum = client.get(f"/api/v1/critical-care/icu/stays/{stay_id}/summary", headers=doc_h)
    assert icu_sum.status_code == 200
    assert icu_sum.json()["latest_weaning_candidate"] is True
    assert icu_sum.json()["cumulative_net_balance_ml"] == 300.0

    fleet = client.get("/api/v1/critical-care/ambulances/telemetry", headers=nurse_h)
    assert fleet.status_code == 200
    assert fleet.json()["total_units"] == 1
    assert fleet.json()["completed_missions"] == 1
