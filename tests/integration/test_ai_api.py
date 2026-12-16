"""Integration tests for CareConnect AI/ML decision-support API endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_ai_endpoints_governance_and_predictions() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "AI-ORG", "name": "CareConnect AI"}).json()
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "doc@ai.org", "full_name": "Dr. AI", "password": "Password123!", "role": "doctor"},
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org["id"], "email": "doc@ai.org", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    cards = client.get("/api/v1/ai/models", headers=headers)
    assert cards.status_code == 200
    assert len(cards.json()) >= 5
    assert any(c["model_id"] == "clinical-risk-stratifier-v1" for c in cards.json())

    noshow = client.post(
        "/api/v1/ai/no-show-risk",
        json={"lead_time_days": 20, "prior_no_shows": 2, "prior_completed": 1, "day_of_week": 1, "hour_of_day": 15, "sms_reminder_enabled": False},
        headers=headers,
    )
    assert noshow.status_code == 200
    assert noshow.json()["advisory_only"] is True

    readm = client.post(
        "/api/v1/ai/readmission-risk",
        json={"prior_admissions_12m": 2, "length_of_stay_days": 6, "comorbidity_count": 3, "ed_visits_6m": 1, "follow_up_scheduled": False},
        headers=headers,
    )
    assert readm.status_code == 200
    assert "feature_contributions" in readm.json()

    interv = client.post(
        "/api/v1/ai/readmission-interventions",
        json={"prior_admissions_12m": 2, "length_of_stay_days": 8, "comorbidity_count": 3, "ed_visits_6m": 2, "follow_up_scheduled": False},
        headers=headers,
    )
    assert interv.status_code == 200
    assert interv.json()["requires_clinician_signoff"] is True
    assert len(interv.json()["recommended_follow_up_actions"]) >= 3

    chat = client.post("/api/v1/ai/chatbot", json={"text": "What are visiting hours?"}, headers=headers)
    assert chat.status_code == 200
    assert chat.json()["intent"] == "visiting_hours"

    summary = client.post(
        "/api/v1/ai/summarize-report",
        json={"text": "Patient presented with mild fever. Vital signs stable. Plan includes oral hydration and follow-up in 3 days."},
        headers=headers,
    )
    assert summary.status_code == 200
    assert summary.json()["requires_clinician_review"] is True

    audit = client.get("/api/v1/ai/governance/audit", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["all_advisory_compliant"] is True
    assert audit.json()["total_models"] >= 9

    rf = client.post("/api/v1/ai/triage-red-flags", json={"text": "Patient reports chest pain"}, headers=headers)
    assert rf.status_code == 200
    assert rf.json()["red_flags_detected"] is True
    assert rf.json()["advisory_only"] is True
