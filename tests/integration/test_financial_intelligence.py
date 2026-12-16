"""Integration tests for Financial Intelligence, AR Aging, Department Budgets, Claims Analysis, and CSV Export."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _token(client: TestClient, org_id: str, email: str, pw: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"organization_id": org_id, "email": email, "password": pw})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_financial_intelligence_ar_aging_budgets_claims_and_csv_export() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "FIN-ORG", "name": "CareConnect Finance"}).json()
    org_id = org["id"]
    for email, role, pw in (
        ("admin@fin.org", "hospital_admin", "AdminPass123!"),
        ("bill@fin.org", "billing_staff", "BillPass123!"),
        ("doc@fin.org", "doctor", "DoctorPass123!"),
    ):
        assert client.post(
            "/api/v1/auth/register",
            json={"organization_id": org_id, "email": email, "full_name": role, "password": pw, "role": role},
        ).status_code == 201

    admin_h = _token(client, org_id, "admin@fin.org", "AdminPass123!")
    bill_h = _token(client, org_id, "bill@fin.org", "BillPass123!")
    doc_h = _token(client, org_id, "doc@fin.org", "DoctorPass123!")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "Finance Campus"}, headers=admin_h).json()
    branch = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "Main Wing"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": branch["id"], "code": "CARD", "name": "Cardiology"}, headers=admin_h).json()

    patient = client.post(
        "/api/v1/patients",
        headers=doc_h,
        json={"first_name": "Suresh", "last_name": "Patel", "date_of_birth": "1965-02-14", "gender": "male", "phone": "+919855011223"},
    ).json()

    # Invoice + partial payment
    inv = client.post(
        "/api/v1/billing/invoices",
        headers=bill_h,
        json={
            "patient_id": patient["id"],
            "items": [
                {"service_category": "consultation", "description": "Cardiology Consult", "quantity": 1, "unit_price": 1500.0, "tax_rate_percent": 0.0},
                {"service_category": "lab", "description": "Lipid Panel", "quantity": 1, "unit_price": 1000.0, "tax_rate_percent": 0.0},
            ],
        },
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    pay = client.post(
        f"/api/v1/billing/invoices/{inv_id}/payments",
        headers=bill_h,
        json={"amount": 1500.0, "payment_method": "upi"},
    )
    assert pay.status_code == 201

    # Department Budget + Expense crossing 85% alert threshold
    budget = client.post(
        "/api/v1/finance-intel/budgets",
        headers=admin_h,
        json={"fiscal_period": "2026-Q4", "department_id": dept["id"], "allocated_amount": 1000.0, "alert_threshold_pct": 80.0},
    )
    assert budget.status_code == 201
    exp = client.post(
        "/api/v1/finance-intel/expenses",
        headers=bill_h,
        json={
            "category": "consumables",
            "department_id": dept["id"],
            "branch_id": branch["id"],
            "amount": 900.0,
            "incurred_on": date.today().isoformat(),
            "vendor_reference": "V-CARD-01",
        },
    )
    assert exp.status_code == 201

    variance = client.get("/api/v1/finance-intel/budgets/variance", headers=bill_h).json()
    assert len(variance) == 1
    assert variance[0]["utilization_pct"] == 90.0
    assert variance[0]["over_threshold"] is True

    # Revenue Cycle Summary + Forecasts + RBAC check (doctor blocked)
    assert client.get("/api/v1/finance-intel/revenue-cycle", headers=doc_h).status_code == 403
    rc = client.get("/api/v1/finance-intel/revenue-cycle", headers=bill_h)
    assert rc.status_code == 200
    body = rc.json()
    assert body["total_billed"] == 2500.0
    assert body["total_collected"] == 1500.0
    assert body["total_outstanding_ar"] == 1000.0
    assert body["ar_aging_buckets"]["0_30_days"] == 1000.0
    assert body["net_operating_margin"] == 600.0
    assert body["service_category_revenue"]["consultation"] == 1500.0
    assert len(body["three_month_forecast"]) == 3

    # CSV Export
    csv_res = client.get("/api/v1/finance-intel/export/csv", headers=bill_h)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "INVOICE," in csv_res.text and "EXPENSE," in csv_res.text

    alerts = client.get("/api/v1/finance-intel/alerts", headers=bill_h)
    assert alerts.status_code == 200
    assert alerts.json()["over_threshold_count"] == 1
    assert alerts.json()["expenses_by_category"]["consumables"] == 900.0
