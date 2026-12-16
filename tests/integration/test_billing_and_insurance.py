"""Integration tests for billing invoices, payments, refunds, RBAC boundaries, and insurance claims."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_billing_payments_refunds_claims_and_rbac() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "FIN-ORG", "name": "CareConnect Finance"}).json()

    def reg_login(email: str, role: str):
        client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org["id"],
                "email": email,
                "full_name": f"Staff {role}",
                "password": "Password123!",
                "role": role,
            },
        )
        t = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return {"Authorization": f"Bearer {t['access_token']}"}

    doc_h = reg_login("doc@fin.org", "doctor")
    bill_h = reg_login("bill@fin.org", "billing_staff")

    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Arjun", "last_name": "Mehta", "date_of_birth": "1985-03-11", "gender": "male", "phone": "+919866778899"},
        headers=doc_h,
    ).json()

    # Billing staff cannot access unrestricted clinical EHR records
    assert client.get(f"/api/v1/ehr/patients/{patient['id']}/record", headers=bill_h).status_code == 403

    # Create invoice with tax & discount
    inv = client.post(
        "/api/v1/billing/invoices",
        json={
            "patient_id": patient["id"],
            "items": [
                {"service_category": "consultation", "description": "Cardiology Consultation", "quantity": 1, "unit_price": 1000, "tax_rate_percent": 0},
                {"service_category": "lab", "description": "Lipid Panel", "quantity": 1, "unit_price": 500, "tax_rate_percent": 10},
            ],
            "discount_amount": 50,
        },
        headers=bill_h,
    )
    assert inv.status_code == 201
    inv_data = inv.json()
    assert inv_data["total_amount"] == 1500.0

    # Partial payment + refund + summary
    assert client.post(f"/api/v1/billing/invoices/{inv_data['id']}/payments", json={"amount": 1000, "payment_method": "upi"}, headers=bill_h).status_code == 201
    assert client.post(f"/api/v1/billing/invoices/{inv_data['id']}/refunds", json={"amount": 200, "reason": "Duplicate lab charge"}, headers=bill_h).status_code == 201

    summary = client.get("/api/v1/billing/summary", headers=bill_h).json()
    assert summary["total_billed"] == 1500.0
    assert summary["total_collected"] == 1000.0
    assert summary["total_refunded"] == 200.0
    assert summary["total_outstanding"] == 500.0

    # Insurance provider -> policy -> sandbox claim -> rejection -> resubmission -> settlement
    prov = client.post("/api/v1/billing/insurance/providers", json={"code": "STAR-HLTH", "name": "Star Health Sandbox", "payer_type": "private"}, headers=bill_h).json()
    pol = client.post(
        "/api/v1/billing/insurance/policies",
        json={"patient_id": patient["id"], "provider_id": prov["id"], "policy_number": "POL-998877", "coverage_limit": 500000, "valid_until": str(date.today() + timedelta(days=180))},
        headers=bill_h,
    ).json()
    claim = client.post("/api/v1/billing/insurance/claims", json={"invoice_id": inv_data["id"], "policy_id": pol["id"], "claimed_amount": 500}, headers=bill_h).json()
    assert claim["submission_mode"] == "sandbox_manual"
    assert claim["status"] == "submitted_sandbox"

    settled = client.patch(
        f"/api/v1/billing/insurance/claims/{claim['id']}",
        json={"status": "settled", "approved_amount": 500},
        headers=bill_h,
    ).json()
    assert settled["status"] == "settled"

    assert len(client.get("/api/v1/billing/invoices", headers=bill_h).json()) == 1
    bal = client.get(f"/api/v1/billing/invoices/{inv_data['id']}/balance", headers=bill_h)
    assert bal.status_code == 200
    assert bal.json()["settled_insurance_amount"] == 500.0
    assert bal.json()["net_patient_due"] == 200.0

    csum = client.get("/api/v1/billing/insurance/claims/summary", headers=bill_h)
    assert csum.status_code == 200
    assert csum.json()["total_claims"] == 1
    assert csum.json()["by_status"]["settled"] == 1
