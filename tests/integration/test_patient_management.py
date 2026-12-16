"""Integration tests for patient registration, deduplication, contacts, consents, and export."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _setup_client_and_users():
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org1 = client.post("/api/v1/organizations", json={"code": "CC-1", "name": "CareConnect Hospital 1"}).json()
    org2 = client.post("/api/v1/organizations", json={"code": "CC-2", "name": "CareConnect Hospital 2"}).json()

    def register_and_login(org_id: str, email: str, role: str):
        client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org_id,
                "email": email,
                "full_name": f"User {role}",
                "password": "Password123!",
                "role": role,
            },
        )
        tokens = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org_id, "email": email, "password": "Password123!"},
        ).json()
        return tokens["user_id"], {"Authorization": f"Bearer {tokens['access_token']}"}

    _, doc_headers = register_and_login(org1["id"], "doc@cc1.org", "doctor")
    pat1_user_id, pat1_headers = register_and_login(org1["id"], "pat1@cc1.org", "patient")
    _, pat2_headers = register_and_login(org1["id"], "pat2@cc1.org", "patient")
    _, other_org_doc_headers = register_and_login(org2["id"], "doc@cc2.org", "doctor")

    return client, doc_headers, pat1_user_id, pat1_headers, pat2_headers, other_org_doc_headers


def test_patient_lifecycle_deduplication_and_access_controls() -> None:
    client, doc_headers, pat1_user_id, pat1_headers, pat2_headers, other_org_doc_headers = _setup_client_and_users()

    # Register patient linked to pat1_user_id
    create_res = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Aarav",
            "last_name": "Kulkarni",
            "date_of_birth": "1991-04-12",
            "gender": "male",
            "blood_group": "O+",
            "phone": "+919876543210",
            "email": "aarav@example.com",
            "user_id": pat1_user_id,
        },
        headers=doc_headers,
    )
    assert create_res.status_code == 201
    patient = create_res.json()
    assert patient["mrn"].startswith("MRN-")

    # Duplicate patient registration must be blocked unless explicitly overridden
    dup_res = client.post(
        "/api/v1/patients",
        json={
            "first_name": "Aarav",
            "last_name": "Kulkarni",
            "date_of_birth": "1991-04-12",
            "gender": "male",
            "phone": "+919876543210",
        },
        headers=doc_headers,
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["error"]["code"] == "VALIDATION_CONFLICT"

    # Add emergency contact and record patient consent
    contact_res = client.post(
        f"/api/v1/patients/{patient['id']}/contacts",
        json={
            "full_name": "Priya Kulkarni",
            "relationship_type": "spouse",
            "phone": "+919811112222",
        },
        headers=doc_headers,
    )
    assert contact_res.status_code == 201

    consent_res = client.post(
        f"/api/v1/patients/{patient['id']}/consents",
        json={"consent_type": "treatment", "scope": "outpatient_ehr", "granted": True},
        headers=pat1_headers,
    )
    assert consent_res.status_code == 201

    # Search patients
    search_res = client.get("/api/v1/patients?q=Aarav", headers=doc_headers)
    assert search_res.status_code == 200
    assert search_res.json()["meta"]["total_items"] == 1

    # Self-access allowed for pat1, denied for pat2, denied for cross-tenant doctor
    assert client.get(f"/api/v1/patients/{patient['id']}/export", headers=pat1_headers).status_code == 200
    assert client.get(f"/api/v1/patients/{patient['id']}", headers=pat2_headers).status_code == 403
    assert client.get(f"/api/v1/patients/{patient['id']}", headers=other_org_doc_headers).status_code == 403

    # Weighted fuzzy deduplication score & consent summary
    scored = client.post(
        "/api/v1/patients/duplicate-score",
        json={
            "first_name": "Arav",
            "last_name": "Kulkarni",
            "date_of_birth": "1991-04-12",
            "phone": "+919876543210",
        },
        headers=doc_headers,
    )
    assert scored.status_code == 200
    assert len(scored.json()) == 1
    assert scored.json()[0]["risk_level"] == "high"
    assert scored.json()[0]["confidence_score"] >= 0.75

    csum = client.get(f"/api/v1/patients/{patient['id']}/consents/summary", headers=pat1_headers)
    assert csum.status_code == 200
    assert csum.json()["active_count"] == 1
    assert "treatment" in csum.json()["active_consent_types"]
