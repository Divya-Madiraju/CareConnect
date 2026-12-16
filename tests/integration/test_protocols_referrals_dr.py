"""Integration tests for Clinical Protocols, External Referrals, Capacity Surge Planning, and DR Drills."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _token_headers(client: TestClient, org_id: str, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"organization_id": org_id, "email": email, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_protocols_referrals_capacity_surge_and_disaster_recovery_workflows() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "CONT-ORG", "name": "Continuity Hospital"}).json()
    org_id = org["id"]
    for email, role, pw in (
        ("admin@cont.org", "hospital_admin", "AdminPass123!"),
        ("doc@cont.org", "doctor", "DoctorPass123!"),
        ("nurse@cont.org", "nurse", "NursePass123!"),
    ):
        reg = client.post(
            "/api/v1/auth/register",
            json={"organization_id": org_id, "email": email, "full_name": role, "password": pw, "role": role},
        )
        assert reg.status_code == 201

    admin_h = _token_headers(client, org_id, "admin@cont.org", "AdminPass123!")
    doc_h = _token_headers(client, org_id, "doc@cont.org", "DoctorPass123!")
    nurse_h = _token_headers(client, org_id, "nurse@cont.org", "NursePass123!")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "Main Campus"}, headers=admin_h).json()
    branch = client.post(
        "/api/v1/organizations/branches",
        json={"hospital_id": hosp["id"], "code": "BR1", "name": "Acute Wing"},
        headers=admin_h,
    ).json()

    patient = client.post(
        "/api/v1/patients",
        headers=doc_h,
        json={"first_name": "Arjun", "last_name": "Nair", "date_of_birth": "1972-11-05", "gender": "male", "phone": "+919845011223"},
    ).json()

    # 1. Clinical Protocol creation (doctor) and governance approval (hospital_admin)
    proto = client.post(
        "/api/v1/continuity/protocols",
        headers=doc_h,
        json={
            "protocol_code": "SEP-HOUR1",
            "title": "Adult Sepsis 1-Hour Bundle Protocol",
            "specialty": "Critical Care",
            "evidence_grade": "A",
            "steps": ["Measure lactate", "Obtain blood cultures", "Administer broad-spectrum antibiotics"],
        },
    )
    assert proto.status_code == 201
    assert proto.json()["approval_status"] == "draft"
    proto_id = proto.json()["id"]

    # Doctor lacks org:write to approve institution-wide protocol
    assert client.post(f"/api/v1/continuity/protocols/{proto_id}/approve", headers=doc_h).status_code == 403
    approved = client.post(f"/api/v1/continuity/protocols/{proto_id}/approve", headers=admin_h)
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"

    # 2. Inter-facility Referral + completion transition guard
    ref = client.post(
        "/api/v1/continuity/referrals",
        headers=doc_h,
        json={
            "patient_id": patient["id"],
            "target_facility_name": "Regional Cardiac Tertiary Center",
            "target_specialty": "Interventional Cardiology",
            "urgency": "urgent",
            "clinical_summary": "NSTEMI troponin positive; requires urgent coronary angiography.",
        },
    )
    assert ref.status_code == 201
    ref_id = ref.json()["id"]

    done_ref = client.post(
        f"/api/v1/continuity/referrals/{ref_id}/status",
        headers=doc_h,
        json={"status": "completed", "handoff_notes": "Accepted by receiving cardiology fellow."},
    )
    assert done_ref.status_code == 200
    assert client.post(
        f"/api/v1/continuity/referrals/{ref_id}/status",
        headers=doc_h,
        json={"status": "pending"},
    ).status_code == 409

    # 3. Hospital Surge Capacity Snapshot
    cap = client.post(
        "/api/v1/continuity/capacity-plans",
        headers=admin_h,
        json={
            "branch_id": branch["id"],
            "window_label": "2026-W50-Respiratory-Surge",
            "licensed_beds": 100,
            "staffed_beds": 95,
            "surge_reserve_beds": 15,
            "projected_occupancy_pct": 94.5,
            "mitigation_plan": "Open 12 surge reserve beds in West Wing",
        },
    )
    assert cap.status_code == 201
    assert cap.json()["surge_alert_level"] == "critical_surge"
    assert client.post(
        "/api/v1/continuity/capacity-plans",
        headers=nurse_h,
        json={
            "branch_id": branch["id"],
            "window_label": "Invalid-Perm",
            "licensed_beds": 50,
            "staffed_beds": 40,
            "projected_occupancy_pct": 50.0,
        },
    ).status_code == 403

    # 4. Disaster Recovery Drill RPO/RTO evaluation
    dr_pass = client.post(
        "/api/v1/continuity/dr-drills",
        headers=admin_h,
        json={
            "drill_code": "DR-DB-2026Q4",
            "scenario_type": "db_restore_test",
            "rpo_target_minutes": 15,
            "rto_target_minutes": 60,
            "achieved_rpo_minutes": 10,
            "achieved_rto_minutes": 42,
            "findings_summary": "pg_restore snapshot verified with checksum pass",
        },
    )
    assert dr_pass.status_code == 201
    assert dr_pass.json()["outcome"] == "passed"

    dr_fail = client.post(
        "/api/v1/continuity/dr-drills",
        headers=admin_h,
        json={
            "drill_code": "DR-RAN-2026Q4",
            "scenario_type": "ransomware_isolation",
            "rpo_target_minutes": 15,
            "rto_target_minutes": 30,
            "achieved_rpo_minutes": 90,
            "achieved_rto_minutes": 120,
        },
    )
    assert dr_fail.status_code == 201
    assert dr_fail.json()["outcome"] == "failed"

    refs = client.get("/api/v1/continuity/referrals?status=completed", headers=doc_h)
    assert refs.status_code == 200
    assert len(refs.json()) == 1

    csum = client.get("/api/v1/continuity/summary", headers=admin_h)
    assert csum.status_code == 200
    assert csum.json()["approved_protocols"] == 1
    assert csum.json()["critical_surge_snapshots"] == 1
    assert csum.json()["dr_pass_rate_pct"] == 50.0
