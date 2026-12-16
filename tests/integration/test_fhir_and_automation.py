"""Integration tests for HL7 FHIR R4 bundle export, ABDM sandbox, and workflow automation."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_fhir_bundle_abdm_sandbox_and_workflow_automation() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "FHIR-ORG", "name": "CareConnect Exchange"}).json()
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "doc@fhir.org", "full_name": "Dr. FHIR", "password": "Password123!", "role": "doctor"},
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org["id"], "email": "doc@fhir.org", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    patient = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Priya",
            "last_name": "Sharma",
            "date_of_birth": "1992-11-05",
            "gender": "female",
            "phone": "+919812345678",
            "national_health_id": "12-3456-7890-1234",
        },
        headers=headers,
    ).json()
    client.post(
        f"/api/v1/ehr/patients/{patient['id']}/conditions",
        json={"icd10_code": "I10", "description": "Essential hypertension"},
        headers=headers,
    )

    bundle = client.get(f"/api/v1/fhir/Patient/{patient['id']}/$everything", headers=headers)
    assert bundle.status_code == 200
    bjson = bundle.json()
    assert bjson["resourceType"] == "Bundle"
    types = [e["resource"]["resourceType"] for e in bjson["entry"]]
    assert "Patient" in types
    assert "Condition" in types

    val_bundle = client.post("/api/v1/fhir/Bundle/$validate", json=bjson, headers=headers)
    assert val_bundle.status_code == 200
    assert val_bundle.json()["valid"] is True
    assert client.post("/api/v1/fhir/Bundle/$validate", json={"resourceType": "Invalid"}, headers=headers).status_code == 409

    abdm = client.post(
        "/api/v1/fhir/abdm/sandbox/consent-preview",
        json={"abha_id": "12-3456-7890-1234", "purpose": "Care Continuity"},
        headers=headers,
    ).json()
    assert abdm["mode"] == "sandbox_simulated"
    assert abdm["certified"] is False
    assert abdm["abha_format_valid"] is True

    cc_link = client.post(
        "/api/v1/fhir/abdm/sandbox/care-context-link",
        json={"patient_id": patient["id"], "abha_id": "12-3456-7890-1234", "care_contexts": ["OPD-Visit-2026"]},
        headers=headers,
    )
    assert cc_link.status_code == 200
    assert cc_link.json()["status"] == "linked_sandbox"
    assert cc_link.json()["patient_mrn"] == patient["mrn"]

    # Sensitive SMS channel redacts raw clinical details
    wf = client.post(
        "/api/v1/automation/trigger",
        json={
            "trigger_event": "appointment.booked",
            "recipient": "+919812345678",
            "subject": "Appointment",
            "body": "Secret HIV diagnosis details",
        },
        headers=headers,
    ).json()
    assert len(wf) == 1
    assert wf[0]["status"] == "executed"
    assert "HIV" not in wf[0]["details"]["delivery"]["body"]

    # Approval-gated rule waits when approved_by is omitted
    gated = client.post(
        "/api/v1/automation/trigger",
        json={
            "trigger_event": "equipment.maintenance_due",
            "recipient": "biomed@hospital.org",
            "subject": "Ventilator calibration",
            "body": "ICU Vent-04 calibration due",
        },
        headers=headers,
    ).json()
    assert gated[0]["status"] == "pending_approval"

    dry = client.post(
        "/api/v1/automation/dry-run",
        json={
            "trigger_event": "appointment.booked",
            "recipient": "+919812345678",
            "subject": "Dry Run",
            "body": "Test",
        },
        headers=headers,
    )
    assert dry.status_code == 200
    assert dry.json()[0]["phi_redacted_on_channel"] is True

    exec_sum = client.get("/api/v1/automation/executions/summary", headers=headers)
    assert exec_sum.status_code == 200
    assert exec_sum.json()["total_executions"] >= 2
