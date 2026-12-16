"""Integration tests for doctor schedules, slot generation, conflict detection, and appointments."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _setup_appointment_env():
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "MED-1", "name": "MedCenter"}).json()

    def register_login(email: str, role: str):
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
        tok = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return u["id"], {"Authorization": f"Bearer {tok['access_token']}"}

    _, admin_h = register_login("admin@med.org", "hospital_admin")
    doc_uid, doc_h = register_login("doc@med.org", "doctor")

    hosp = client.post(
        "/api/v1/organizations/hospitals",
        json={"code": "H1", "name": "Main Hospital", "bed_capacity": 120},
        headers=admin_h,
    ).json()
    branch = client.post(
        "/api/v1/organizations/branches",
        json={"hospital_id": hosp["id"], "code": "B1", "name": "North Wing"},
        headers=admin_h,
    ).json()
    dept = client.post(
        "/api/v1/organizations/departments",
        json={"branch_id": branch["id"], "code": "CARD", "name": "Cardiology"},
        headers=admin_h,
    ).json()

    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={
            "user_id": doc_uid,
            "department_id": dept["id"],
            "branch_id": branch["id"],
            "full_name": "Dr. Vikram Patel",
            "license_number": "MCI-90123",
            "specialization": "Cardiology",
            "consultation_duration_minutes": 30,
            "consultation_fee": 800,
        },
        headers=admin_h,
    ).json()

    # 2026-12-21 is a Monday (weekday=0)
    sched = client.post(
        f"/api/v1/appointments/doctors/{doctor['id']}/schedules",
        json={"day_of_week": 0, "start_time": "09:00:00", "end_time": "11:00:00", "slot_duration_minutes": 30},
        headers=admin_h,
    )
    assert sched.status_code == 201

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Neha",
            "last_name": "Nair",
            "date_of_birth": "1988-08-14",
            "gender": "female",
            "phone": "+919900001111",
        },
        headers=doc_h,
    ).json()

    return client, admin_h, doc_h, doctor, patient


def test_appointment_booking_conflict_reschedule_and_waitlist() -> None:
    client, _admin_h, doc_h, doctor, patient = _setup_appointment_env()

    # Check slots before booking (4 slots: 09:00, 09:30, 10:00, 10:30)
    slots = client.get(
        f"/api/v1/appointments/doctors/{doctor['id']}/slots?target_date=2026-12-21",
        headers=doc_h,
    ).json()
    assert len(slots) == 4
    assert all(s["is_available"] for s in slots)

    # Book 09:00 slot
    book1 = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient["id"],
            "doctor_id": doctor["id"],
            "scheduled_start": "2026-12-21T09:00:00Z",
            "reason": "Annual cardiac checkup",
        },
        headers=doc_h,
    )
    assert book1.status_code == 201
    appt1 = book1.json()

    # Double-booking overlapping 09:15 must fail with 409 conflict
    conflict = client.post(
        "/api/v1/appointments",
        json={
            "patient_id": patient["id"],
            "doctor_id": doctor["id"],
            "scheduled_start": "2026-12-21T09:15:00Z",
        },
        headers=doc_h,
    )
    assert conflict.status_code == 409

    # Confirm, check-in, and reschedule to 10:00
    assert client.post(f"/api/v1/appointments/{appt1['id']}/confirm", headers=doc_h).json()["status"] == "confirmed"
    resched = client.post(
        f"/api/v1/appointments/{appt1['id']}/reschedule",
        json={"new_scheduled_start": "2026-12-21T10:00:00Z", "reason": "Patient requested later slot"},
        headers=doc_h,
    )
    assert resched.status_code == 200
    appt2 = resched.json()
    assert appt2["rescheduled_from_id"] == appt1["id"]

    # Waitlist entry
    wl = client.post(
        "/api/v1/appointments/waitlist",
        json={
            "patient_id": patient["id"],
            "doctor_id": doctor["id"],
            "preferred_date": "2026-12-21",
            "priority": "urgent",
        },
        headers=doc_h,
    )
    assert wl.status_code == 201
    assert len(client.get("/api/v1/appointments/waitlist", headers=doc_h).json()) == 1

    # Calendar query
    cal = client.get(f"/api/v1/appointments/calendar?doctor_id={doctor['id']}", headers=doc_h)
    assert cal.status_code == 200
    assert len(cal.json()) == 2

    # Multi-provider availability matrix and waitlist promotion
    matrix = client.get("/api/v1/appointments/availability-matrix?target_date=2026-12-21", headers=doc_h)
    assert matrix.status_code == 200
    assert len(matrix.json()) == 1
    assert matrix.json()[0]["available_slots"] == 3

    promoted = client.post(
        f"/api/v1/appointments/waitlist/{wl.json()['id']}/promote",
        json={"scheduled_start": "2026-12-21T09:30:00Z"},
        headers=doc_h,
    )
    assert promoted.status_code == 201
    assert client.get("/api/v1/appointments/waitlist", headers=doc_h).json() == []
    assert (
        client.post(
            f"/api/v1/appointments/waitlist/{wl.json()['id']}/promote",
            json={"scheduled_start": "2026-12-21T10:30:00Z"},
            headers=doc_h,
        ).status_code
        == 409
    )
