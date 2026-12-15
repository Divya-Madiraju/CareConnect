"""Integration and security tests for auth, MFA, RBAC, tenant isolation, and break-glass access."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.security import compute_totp
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def _build_test_client() -> TestClient:
    cfg = Settings(
        app_env="test",
        test_database_url="sqlite:///:memory:",
        rate_limit_per_minute=500,
    )
    manager = DatabaseManager(cfg)
    # Import all models before create_all
    import backend.app.models.audit  # noqa: F401
    import backend.app.models.auth  # noqa: F401
    import backend.app.models.organization  # noqa: F401

    manager.create_all()
    app = create_app(cfg, db_manager=manager)
    return TestClient(app)


def test_full_auth_mfa_rbac_tenant_isolation_and_break_glass() -> None:
    client = _build_test_client()

    # 1. Create two independent healthcare tenant organizations
    org1 = client.post("/api/v1/organizations", json={"code": "ORG-A", "name": "Alpha Medical"}).json()
    org2 = client.post("/api/v1/organizations", json={"code": "ORG-B", "name": "Beta Health"}).json()

    # 2. Register hospital_admin, doctor, and patient in ORG-A; admin in ORG-B
    admin_res = client.post(
        "/api/v1/auth/register",
        json={
            "organization_id": org1["id"],
            "email": "admin@alpha.org",
            "full_name": "Alpha Admin",
            "password": "StrongPassword123!",
            "role": "hospital_admin",
        },
    )
    assert admin_res.status_code == 201

    doc_res = client.post(
        "/api/v1/auth/register",
        json={
            "organization_id": org1["id"],
            "email": "doctor@alpha.org",
            "full_name": "Dr. Ananya Rao",
            "password": "StrongPassword123!",
            "role": "doctor",
        },
    )
    assert doc_res.status_code == 201

    patient_res = client.post(
        "/api/v1/auth/register",
        json={
            "organization_id": org1["id"],
            "email": "patient@alpha.org",
            "full_name": "Rohan Sharma",
            "password": "StrongPassword123!",
            "role": "patient",
        },
    )
    assert patient_res.status_code == 201

    # 3. Login as admin and test MFA setup + verification + MFA-enforced login
    admin_tokens = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org1["id"], "email": "admin@alpha.org", "password": "StrongPassword123!"},
    ).json()
    admin_headers = {"Authorization": f"Bearer {admin_tokens['access_token']}"}

    mfa_setup = client.post("/api/v1/auth/mfa/setup", headers=admin_headers).json()
    totp_code = compute_totp(mfa_setup["secret"])
    assert client.post("/api/v1/auth/mfa/verify", json={"code": totp_code}, headers=admin_headers).status_code == 204

    # Login without MFA code must now fail
    no_mfa = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org1["id"], "email": "admin@alpha.org", "password": "StrongPassword123!"},
    )
    assert no_mfa.status_code == 401

    # Login with valid MFA code succeeds
    with_mfa = client.post(
        "/api/v1/auth/login",
        json={
            "organization_id": org1["id"],
            "email": "admin@alpha.org",
            "password": "StrongPassword123!",
            "mfa_code": compute_totp(mfa_setup["secret"]),
        },
    )
    assert with_mfa.status_code == 200

    # 4. Cross-tenant access must be blocked
    cross_tenant = client.get(f"/api/v1/organizations/{org2['id']}", headers=admin_headers)
    assert cross_tenant.status_code == 403
    assert cross_tenant.json()["error"]["code"] == "TENANT_ISOLATION_VIOLATION"

    # 5. Admin creates hospital -> branch -> department
    hosp = client.post(
        "/api/v1/organizations/hospitals",
        json={"code": "HOSP-1", "name": "Alpha Central Hospital", "bed_capacity": 200},
        headers=admin_headers,
    )
    assert hosp.status_code == 201

    # 6. Patient cannot create hospitals or request break-glass access (RBAC)
    pat_tokens = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org1["id"], "email": "patient@alpha.org", "password": "StrongPassword123!"},
    ).json()
    pat_headers = {"Authorization": f"Bearer {pat_tokens['access_token']}"}
    assert (
        client.post(
            "/api/v1/organizations/hospitals",
            json={"code": "HOSP-X", "name": "Unauthorized"},
            headers=pat_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/break-glass",
            json={"patient_id": "pat-1", "justification": "Testing unauthorized request"},
            headers=pat_headers,
        ).status_code
        == 403
    )

    # 7. Doctor requests emergency break-glass access -> audited & visible to admin
    doc_tokens = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org1["id"], "email": "doctor@alpha.org", "password": "StrongPassword123!"},
    ).json()
    doc_headers = {"Authorization": f"Bearer {doc_tokens['access_token']}"}
    bg = client.post(
        "/api/v1/auth/break-glass",
        json={"patient_id": "pat-emergency-1", "justification": "Acute chest pain emergency intake"},
        headers=doc_headers,
    )
    assert bg.status_code == 201

    audit_events = client.get(
        "/api/v1/organizations/audit-events/list?break_glass_only=true",
        headers=admin_headers,
    )
    assert audit_events.status_code == 200
    assert len(audit_events.json()) == 1
    assert audit_events.json()[0]["is_break_glass"] is True

    # 8. Token refresh and logout revocation
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": doc_tokens["refresh_token"]})
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["refresh_token"]
    assert client.post("/api/v1/auth/logout", json={"refresh_token": new_refresh}, headers=doc_headers).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh}).status_code == 401
