"""Unit and integration tests for clinical risk stratification, bed occupancy forecasting, and live analytics."""

from __future__ import annotations

from fastapi.testclient import TestClient

import backend.app.models  # noqa: F401
from ai_engine.risk_stratification.model import (
    BedOccupancyForecaster,
    ClinicalDocumentationAssistant,
    ClinicalRiskStratifier,
)
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_risk_stratification_bed_occupancy_and_soap_draft() -> None:
    stratifier = ClinicalRiskStratifier()
    assert stratifier.governance.advisory_only is True
    assert stratifier.governance.evaluation_metrics["roc_auc"] > 0.6

    high = stratifier.stratify(
        age_years=76,
        chronic_conditions=4,
        ed_visits_12m=3,
        abnormal_labs_30d=2,
        missed_followups=1,
        spo2_percent=89.0,
    )
    assert high["risk_tier"] == "high"
    assert "Hypoxemia (SpO2 < 92%)" in high["acuity_flags"]

    occ = BedOccupancyForecaster.forecast_occupancy(
        total_beds=100,
        occupied_history=[80, 82, 84, 86, 87, 89, 91],
        horizon_days=5,
    )
    assert len(occ["forecast"]) == 5
    assert occ["forecast"][-1]["surge_warning"] is True

    draft = ClinicalDocumentationAssistant.draft_soap(chief_complaint="Persistent dry cough for 4 days")
    assert draft["draft_status"] == "DRAFT_REQUIRES_CLINICIAN_SIGNATURE"


def test_operational_analytics_and_advanced_ai_endpoints() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "ANL-ORG", "name": "CareConnect Analytics"}).json()
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "admin@anl.org", "full_name": "Admin", "password": "Password123!", "role": "hospital_admin"},
    )
    tok = client.post("/api/v1/auth/login", json={"organization_id": org["id"], "email": "admin@anl.org", "password": "Password123!"}).json()
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    metrics = client.get("/api/v1/analytics/operational", headers=headers)
    assert metrics.status_code == 200
    assert metrics.json()["organization_id"] == org["id"]

    scorecard = client.get("/api/v1/analytics/executive-scorecard", headers=headers)
    assert scorecard.status_code == 200
    assert scorecard.json()["collection_ratio_percent"] == 0.0
    assert "active_icu_stays" in scorecard.json()

    strat = client.post(
        "/api/v1/ai/risk-stratification",
        json={"age_years": 62, "chronic_conditions": 2, "ed_visits_12m": 1, "abnormal_labs_30d": 1, "missed_followups": 0},
        headers=headers,
    )
    assert strat.status_code == 200
    assert strat.json()["advisory_only"] is True

    bed_f = client.post(
        "/api/v1/ai/bed-occupancy-forecast",
        json={"total_beds": 50, "occupied_history": [30, 32, 33, 35, 34, 36, 38], "horizon_days": 4},
        headers=headers,
    )
    assert bed_f.status_code == 200
    assert len(bed_f.json()["forecast"]) == 4
