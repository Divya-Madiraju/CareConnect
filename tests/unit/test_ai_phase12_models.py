"""Unit & integration tests for Phase 12 AI models: patient segmentation, anomaly detection, drift PSI, and resource optimizer."""

from __future__ import annotations

from fastapi.testclient import TestClient

from ai_engine.monitoring.drift import ModelDriftMonitor
from ai_engine.resource_optimizer.model import HospitalResourceOptimizer
from ai_engine.segmentation.model import OperationalAnomalyDetector, PatientSegmentationModel
from backend.app.core.config import Settings
from backend.app.db.session import DatabaseManager
from backend.app.main import create_app


def test_phase12_ai_models_unit_contracts() -> None:
    seg = PatientSegmentationModel().segment(
        visits_12m=6,
        ed_visits_12m=3,
        chronic_condition_count=2,
        days_since_last_visit=14,
        missed_appointments_12m=1,
    )
    assert seg["advisory_only"] is True
    assert seg["segment"] == "high_touch_care_management"
    assert len(seg["top_drivers"]) == 3

    anom = OperationalAnomalyDetector.detect(
        metric_name="daily_ed_arrivals",
        baseline_values=[42, 45, 41, 44, 43, 46, 42, 44],
        observed_value=89.0,
        z_threshold=3.0,
    )
    assert anom["is_anomaly"] is True
    assert anom["direction"] == "spike_high"

    drift_ok = ModelDriftMonitor.evaluate_drift(
        model_id="careconnect-noshow-v1",
        baseline_scores=[0.1, 0.25, 0.45, 0.65, 0.85] * 10,
        current_scores=[0.12, 0.24, 0.46, 0.64, 0.84] * 10,
        labeled_actuals=[0, 0, 0, 1, 1] * 10,
    )
    assert drift_ok["drift_status"] == "stable"
    assert drift_ok["brier_score"] is not None

    drift_shifted = ModelDriftMonitor.evaluate_drift(
        model_id="careconnect-noshow-v1",
        baseline_scores=[0.1, 0.15, 0.2, 0.25] * 10,
        current_scores=[0.8, 0.85, 0.9, 0.95] * 10,
    )
    assert drift_shifted["drift_status"] == "significant_drift_review_required"
    assert drift_shifted["psi"] >= 0.25

    staff = HospitalResourceOptimizer.optimize_nurse_staffing(
        general_patients=25,
        step_down_patients=9,
        icu_patients=6,
        available_nurses=9,
    )
    assert staff["required_nurses"]["total"] == 11  # ceil(25/5)+ceil(9/3)+ceil(6/2) = 5+3+3
    assert staff["staffing_gap"] == 2
    assert staff["status"] == "understaffed_activate_float_pool"


def test_phase12_ai_api_endpoints() -> None:
    cfg = Settings(app_env="test", test_database_url="sqlite:///:memory:", rate_limit_per_minute=500)
    manager = DatabaseManager(cfg)
    manager.create_all()
    client = TestClient(create_app(cfg, db_manager=manager))

    org = client.post("/api/v1/organizations", json={"code": "AI12-ORG", "name": "CareConnect AI Lab"}).json()
    client.post(
        "/api/v1/auth/register",
        json={"organization_id": org["id"], "email": "doc@ai12.org", "full_name": "Doctor AI", "password": "Password123!", "role": "doctor"},
    )
    tok = client.post(
        "/api/v1/auth/login",
        json={"organization_id": org["id"], "email": "doc@ai12.org", "password": "Password123!"},
    ).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    assert len(client.get("/api/v1/ai/models", headers=hdr).json()) >= 8

    r_seg = client.post(
        "/api/v1/ai/segmentation",
        headers=hdr,
        json={"visits_12m": 2, "ed_visits_12m": 0, "chronic_condition_count": 0, "days_since_last_visit": 120, "missed_appointments_12m": 3},
    )
    assert r_seg.status_code == 200
    assert r_seg.json()["segment"] == "reengagement_outreach"

    r_anom = client.post(
        "/api/v1/ai/anomalies",
        headers=hdr,
        json={"metric_name": "bed_occupancy_pct", "baseline_values": [70, 72, 71, 73, 69, 72], "observed_value": 97.5},
    )
    assert r_anom.status_code == 200
    assert r_anom.json()["is_anomaly"] is True

    r_drift = client.post(
        "/api/v1/ai/drift-check",
        headers=hdr,
        json={"model_id": "careconnect-readmission-v1", "baseline_scores": [0.2, 0.3, 0.5, 0.7], "current_scores": [0.21, 0.31, 0.49, 0.72]},
    )
    assert r_drift.status_code == 200

    r_res = client.post(
        "/api/v1/ai/resource-optimization",
        headers=hdr,
        json={"general_patients": 10, "step_down_patients": 3, "icu_patients": 4, "available_nurses": 6},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "adequately_staffed"

    r_rev = client.post(
        "/api/v1/ai/revenue-forecast",
        headers=hdr,
        json={"monthly_revenue_history": [100000, 105000, 110000, 114000, 118000, 122000], "horizon_months": 3},
    )
    assert r_rev.status_code == 200
    assert len(r_rev.json()["predictions"]) == 3

    r_anom_batch = client.post(
        "/api/v1/ai/anomalies/batch",
        headers=hdr,
        json=[
            {"metric_name": "lab_tat_min", "baseline_values": [30, 32, 31, 29, 33], "observed_value": 95.0},
            {"metric_name": "rad_tat_min", "baseline_values": [40, 42, 41, 39, 43], "observed_value": 41.0},
        ],
    )
    assert r_anom_batch.status_code == 200
    assert r_anom_batch.json()["anomaly_count"] == 1
    assert r_anom_batch.json()["flagged_metrics"] == ["lab_tat_min"]

    r_drift_batch = client.post(
        "/api/v1/ai/drift-check/batch",
        headers=hdr,
        json=[
            {"model_id": "m1", "baseline_scores": [0.1, 0.2, 0.15, 0.2], "current_scores": [0.85, 0.9, 0.92, 0.88]},
            {"model_id": "m2", "baseline_scores": [0.1, 0.3, 0.5, 0.7, 0.9], "current_scores": [0.11, 0.31, 0.51, 0.71, 0.89]},
        ],
    )
    assert r_drift_batch.status_code == 200
    assert r_drift_batch.json()["recalibration_alert_count"] == 1
    assert r_drift_batch.json()["flagged_models"] == ["m1"]
