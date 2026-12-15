"""Focused healthcare security audit: Argon2id hashes, log PHI redaction, consent, and break-glass expiry."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.core.security import hash_password
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app
from backend.app.models.auth import BreakGlassAccessGrant, User


def test_argon2_hashing_phi_log_safety_and_break_glass_expiry(caplog) -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "AUDIT-SEC", "name": "Security Audit Hosp"}).json()
    secret_pw = "UltraSecretClinicalPass99!"
    u_res = client.post(
        "/api/v1/auth/register",
        json={
            "organization_id": org["id"],
            "email": "doctor@auditsec.org",
            "full_name": "Dr. Audit",
            "password": secret_pw,
            "role": "doctor",
        },
    )
    assert u_res.status_code == 201
    # API response must never return password or hash
    assert "password" not in u_res.text
    assert "password_hash" not in u_res.text

    with manager.session_scope() as session:
        user = session.get(User, u_res.json()["id"])
        assert user is not None
        assert user.password_hash.startswith("$argon2id$")
        assert secret_pw not in user.password_hash

    tok = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org["id"], "email": "doctor@auditsec.org", "password": secret_pw},
    ).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    with caplog.at_level(logging.INFO, logger="careconnect"):
        pat = client.post(
            "/api/v1/patients",
            json={
                "first_name": "ConfidentialNameXYZ",
                "last_name": "HiddenSurnameXYZ",
                "date_of_birth": "1985-05-05",
                "gender": "female",
                "phone": "+919999888877",
            },
            headers=headers,
        ).json()

    # Structured logs must not leak patient names, phone numbers, or raw passwords
    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "ConfidentialNameXYZ" not in combined_logs
    assert "+919999888877" not in combined_logs
    assert secret_pw not in combined_logs

    # Consent revocation audit trail
    rev = client.post(
        f"/api/v1/patients/{pat['id']}/consents",
        json={"consent_type": "data_exchange", "scope": "external_fhir", "granted": False, "notes": "Patient opted out"},
        headers=headers,
    )
    assert rev.status_code == 201
    assert rev.json()["revoked_at"] is not None

    # Expired break-glass grant must not appear in active list
    bg = client.post(
        "/api/v1/auth/break-glass",
        json={"patient_id": pat["id"], "justification": "Immediate life-threatening emergency check"},
        headers=headers,
    ).json()
    with manager.session_scope() as session:
        grant = session.get(BreakGlassAccessGrant, bg["id"])
        assert grant is not None
        grant.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    admin_u = client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "admin@auditsec.org", "full_name": "Admin", "password": secret_pw, "role": "hospital_admin"},
    )
    assert admin_u.status_code == 201
    admin_tok = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org["id"], "email": "admin@auditsec.org", "password": secret_pw},
    ).json()
    active_bg = client.get("/api/v1/auth/break-glass/active", headers={"Authorization": f"Bearer {admin_tok['access_token']}"}).json()
    assert active_bg == []
    assert hash_password("x").startswith("$argon2id$")
