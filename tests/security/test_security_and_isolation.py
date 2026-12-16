"""Security, RBAC boundary, lockout, SQLi resistance, and tenant isolation test suite."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _init_app() -> TestClient:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    return TestClient(create_app(cfg, db_manager=manager))


def test_sqli_resistance_token_tampering_lockout_and_security_headers() -> None:
    client = _init_app()
    org1 = client.post("/api/v1/organizations", json={"code": "SEC-1", "name": "Sec Org 1"}).json()
    org2 = client.post("/api/v1/organizations", json={"code": "SEC-2", "name": "Sec Org 2"}).json()

    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org1["id"], "email": "doc@sec1.org", "full_name": "Dr Sec", "password": "Password123!", "role": "doctor"},
    )
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org2["id"], "email": "doc@sec2.org", "full_name": "Dr Sec2", "password": "Password123!", "role": "doctor"},
    )

    # 5 failed logins trigger temporary lockout
    for _ in range(5):
        bad = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org1["id"], "email": "doc@sec1.org", "password": "WrongPassword!"},
        )
        assert bad.status_code == 401
    locked = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org1["id"], "email": "doc@sec1.org", "password": "Password123!"},
    )
    assert locked.status_code == 401
    assert "locked" in locked.json()["error"]["message"].lower()

    # Login org2 doctor and test security headers, forged token rejection, and SQLi query safety
    tok2 = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org2["id"], "email": "doc@sec2.org", "password": "Password123!"},
    ).json()
    headers2 = {"Authorization": f"Bearer {tok2['access_token']}"}

    sqli_res = client.get("/api/v1/patients?q=' OR 1=1 --", headers=headers2)
    assert sqli_res.status_code == 200
    assert sqli_res.json()["items"] == []
    assert sqli_res.headers["X-Content-Type-Options"] == "nosniff"
    assert sqli_res.headers["X-Frame-Options"] == "DENY"
    assert sqli_res.headers["Cache-Control"] == "no-store"

    # Tampered JWT must fail
    tampered = tok2["access_token"][:-4] + "XXXX"
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


def test_cross_tenant_isolation_rbac_and_break_glass_audit_trail() -> None:
    client = _init_app()
    org_a = client.post("/api/v1/organizations", json={"code": "ISO-A", "name": "Isolation Org A"}).json()
    org_b = client.post("/api/v1/organizations", json={"code": "ISO-B", "name": "Isolation Org B"}).json()

    def _register_and_login(org_id: str, email: str, role: str) -> dict[str, str]:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "organization_id": org_id,
                "email": email,
                "full_name": f"{role} user",
                "password": "StrongPassword#2026!",
                "role": role,
            },
        )
        assert reg.status_code == 201
        tok = client.post(
            "/api/v1/auth/login",
            json={"organization_id": org_id, "email": email, "password": "StrongPassword#2026!"},
        ).json()
        return {"Authorization": f"Bearer {tok['access_token']}"}

    admin_a_headers = _register_and_login(org_a["id"], "admin@isoa.org", "hospital_admin")
    doc_a_headers = _register_and_login(org_a["id"], "doc@isoa.org", "doctor")
    billing_a_headers = _register_and_login(org_a["id"], "billing@isoa.org", "billing_staff")
    admin_b_headers = _register_and_login(org_b["id"], "admin@isob.org", "hospital_admin")

    pat_res = client.post(
        "/api/v1/patients",
        headers=doc_a_headers,
        json={
            "first_name": "Kavya",
            "last_name": "Nair",
            "date_of_birth": "1991-04-12",
            "gender": "female",
            "phone": "+919876501122",
        },
    )
    assert pat_res.status_code == 201
    patient_id = pat_res.json()["id"]

    # Cross-tenant isolation: Org B admin cannot read Org A's organization or patient
    assert client.get(f"/api/v1/organizations/{org_a['id']}", headers=admin_b_headers).status_code == 403
    assert client.get(f"/api/v1/patients/{patient_id}", headers=admin_b_headers).status_code == 403

    # RBAC boundaries: billing_staff lacks patient:write and break_glass:request
    assert (
        client.post(
            "/api/v1/patients",
            headers=billing_a_headers,
            json={
                "first_name": "Blocked",
                "last_name": "Write",
                "date_of_birth": "1990-01-01",
                "gender": "other",
                "phone": "+919876509999",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/break-glass",
            headers=billing_a_headers,
            json={"patient_id": patient_id, "justification": "Unauthorized role emergency test"},
        ).status_code
        == 403
    )

    # Doctor grants break-glass access, recorded in tenant-scoped audit trail & integrity chain
    bg_res = client.post(
        "/api/v1/auth/break-glass",
        headers=doc_a_headers,
        json={"patient_id": patient_id, "justification": "Acute anaphylaxis airway management in ED bay 2"},
    )
    assert bg_res.status_code == 201

    active_bg = client.get("/api/v1/auth/break-glass/active", headers=admin_a_headers)
    assert active_bg.status_code == 200
    assert any(item["patient_id"] == patient_id for item in active_bg.json())

    audit_a = client.get("/api/v1/organizations/audit-events/summary", headers=admin_a_headers)
    assert audit_a.status_code == 200
    audit_body = audit_a.json()
    assert audit_body["break_glass_count"] >= 1
    assert audit_body["integrity_chain"]["event_count"] >= 1
    assert len(audit_body["integrity_chain"]["chain_digest"]) == 64

    # Org B audit trail remains completely isolated
    audit_b = client.get("/api/v1/organizations/audit-events/summary", headers=admin_b_headers)
    assert audit_b.status_code == 200
    assert audit_b.json()["break_glass_count"] == 0
