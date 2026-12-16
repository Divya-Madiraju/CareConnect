"""Integration tests for Hospital Assets, Maintenance Calibration, Vendors, Procurement, and Contracts."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _login(client: TestClient, org_id: str, email: str, pw: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"organization_id": org_id, "email": email, "password": pw})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_assets_maintenance_vendors_procurement_and_contracts_workflows() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "SUP-ORG", "name": "CareConnect Supply"}).json()
    org_id = org["id"]
    for email, role, pw in (
        ("admin@sup.org", "hospital_admin", "AdminPass123!"),
        ("doc@sup.org", "doctor", "DoctorPass123!"),
    ):
        assert client.post(
            "/api/v1/auth/register",
            json={"organization_id": org_id, "email": email, "full_name": role, "password": pw, "role": role},
        ).status_code == 201

    admin_h = _login(client, org_id, "admin@sup.org", "AdminPass123!")
    doc_h = _login(client, org_id, "doc@sup.org", "DoctorPass123!")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "Campus 1"}, headers=admin_h).json()
    branch = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "Tower B"}, headers=admin_h).json()

    # 1. Asset registration + failed calibration puts asset out_of_service
    asset = client.post(
        "/api/v1/assets-procurement/assets",
        headers=admin_h,
        json={
            "asset_tag": "BIO-VENT-09",
            "asset_name": "ICU Mechanical Ventilator",
            "asset_category": "biomedical",
            "branch_id": branch["id"],
            "serial_number": "SN-991022",
            "purchase_cost": 1250000.0,
        },
    )
    assert asset.status_code == 201
    asset_id = asset.json()["id"]

    wo = client.post(
        "/api/v1/assets-procurement/work-orders",
        headers=admin_h,
        json={"asset_id": asset_id, "work_type": "calibration", "priority": "urgent", "technician_name": "BioMed Team"},
    ).json()
    wo_done = client.post(
        f"/api/v1/assets-procurement/work-orders/{wo['id']}/complete",
        headers=admin_h,
        json={"downtime_hours": 3.5, "calibration_passed": False},
    )
    assert wo_done.status_code == 200
    assets_list = client.get("/api/v1/assets-procurement/assets", headers=admin_h).json()
    assert assets_list[0]["condition_status"] == "out_of_service"

    # 2. Vendor approval gate & PO approval before receipt
    unapproved_vendor = client.post(
        "/api/v1/assets-procurement/vendors",
        headers=admin_h,
        json={"vendor_code": "V-UNAPP", "legal_name": "Unvetted Supplies LLC", "category": "consumables", "tax_registration": "GSTIN991", "is_approved_vendor": False},
    ).json()
    assert client.post(
        "/api/v1/assets-procurement/procurement",
        headers=admin_h,
        json={"vendor_id": unapproved_vendor["id"], "branch_id": branch["id"], "item_summary": "Masks", "total_amount": 5000.0},
    ).status_code == 422

    approved_vendor = client.post(
        "/api/v1/assets-procurement/vendors",
        headers=admin_h,
        json={"vendor_code": "V-MED", "legal_name": "MedTech Biomedical Ltd", "category": "biomedical", "tax_registration": "GSTIN772", "is_approved_vendor": True},
    ).json()
    po = client.post(
        "/api/v1/assets-procurement/procurement",
        headers=admin_h,
        json={"vendor_id": approved_vendor["id"], "branch_id": branch["id"], "item_summary": "Ventilator flow sensors", "total_amount": 42000.0},
    )
    assert po.status_code == 201
    po_id = po.json()["id"]

    # Cannot mark received before approved
    assert client.post(f"/api/v1/assets-procurement/procurement/{po_id}/transition?target_status=received", headers=admin_h).status_code == 409
    assert client.post(f"/api/v1/assets-procurement/procurement/{po_id}/transition?target_status=approved", headers=admin_h).status_code == 200
    received = client.post(f"/api/v1/assets-procurement/procurement/{po_id}/transition?target_status=received", headers=admin_h)
    assert received.status_code == 200
    assert received.json()["approval_status"] == "received"

    # Doctor cannot access org:write procurement
    assert client.post(
        "/api/v1/assets-procurement/procurement",
        headers=doc_h,
        json={"vendor_id": approved_vendor["id"], "branch_id": branch["id"], "item_summary": "Denied", "total_amount": 100.0},
    ).status_code == 403

    # 3. Expiring AMC contract detection
    contract = client.post(
        "/api/v1/assets-procurement/contracts",
        headers=admin_h,
        json={
            "contract_code": "AMC-VENT-2026",
            "vendor_id": approved_vendor["id"],
            "contract_type": "amc",
            "start_date": (date.today() - timedelta(days=340)).isoformat(),
            "end_date": (date.today() + timedelta(days=15)).isoformat(),
            "annual_value": 180000.0,
            "auto_renew": True,
        },
    )
    assert contract.status_code == 201
    expiring = client.get("/api/v1/assets-procurement/contracts/expiring?within_days=30", headers=admin_h)
    assert expiring.status_code == 200
    assert len(expiring.json()) == 1

    asum = client.get("/api/v1/assets-procurement/summary", headers=admin_h)
    assert asum.status_code == 200
    assert asum.json()["out_of_service_assets"] == 1
    assert asum.json()["approved_or_received_spend"] == 42000.0
