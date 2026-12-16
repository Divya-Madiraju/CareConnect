"""Integration tests for LIMS lab workflow, critical escalation, and FEFO pharmacy dispensing."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_lab_draft_vs_released_and_pharmacy_fefo_dispensing() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "LP-ORG", "name": "CareConnect Lab & Pharma"}).json()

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

    doc_h = reg_login("doc@lp.org", "doctor")
    lab_h = reg_login("lab@lp.org", "lab_tech")
    pharm_h = reg_login("pharm@lp.org", "pharmacist")

    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Isha", "last_name": "Gupta", "date_of_birth": "1990-07-05", "gender": "female", "phone": "+919855667788"},
        headers=doc_h,
    ).json()

    # 1. Lab workflow: catalog -> order -> sample -> draft critical result -> verify/release
    test_cat = client.post(
        "/api/v1/lab/catalog",
        json={"test_code": "K-SERUM", "name": "Serum Potassium", "category": "Biochemistry", "unit": "mmol/L", "ref_low": 3.5, "ref_high": 5.1, "critical_high": 6.2, "price": 450},
        headers=lab_h,
    ).json()

    order = client.post(
        "/api/v1/lab/orders",
        json={"patient_id": patient["id"], "test_id": test_cat["id"], "priority": "stat"},
        headers=doc_h,
    ).json()
    assert client.post(f"/api/v1/lab/orders/{order['id']}/sample", json={"specimen_type": "serum"}, headers=lab_h).status_code == 201

    draft = client.post(
        f"/api/v1/lab/orders/{order['id']}/results",
        json={"value_numeric": 6.5, "value_text": "6.5 mmol/L"},
        headers=lab_h,
    ).json()
    assert draft["is_critical"] is True
    assert draft["critical_escalated"] is True
    assert draft["result_status"] == "draft"

    # Draft result MUST NOT appear in released patient reports
    assert client.get(f"/api/v1/lab/patients/{patient['id']}/reports", headers=doc_h).json() == []

    # Verify & release
    released = client.post(f"/api/v1/lab/results/{draft['id']}/verify?release=true", headers=lab_h).json()
    assert released["result_status"] == "released"
    assert len(client.get(f"/api/v1/lab/patients/{patient['id']}/reports", headers=doc_h).json()) == 1

    # 2. Pharmacy workflow: add medicine + expired & valid batches -> verify rx -> dispense FEFO
    med = client.post(
        "/api/v1/pharmacy/medicines",
        json={"sku": "MET-500", "brand_name": "Glycomet 500", "generic_name": "metformin", "unit_price": 4.5},
        headers=pharm_h,
    ).json()

    # Expired batch (must be skipped!)
    client.post(
        "/api/v1/pharmacy/batches",
        json={"medicine_id": med["id"], "batch_number": "EXP-01", "supplier_name": "MedSupply", "expiry_date": str(date.today() - timedelta(days=5)), "quantity_available": 50},
        headers=pharm_h,
    )
    # Valid batch expiring in 20 days (triggers expiry alert and selected by FEFO)
    valid_batch = client.post(
        "/api/v1/pharmacy/batches",
        json={"medicine_id": med["id"], "batch_number": "VAL-02", "supplier_name": "MedSupply", "expiry_date": str(date.today() + timedelta(days=20)), "quantity_available": 100},
        headers=pharm_h,
    ).json()
    assert len(client.get("/api/v1/pharmacy/batches/expiring?within_days=30", headers=pharm_h).json()) >= 1

    rx = client.post(
        "/api/v1/prescriptions",
        json={
            "patient_id": patient["id"],
            "items": [{"medication_name": "Glycomet 500", "generic_name": "metformin", "dosage_mg": 500, "dosage_display": "500mg", "frequency": "BID", "quantity": 30}],
        },
        headers=doc_h,
    ).json()

    # Cannot dispense unverified/untransmitted prescription
    assert client.post("/api/v1/pharmacy/dispense", json={"prescription_id": rx["id"], "medicine_id": med["id"], "quantity": 30}, headers=pharm_h).status_code == 422

    client.post(f"/api/v1/prescriptions/{rx['id']}/verify", headers=pharm_h)
    disp = client.post("/api/v1/pharmacy/dispense", json={"prescription_id": rx["id"], "medicine_id": med["id"], "quantity": 30}, headers=pharm_h)
    assert disp.status_code == 201
    assert disp.json()["batch_id"] == valid_batch["id"]
    assert disp.json()["total_amount"] == 135.0

    # Inventory summary, formulary list, low-stock threshold, and dispense return
    meds = client.get("/api/v1/pharmacy/medicines", headers=pharm_h)
    assert meds.status_code == 200
    assert len(meds.json()) == 1

    med_low = client.post(
        "/api/v1/pharmacy/medicines",
        json={"sku": "AMOX-250", "brand_name": "Amoxil", "generic_name": "amoxicillin", "reorder_level": 50, "unit_price": 8.0},
        headers=pharm_h,
    ).json()
    client.post(
        "/api/v1/pharmacy/batches",
        json={"medicine_id": med_low["id"], "batch_number": "LOW-01", "supplier_name": "MedSupply", "expiry_date": str(date.today() + timedelta(days=90)), "quantity_available": 15},
        headers=pharm_h,
    )
    low_stock = client.get("/api/v1/pharmacy/inventory/low-stock", headers=pharm_h).json()
    assert any(item["sku"] == "AMOX-250" and item["deficit"] == 35 for item in low_stock)

    summary = client.get("/api/v1/pharmacy/inventory/summary?within_days=30", headers=pharm_h).json()
    assert summary["total_skus"] == 2
    assert summary["expired_units_at_risk"] == 50
    assert summary["low_stock_sku_count"] == 1

    ret = client.post(
        f"/api/v1/pharmacy/dispenses/{disp.json()['id']}/return",
        json={"reason": "Patient regimen switched at discharge"},
        headers=pharm_h,
    )
    assert ret.status_code == 200
    assert ret.json()["is_returned"] is True
    dup_ret = client.post(
        f"/api/v1/pharmacy/dispenses/{disp.json()['id']}/return",
        json={"reason": "Duplicate return attempt"},
        headers=pharm_h,
    )
    assert dup_ret.status_code == 409
