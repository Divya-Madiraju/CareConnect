"""End-to-end clinical journey tests spanning registration, consultation, Rx, lab, pharmacy, billing, and FHIR."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_complete_outpatient_to_billing_and_fhir_journey() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "E2E-HOSP", "name": "CareConnect E2E"}).json()

    def reg_login(email: str, role: str):
        u = client.post(
            "/api/v1/auth/register",
            json={"organization_id": org["id"], "email": email, "full_name": f"E2E {role}", "password": "Password123!", "role": role},
        ).json()
        t = client.post("/api/v1/auth/login", json={"organization_id": org["id"], "email": email, "password": "Password123!"}).json()
        return u["id"], {"Authorization": f"Bearer {t['access_token']}"}

    _, admin_h = reg_login("admin@e2e.org", "hospital_admin")
    doc_uid, doc_h = reg_login("doc@e2e.org", "doctor")
    _, pharm_h = reg_login("pharm@e2e.org", "pharmacist")
    _, lab_h = reg_login("lab@e2e.org", "lab_tech")
    _, bill_h = reg_login("bill@e2e.org", "billing_staff")

    hosp = client.post("/api/v1/organizations/hospitals", json={"code": "H1", "name": "E2E Campus"}, headers=admin_h).json()
    br = client.post("/api/v1/organizations/branches", json={"hospital_id": hosp["id"], "code": "B1", "name": "Main"}, headers=admin_h).json()
    dept = client.post("/api/v1/organizations/departments", json={"branch_id": br["id"], "code": "MED", "name": "Medicine"}, headers=admin_h).json()
    doctor = client.post(
        "/api/v1/appointments/doctors",
        json={"user_id": doc_uid, "department_id": dept["id"], "branch_id": br["id"], "full_name": "Dr. E2E", "license_number": "E2E-101", "specialization": "General Medicine"},
        headers=admin_h,
    ).json()

    # 1. Patient Registration -> Appointment -> Check-in -> Encounter
    patient = client.post(
        "/api/v1/patients",
        json={"first_name": "Sita", "last_name": "Ram", "date_of_birth": "1982-06-11", "gender": "female", "phone": "+919800112233"},
        headers=doc_h,
    ).json()
    appt = client.post(
        "/api/v1/appointments",
        json={"patient_id": patient["id"], "doctor_id": doctor["id"], "scheduled_start": "2026-12-21T10:00:00Z", "appointment_type": "walk_in", "reason": "Fever"},
        headers=doc_h,
    ).json()
    assert client.post(f"/api/v1/appointments/{appt['id']}/check-in", headers=doc_h).json()["status"] == "checked_in"

    enc = client.post(
        "/api/v1/ehr/encounters",
        json={"patient_id": patient["id"], "doctor_id": doctor["id"], "appointment_id": appt["id"], "chief_complaint": "Fever x 2d"},
        headers=doc_h,
    ).json()
    client.post(f"/api/v1/ehr/patients/{patient['id']}/vitals", json={"encounter_id": enc["id"], "temperature_c": 38.4, "heart_rate_bpm": 96}, headers=doc_h)
    client.post(f"/api/v1/ehr/notes", json={"encounter_id": enc["id"], "content": "Viral pyrexia, conservative management.", "sign_immediately": True}, headers=doc_h)

    # 2. Lab Order -> Sample -> Draft -> Release
    lab_test = client.post("/api/v1/lab/catalog", json={"test_code": "CRP", "name": "C-Reactive Protein", "category": "Immunology", "unit": "mg/L", "ref_low": 0, "ref_high": 5, "price": 400}, headers=lab_h).json()
    lab_order = client.post("/api/v1/lab/orders", json={"patient_id": patient["id"], "test_id": lab_test["id"], "encounter_id": enc["id"]}, headers=doc_h).json()
    client.post(f"/api/v1/lab/orders/{lab_order['id']}/sample", json={"specimen_type": "serum"}, headers=lab_h)
    lab_res = client.post(f"/api/v1/lab/orders/{lab_order['id']}/results", json={"value_numeric": 12.0, "value_text": "12.0 mg/L"}, headers=lab_h).json()
    client.post(f"/api/v1/lab/results/{lab_res['id']}/verify?release=true", headers=lab_h)

    # 3. Prescription -> Pharmacy Verify -> FEFO Dispense
    med = client.post("/api/v1/pharmacy/medicines", json={"sku": "PARA-650", "brand_name": "Dolo 650", "generic_name": "acetaminophen", "unit_price": 3.0}, headers=pharm_h).json()
    client.post("/api/v1/pharmacy/batches", json={"medicine_id": med["id"], "batch_number": "D-101", "supplier_name": "MicroLabs", "expiry_date": str(date.today() + timedelta(days=90)), "quantity_available": 200}, headers=pharm_h)
    rx = client.post("/api/v1/prescriptions", json={"patient_id": patient["id"], "encounter_id": enc["id"], "items": [{"medication_name": "Dolo 650", "generic_name": "acetaminophen", "dosage_display": "650mg", "frequency": "TID", "quantity": 15}]}, headers=doc_h).json()
    client.post(f"/api/v1/prescriptions/{rx['id']}/verify", headers=pharm_h)
    assert client.post("/api/v1/pharmacy/dispense", json={"prescription_id": rx["id"], "medicine_id": med["id"], "quantity": 15}, headers=pharm_h).status_code == 201

    # 4. Complete encounter -> Billing invoice & full payment -> Operational analytics & FHIR Bundle
    assert client.post(f"/api/v1/ehr/encounters/{enc['id']}/complete", json={"follow_up_instructions": "Return if fever persists"}, headers=doc_h).json()["status"] == "completed"
    inv = client.post("/api/v1/billing/invoices", json={"patient_id": patient["id"], "encounter_id": enc["id"], "items": [{"service_category": "consultation", "description": "OPD Visit", "unit_price": 500}, {"service_category": "lab", "description": "CRP", "unit_price": 400}]}, headers=bill_h).json()
    assert client.post(f"/api/v1/billing/invoices/{inv['id']}/payments", json={"amount": 900, "payment_method": "upi"}, headers=bill_h).status_code == 201

    analytics = client.get("/api/v1/analytics/operational", headers=admin_h).json()
    assert analytics["total_patients"] == 1
    assert analytics["appointment_completion_rate_percent"] == 100.0
    assert analytics["total_revenue_billed"] == 900.0

    bundle = client.get(f"/api/v1/fhir/Patient/{patient['id']}/$everything", headers=doc_h).json()
    assert bundle["resourceType"] == "Bundle"
    assert bundle["total"] >= 3
