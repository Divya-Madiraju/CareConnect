"""Integration tests for Clinical Workflow Automation, AI Draft Sign-Off, SLA Escalation, SBAR Handover, and Discharge Planning."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _login_headers(client: TestClient, org_id: str, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"organization_id": org_id, "email": email, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_clinical_workflow_ai_signoff_escalation_handover_and_discharge() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "WF-ORG", "name": "CareConnect Workflow"}).json()
    org_id = org["id"]
    users = {}
    for email, role, pw in (
        ("admin@wf.org", "hospital_admin", "AdminPass123!"),
        ("doc@wf.org", "doctor", "DoctorPass123!"),
        ("nurse@wf.org", "nurse", "NursePass123!"),
    ):
        reg = client.post(
            "/api/v1/auth/register",
            json={"organization_id": org_id, "email": email, "full_name": role, "password": pw, "role": role},
        )
        assert reg.status_code == 201
        users[role] = reg.json()["id"]

    admin_h = _login_headers(client, org_id, "admin@wf.org", "AdminPass123!")
    doc_h = _login_headers(client, org_id, "doc@wf.org", "DoctorPass123!")
    nurse_h = _login_headers(client, org_id, "nurse@wf.org", "NursePass123!")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "Main Hospital"}, headers=admin_h).json()
    branch = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "Tower A"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": branch["id"], "code": "MED", "name": "Medicine"}, headers=admin_h).json()
    doctor_prof = client.post(
        "/api/v1/appointments/doctors",
        json={"user_id": users["doctor"], "department_id": dept["id"], "branch_id": branch["id"], "full_name": "Dr. Rao", "license_number": "LIC-WF1", "specialization": "Internal Medicine"},
        headers=admin_h,
    ).json()
    ward = client.post("/api/v1/operations/wards", json={"branch_id": branch["id"], "code": "W1", "name": "Med Ward", "ward_type": "general"}, headers=admin_h).json()
    room = client.post("/api/v1/operations/rooms", json={"ward_id": ward["id"], "room_number": "101"}, headers=admin_h).json()
    bed = client.post("/api/v1/operations/beds", json={"ward_id": ward["id"], "room_id": room["id"], "bed_number": "101-A"}, headers=admin_h).json()

    patient = client.post(
        "/api/v1/patients",
        headers=doc_h,
        json={"first_name": "Meera", "last_name": "Kulkarni", "date_of_birth": "1968-09-22", "gender": "female", "phone": "+919811122334"},
    ).json()

    # 1. AI-assisted follow-up task MUST NOT complete without clinician review/sign-off
    ai_task = client.post(
        "/api/v1/workflows/tasks",
        headers=nurse_h,
        json={
            "task_type": "clinical_approval",
            "title": "Review AI discharge summary draft",
            "patient_id": patient["id"],
            "assigned_to_id": users["doctor"],
            "assigned_role": "doctor",
            "priority": "urgent",
            "sla_minutes": 30,
            "ai_assisted_draft": True,
        },
    )
    assert ai_task.status_code == 201
    task_id = ai_task.json()["id"]
    assert ai_task.json()["status"] == "awaiting_approval"

    # Nurse cannot sign off clinician-only AI draft
    assert client.post(
        f"/api/v1/workflows/tasks/{task_id}/complete",
        headers=nurse_h,
        json={"approve_signoff": True},
    ).status_code == 403

    # Completing without approve_signoff=True raises 422 ClinicalSafetyError
    assert client.post(
        f"/api/v1/workflows/tasks/{task_id}/complete",
        headers=doc_h,
        json={"approve_signoff": False},
    ).status_code == 422

    # Doctor explicit sign-off completes task
    signed = client.post(
        f"/api/v1/workflows/tasks/{task_id}/complete",
        headers=doc_h,
        json={"approve_signoff": True, "notes": "Clinician verified against EHR labs."},
    )
    assert signed.status_code == 200
    assert signed.json()["status"] == "completed"
    assert signed.json()["clinician_reviewed"] is True

    # 2. Overdue nursing task SLA escalation
    nursing_task = client.post(
        "/api/v1/workflows/tasks",
        headers=doc_h,
        json={
            "task_type": "nursing_task",
            "title": "Critical potassium recheck draw",
            "patient_id": patient["id"],
            "assigned_to_id": users["nurse"],
            "assigned_role": "nurse",
            "priority": "critical",
            "sla_minutes": 15,
        },
    ).json()
    future_ts = (datetime.now(timezone.utc) + timedelta(minutes=25)).isoformat()
    esc = client.post(f"/api/v1/workflows/tasks/escalate-overdue?reference_time={future_ts.replace('+', '%2B')}", headers=admin_h)
    assert esc.status_code == 200
    assert any(t["id"] == nursing_task["id"] and t["status"] == "escalated" and t["escalation_level"] == 1 for t in esc.json())

    # 3. SBAR Clinical Handover + recipient-only acknowledgment guard
    handover = client.post(
        "/api/v1/workflows/handovers",
        headers=doc_h,
        json={
            "patient_id": patient["id"],
            "to_user_id": users["nurse"],
            "shift_label": "Day-to-Night",
            "sbar_situation": "Post-op day 1 stabilized on ward.",
            "sbar_background": "Controlled HTN, no drug allergies.",
            "sbar_assessment": "Afebrile, vitals within target.",
            "sbar_recommendation": "Monitor urine output Q4H.",
        },
    )
    assert handover.status_code == 201
    ho_id = handover.json()["id"]

    # Sender doctor cannot acknowledge on behalf of recipient nurse
    assert client.post(f"/api/v1/workflows/handovers/{ho_id}/acknowledge", headers=doc_h).status_code == 403
    ack = client.post(f"/api/v1/workflows/handovers/{ho_id}/acknowledge", headers=nurse_h)
    assert ack.status_code == 200
    assert ack.json()["acknowledged_by_recipient"] is True

    # 4. Discharge Planning safety gate
    adm = client.post(
        "/api/v1/operations/admissions",
        headers=doc_h,
        json={
            "patient_id": patient["id"],
            "admitting_doctor_id": doctor_prof["id"],
            "ward_id": ward["id"],
            "bed_id": bed["id"],
            "admission_reason": "Inpatient monitoring",
        },
    )
    assert adm.status_code == 201
    adm_id = adm.json()["id"]

    incomplete_plan = client.post(
        "/api/v1/workflows/discharge-plans",
        headers=nurse_h,
        json={
            "admission_id": adm_id,
            "planned_discharge_date": date.today().isoformat(),
            "medications_reconciled": False,
            "follow_up_scheduled": True,
            "patient_education_completed": False,
        },
    ).json()
    assert client.post(f"/api/v1/workflows/discharge-plans/{incomplete_plan['id']}/approve", headers=doc_h).status_code == 422

    ready_plan = client.post(
        "/api/v1/workflows/discharge-plans",
        headers=nurse_h,
        json={
            "admission_id": adm_id,
            "planned_discharge_date": date.today().isoformat(),
            "medications_reconciled": True,
            "follow_up_scheduled": True,
            "patient_education_completed": True,
        },
    ).json()
    assert client.post(f"/api/v1/workflows/discharge-plans/{ready_plan['id']}/approve", headers=nurse_h).status_code == 403
    approved_plan = client.post(f"/api/v1/workflows/discharge-plans/{ready_plan['id']}/approve", headers=doc_h)
    assert approved_plan.status_code == 200
    assert approved_plan.json()["readiness_status"] == "approved"
