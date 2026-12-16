"""Integration tests for Hospital Command Center, Transport, Housekeeping, Incident RCA, and Satisfaction."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _auth(client: TestClient, org_id: str, email: str, pw: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"organization_id": org_id, "email": email, "password": pw})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_command_center_transport_housekeeping_rca_and_satisfaction() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "CMD-ORG", "name": "CareConnect Command"}).json()
    org_id = org["id"]
    for email, role, pw in (
        ("admin@cmd.org", "hospital_admin", "AdminPass123!"),
        ("nurse@cmd.org", "nurse", "NursePass123!"),
        ("pat@cmd.org", "patient", "PatientPass123!"),
    ):
        assert client.post(
            "/api/v1/auth/register",
            json={"organization_id": org_id, "email": email, "full_name": role, "password": pw, "role": role},
        ).status_code == 201

    admin_h = _auth(client, org_id, "admin@cmd.org", "AdminPass123!")
    nurse_h = _auth(client, org_id, "nurse@cmd.org", "NursePass123!")
    pat_h = _auth(client, org_id, "pat@cmd.org", "PatientPass123!")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "Metro Campus"}, headers=admin_h).json()
    branch = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "BR1", "name": "North Wing"}, headers=admin_h).json()
    ward = client.post("/api/v1/operations/wards", json={"branch_id": branch["id"], "code": "W1", "name": "Ward 1", "ward_type": "general"}, headers=admin_h).json()
    room = client.post("/api/v1/operations/rooms", json={"ward_id": ward["id"], "room_number": "204"}, headers=admin_h).json()
    bed = client.post("/api/v1/operations/beds", json={"ward_id": ward["id"], "room_id": room["id"], "bed_number": "204-B"}, headers=admin_h).json()

    patient = client.post(
        "/api/v1/patients",
        headers=admin_h,
        json={"first_name": "Ritu", "last_name": "Sharma", "date_of_birth": "1982-06-11", "gender": "female", "phone": "+919800112233"},
    )
    # hospital_admin lacks patient:write -> use super_admin or nurse/receptionist; let's register receptionist
    assert patient.status_code == 403
    assert client.post(
        "/api/v1/auth/register",
        json={"organization_id": org_id, "email": "rec@cmd.org", "full_name": "Reception", "password": "RecPass123!", "role": "receptionist"},
    ).status_code == 201
    rec_h = _auth(client, org_id, "rec@cmd.org", "RecPass123!")
    pat_obj = client.post(
        "/api/v1/patients",
        headers=rec_h,
        json={"first_name": "Ritu", "last_name": "Sharma", "date_of_birth": "1982-06-11", "gender": "female", "phone": "+919800112233"},
    ).json()

    # 1. Command alert (amber surge)
    alert = client.post(
        "/api/v1/command-center/alerts",
        headers=admin_h,
        json={"branch_id": branch["id"], "surge_tier": "amber", "diversion_active": False, "category": "ed_surge", "summary": "ED bay utilization > 85%"},
    )
    assert alert.status_code == 201

    # 2. Transport dispatch -> completion
    tr = client.post(
        "/api/v1/command-center/transport",
        headers=nurse_h,
        json={"patient_id": pat_obj["id"], "origin_location": "Ward 204", "destination_location": "CT Suite 2", "transport_mode": "stretcher", "oxygen_required": True, "priority": "urgent"},
    )
    assert tr.status_code == 201
    tr_done = client.post(f"/api/v1/command-center/transport/{tr.json()['id']}/complete?porter_name=Porter+Ramesh", headers=nurse_h)
    assert tr_done.status_code == 200
    assert tr_done.json()["status"] == "completed"

    # 3. Housekeeping task -> admin verification
    hk = client.post(
        "/api/v1/command-center/housekeeping",
        headers=nurse_h,
        json={"branch_id": branch["id"], "bed_id": bed["id"], "location_label": "Room 204-B", "cleaning_type": "discharge_turnover"},
    )
    assert hk.status_code == 201
    assert client.post(f"/api/v1/command-center/housekeeping/{hk.json()['id']}/verify", headers=nurse_h).status_code == 403
    hk_ok = client.post(f"/api/v1/command-center/housekeeping/{hk.json()['id']}/verify", headers=admin_h)
    assert hk_ok.status_code == 200
    assert hk_ok.json()["status"] == "verified"

    # 4. Safety incident -> RCA Investigation
    inc = client.post(
        "/api/v1/enterprise/quality/incidents",
        headers=nurse_h,
        json={"category": "medication_near_miss", "severity": "moderate", "description": "Look-alike vial flagged prior to administration"},
    )
    assert inc.status_code == 201
    rca = client.post(
        "/api/v1/command-center/investigations",
        headers=admin_h,
        json={"incident_report_id": inc.json()["id"], "severity_tier": "moderate", "root_cause_summary": "Similar vial shelf placement", "corrective_actions": "Separate high-alert bins + tall-man lettering", "close_investigation": True},
    )
    assert rca.status_code == 201
    assert rca.json()["status"] == "closed"

    # 5. Patient Satisfaction Survey + live Command Summary
    survey = client.post(
        "/api/v1/command-center/surveys",
        headers=pat_h,
        json={"overall_score": 5, "communication_score": 5, "cleanliness_score": 4, "nps_score": 9, "service_category": "outpatient", "comments": "Prompt nursing care"},
    )
    assert survey.status_code == 201

    summary = client.get("/api/v1/command-center/summary", headers=admin_h)
    assert summary.status_code == 200
    data = summary.json()
    assert data["active_command_alerts"] == 1
    assert data["total_beds"] == 1
    assert data["avg_satisfaction_score"] == 5.0

    assert len(client.get("/api/v1/command-center/alerts?status=active", headers=admin_h).json()) == 1
    exp = client.get("/api/v1/command-center/experience-metrics", headers=admin_h)
    assert exp.status_code == 200
    assert exp.json()["net_promoter_score"] == 100.0
    assert exp.json()["housekeeping_verified"] == 1
