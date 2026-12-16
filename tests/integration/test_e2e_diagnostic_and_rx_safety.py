"""End-to-end integration workflow: diagnostic imaging, critical lab escalation, and prescription safety."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_e2e_imaging_critical_lab_and_prescription_safety() -> None:
    cfg = Settings(
        app_env="test",
        test_database_url="sqlite:///:memory:",
        redis_url="",
        rate_limit_per_minute=500,
    )
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "DIAG-E2E", "name": "CareConnect Diagnostics"}).json()

    def reg_login(email: str, role: str) -> dict[str, str]:
        client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org["id"],
                "email": email,
                "full_name": f"User {role}",
                "password": "Password123!",
                "role": role,
            },
        )
        tok = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org["id"], "email": email, "password": "Password123!"},
        ).json()
        return {"Authorization": f"Bearer {tok['access_token']}"}

    doc_h = reg_login("doc@diage2e.org", "doctor")
    lab_h = reg_login("lab@diage2e.org", "lab_tech")
    rad_h = reg_login("rad@diage2e.org", "radiologist")
    pharm_h = reg_login("pharm@diage2e.org", "pharmacist")

    # Pediatric patient with recorded Penicillin allergy
    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Aarav",
            "last_name": "Patel",
            "date_of_birth": str(date.today() - timedelta(days=365 * 8)),
            "gender": "male",
            "phone": "+919877665544",
        },
        headers=doc_h,
    ).json()
    assert (
        client.post(
            f"/api/v1/ehr/patients/{patient['id']}/allergies",
            json={"substance": "Penicillin", "category": "medication", "severity": "severe", "reaction": "Urticaria"},
            headers=doc_h,
        ).status_code
        == 201
    )

    # 1. Prescription safety preview flags Reye syndrome risk for pediatric aspirin
    preview = client.post(
        "/api/v1/prescriptions/safety-preview",
        json={
            "patient_id": patient["id"],
            "items": [
                {"medication_name": "Ecosprin 75", "generic_name": "aspirin", "dosage_mg": 75, "dosage_display": "75mg", "frequency": "OD", "quantity": 10},
            ],
        },
        headers=doc_h,
    )
    assert preview.status_code == 200
    preview_data = preview.json()
    assert preview_data["is_pediatric"] is True
    assert preview_data["requires_override"] is True
    assert any(w["warning_type"] == "pediatric_caution" for w in preview_data["warnings"])

    # Prescribe safe Azithromycin -> verify -> dispense FEFO
    med = client.post(
        "/api/v1/pharmacy/medicines",
        json={"sku": "AZI-250", "brand_name": "Azee 250", "generic_name": "azithromycin", "unit_price": 18.0},
        headers=pharm_h,
    ).json()
    client.post(
        "/api/v1/pharmacy/batches",
        json={"medicine_id": med["id"], "batch_number": "AZ-101", "supplier_name": "PharmaDist", "expiry_date": str(date.today() + timedelta(days=120)), "quantity_available": 40},
        headers=pharm_h,
    )
    rx = client.post(
        "/api/v1/prescriptions",
        json={
            "patient_id": patient["id"],
            "items": [
                {"medication_name": "Azee 250", "generic_name": "azithromycin", "dosage_mg": 250, "dosage_display": "250mg", "frequency": "OD", "quantity": 5},
            ],
        },
        headers=doc_h,
    )
    assert rx.status_code == 201
    rx_id = rx.json()["id"]
    assert client.post(f"/api/v1/prescriptions/{rx_id}/verify", headers=pharm_h).status_code == 200
    disp = client.post(
        "/api/v1/pharmacy/dispense",
        json={"prescription_id": rx_id, "medicine_id": med["id"], "quantity": 5},
        headers=pharm_h,
    )
    assert disp.status_code == 201
    assert disp.json()["total_amount"] == 90.0
    inv_sum = client.get("/api/v1/pharmacy/inventory/summary", headers=pharm_h).json()
    assert inv_sum["total_skus"] == 1
    assert inv_sum["low_stock_sku_count"] == 0

    # 2. Critical lab result lifecycle (draft blocked -> verified released)
    panel = client.post(
        "/api/v1/lab/catalog",
        json={"test_code": "K-STAT", "name": "Potassium STAT", "category": "Electrolytes", "unit": "mmol/L", "ref_low": 3.5, "ref_high": 5.0, "critical_high": 6.0, "price": 300},
        headers=lab_h,
    ).json()
    lab_ord = client.post("/api/v1/lab/orders", json={"patient_id": patient["id"], "test_id": panel["id"], "priority": "stat"}, headers=doc_h).json()
    assert client.post(f"/api/v1/lab/orders/{lab_ord['id']}/sample", json={"specimen_type": "serum"}, headers=lab_h).status_code == 201
    draft_res = client.post(
        f"/api/v1/lab/orders/{lab_ord['id']}/results",
        json={"value_numeric": 6.4, "value_text": "6.4 mmol/L"},
        headers=lab_h,
    ).json()
    assert draft_res["is_critical"] is True
    assert client.get(f"/api/v1/lab/patients/{patient['id']}/reports", headers=doc_h).json() == []
    assert client.post(f"/api/v1/lab/results/{draft_res['id']}/verify?release=true", headers=lab_h).status_code == 200
    assert len(client.get(f"/api/v1/lab/patients/{patient['id']}/reports", headers=doc_h).json()) == 1

    # 3. Radiology modality -> order -> schedule -> completion transitions
    mod_res = client.post(
        "/api/v1/enterprise/radiology/modalities",
        headers=rad_h,
        json={"modality_code": "CT-DIAG-01", "name": "Diagnostic CT Scanner 1", "modality_type": "CT", "location": "Diagnostics L1"},
    )
    assert mod_res.status_code == 201
    mod = mod_res.json()
    rad_ord_res = client.post(
        "/api/v1/enterprise/radiology/orders",
        headers=doc_h,
        json={"patient_id": patient["id"], "modality": "CT", "body_part": "Chest", "clinical_indication": "Evaluate cough"},
    )
    assert rad_ord_res.status_code == 201
    rad_ord = rad_ord_res.json()
    slot_start = datetime(2027, 6, 1, 10, 0, tzinfo=timezone.utc)
    assert (
        client.post(
            "/api/v1/enterprise/radiology/schedules",
            headers=rad_h,
            json={
                "imaging_order_id": rad_ord["id"],
                "modality_id": mod["id"],
                "start_time": slot_start.isoformat(),
                "end_time": (slot_start + timedelta(minutes=20)).isoformat(),
            },
        ).status_code
        == 201
    )
    assert client.post(f"/api/v1/enterprise/radiology/orders/{rad_ord['id']}/transition", headers=rad_h, json={"target_status": "acquired"}).status_code == 200
    assert (
        client.post(
            f"/api/v1/enterprise/radiology/orders/{rad_ord['id']}/reports/verify",
            headers=rad_h,
            json={
                "findings": "Mild bilateral perihilar bronchial wall thickening.",
                "impression": "Acute bronchitis; no focal lobar consolidation.",
            },
        ).status_code
        == 200
    )
    dash = client.get("/api/v1/enterprise/radiology/analytics", headers=rad_h)
    assert dash.status_code == 200
    assert dash.json()["total_orders"] == 1
