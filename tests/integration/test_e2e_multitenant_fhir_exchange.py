"""End-to-end integration test: multi-tenant isolation with HL7 FHIR R4 bundle & ABDM exchange."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_e2e_multitenant_isolation_fhir_bundle_and_abdm_exchange() -> None:
    cfg = Settings(
        app_env="test",
        test_database_url="sqlite:///:memory:",
        redis_url="",
        rate_limit_per_minute=500,
    )
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org_a = client.post("/api/v1/organizations", json={"code": "EXCH-A", "name": "Alpha Health Network"}).json()
    org_b = client.post("/api/v1/organizations", json={"code": "EXCH-B", "name": "Beta Health Network"}).json()

    def reg_login(org_id: str, email: str, role: str) -> dict[str, str]:
        client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org_id,
                "email": email,
                "full_name": f"Clinician {role}",
                "password": "Password123!",
                "role": role,
            },
        )
        tok = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org_id, "email": email, "password": "Password123!"},
        ).json()
        return {"Authorization": f"Bearer {tok['access_token']}"}

    doc_a = reg_login(org_a["id"], "doc@alpha.org", "doctor")
    lab_a = reg_login(org_a["id"], "lab@alpha.org", "lab_tech")
    doc_b = reg_login(org_b["id"], "doc@beta.org", "doctor")

    # Alpha registers patient with ABHA ID + condition + immunization + released lab DiagnosticReport
    patient_a = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Neha",
            "last_name": "Kapoor",
            "date_of_birth": "1989-12-03",
            "gender": "female",
            "phone": "+919801122334",
            "national_health_id": "22-1122-3344-5566",
        },
        headers=doc_a,
    ).json()
    assert (
        client.post(
            f"/api/v1/ehr/patients/{patient_a['id']}/conditions",
            json={"icd10_code": "E11.9", "description": "Type 2 diabetes mellitus without complications"},
            headers=doc_a,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/ehr/patients/{patient_a['id']}/immunizations",
            json={"vaccine_name": "Influenza Quad", "dose_number": 1, "administered_on": str(date.today()), "lot_number": "FL-2026"},
            headers=doc_a,
        ).status_code
        == 201
    )
    test_cat = client.post(
        "/api/v1/lab/catalog",
        json={"test_code": "HBA1C", "name": "HbA1c", "category": "Endocrinology", "unit": "%", "ref_low": 4.0, "ref_high": 5.6, "price": 550},
        headers=lab_a,
    ).json()
    lab_ord = client.post("/api/v1/lab/orders", json={"patient_id": patient_a["id"], "test_id": test_cat["id"], "priority": "routine"}, headers=doc_a).json()
    assert client.post(f"/api/v1/lab/orders/{lab_ord['id']}/sample", json={"specimen_type": "whole_blood"}, headers=lab_a).status_code == 201
    res_draft = client.post(
        f"/api/v1/lab/orders/{lab_ord['id']}/results",
        json={"value_numeric": 6.8, "value_text": "6.8 %"},
        headers=lab_a,
    ).json()
    assert client.post(f"/api/v1/lab/results/{res_draft['id']}/verify?release=true", headers=lab_a).status_code == 200

    # Export and validate FHIR R4 $everything bundle in Alpha
    bundle_res = client.get(f"/api/v1/fhir/Patient/{patient_a['id']}/$everything", headers=doc_a)
    assert bundle_res.status_code == 200
    bundle = bundle_res.json()
    resource_types = {entry["resource"]["resourceType"] for entry in bundle["entry"]}
    assert {"Patient", "Condition", "Immunization", "DiagnosticReport"}.issubset(resource_types)

    validate_res = client.post("/api/v1/fhir/Bundle/$validate", json=bundle, headers=doc_a)
    assert validate_res.status_code == 200
    assert validate_res.json()["valid"] is True

    # ABDM sandbox linking and dry-run automation in Alpha
    link_res = client.post(
        "/api/v1/fhir/abdm/sandbox/care-context-link",
        json={"patient_id": patient_a["id"], "abha_id": "22-1122-3344-5566", "care_contexts": ["DIAB-OPD-1"]},
        headers=doc_a,
    )
    assert link_res.status_code == 200
    assert link_res.json()["status"] == "linked_sandbox"

    assert (
        client.post(
            "/api/v1/automation/dry-run",
            json={"trigger_event": "appointment.booked", "recipient": "+919801122334", "subject": "Visit", "body": "HbA1c follow-up"},
            headers=doc_a,
        ).status_code
        == 200
    )

    # Cross-tenant isolation enforcement against Beta clinician
    assert client.get(f"/api/v1/fhir/Patient/{patient_a['id']}/$everything", headers=doc_b).status_code == 403
    assert (
        client.post(
            "/api/v1/fhir/abdm/sandbox/care-context-link",
            json={"patient_id": patient_a["id"], "abha_id": "22-1122-3344-5566", "care_contexts": ["HIJACK"]},
            headers=doc_b,
        ).status_code
        == 403
    )
    beta_auto = client.get("/api/v1/automation/executions/summary", headers=doc_b)
    assert beta_auto.status_code == 200
    assert beta_auto.json()["total_executions"] == 0
