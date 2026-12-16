"""Integration tests for ward/bed allocation, inpatient admission/transfer/discharge, nursing, and ED triage."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_inpatient_admission_transfer_discharge_and_emergency_queue() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "OPS-ORG", "name": "CareConnect Central"}).json()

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

    _, admin_h = reg_login("admin@ops.org", "hospital_admin")
    doc_uid, doc_h = reg_login("doc@ops.org", "doctor")
    nurse_uid, nurse_h = reg_login("nurse@ops.org", "nurse")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "H1"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "B1"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": br["id"], "code": "ICU", "name": "ICU"}, headers=admin_h).json()
    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={"user_id": doc_uid, "department_id": dept["id"], "branch_id": br["id"], "full_name": "Dr. Sen", "license_number": "LIC-OPS1", "specialization": "Critical Care"},
        headers=admin_h,
    ).json()

    ward = client.post("/api/v1/operations/wards", json={"branch_id": br["id"], "code": "W-ICU", "name": "ICU Ward", "ward_type": "icu"}, headers=admin_h).json()
    room = client.post("/api/v1/operations/rooms", json={"ward_id": ward["id"], "room_number": "R-101"}, headers=admin_h).json()
    bed1 = client.post("/api/v1/operations/beds", json={"ward_id": ward["id"], "room_id": room["id"], "bed_number": "B-1"}, headers=admin_h).json()
    bed2 = client.post("/api/v1/operations/beds", json={"ward_id": ward["id"], "room_id": room["id"], "bed_number": "B-2"}, headers=admin_h).json()

    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Kabir", "last_name": "Joshi", "date_of_birth": "1968-01-19", "gender": "male", "phone": "+919800009999"},
        headers=doc_h,
    ).json()

    # Admit to bed1
    adm = client.post(
        "/api/v1/operations/admissions",
        json={"patient_id": patient["id"], "admitting_doctor_id": doctor["id"], "ward_id": ward["id"], "bed_id": bed1["id"], "admission_reason": "Post-op monitoring"},
        headers=doc_h,
    )
    assert adm.status_code == 201
    adm_id = adm.json()["id"]

    # Available beds should now be only bed2
    avail = client.get("/api/v1/operations/beds/available", headers=nurse_h).json()
    assert [b["id"] for b in avail] == [bed2["id"]]

    # Transfer patient from bed1 to bed2
    xfer = client.post(f"/api/v1/operations/admissions/{adm_id}/transfer", json={"to_bed_id": bed2["id"], "reason": "Closer to central monitoring"}, headers=nurse_h)
    assert xfer.status_code == 200
    assert xfer.json()["bed_id"] == bed2["id"]

    # Nursing assignment and shift note
    assert client.post(
        "/api/v1/operations/nursing/assignments",
        json={"nurse_user_id": nurse_uid, "patient_id": patient["id"], "ward_id": ward["id"], "shift_label": "morning", "shift_start": "2026-12-15T06:00:00Z", "shift_end": "2026-12-15T14:00:00Z"},
        headers=admin_h,
    ).status_code == 201
    assert client.post(
        "/api/v1/operations/nursing/notes",
        json={"patient_id": patient["id"], "admission_id": adm_id, "shift_label": "morning", "note": "Vitals stable; ambulated in room."},
        headers=nurse_h,
    ).status_code == 201

    # Discharge patient frees bed2
    dis = client.post(f"/api/v1/operations/admissions/{adm_id}/discharge", json={"discharge_summary": "Recovered; home with follow-up."}, headers=doc_h)
    assert dis.status_code == 200
    assert dis.json()["status"] == "discharged"
    assert len(client.get("/api/v1/operations/beds/available", headers=nurse_h).json()) == 2

    # Emergency intake without prior registration (never delayed!)
    ed1 = client.post(
        "/api/v1/operations/emergency/intake",
        json={"branch_id": br["id"], "unregistered_patient_alias": "John Doe Trauma Bay 2", "triage_level": 1, "chief_complaint": "Acute airway distress"},
        headers=nurse_h,
    )
    assert ed1.status_code == 201
    queue = client.get("/api/v1/operations/emergency/queue", headers=nurse_h).json()
    assert len(queue) == 1
    assert queue[0]["triage_level"] == 1

    occ = client.get("/api/v1/operations/beds/occupancy", headers=nurse_h)
    assert occ.status_code == 200
    assert occ.json()["total_beds"] == 2
    assert occ.json()["available_beds"] == 2

    sla = client.get("/api/v1/operations/emergency/sla-status?reference_time=2099-01-01T00:00:00Z", headers=nurse_h)
    assert sla.status_code == 200
    assert sla.json()["active_count"] == 1
    assert sla.json()["breached_count"] == 1
    assert sla.json()["items"][0]["sla_target_minutes"] == 5
