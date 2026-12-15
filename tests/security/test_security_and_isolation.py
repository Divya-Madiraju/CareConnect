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
