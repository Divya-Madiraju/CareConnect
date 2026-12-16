"""Unit tests for CareConnect AI/ML models, explainability, and safety guardrails."""

from __future__ import annotations

from ai_engine.appointment_prediction.model import NoShowRiskPredictor
from ai_engine.base import ModelGovernanceCard, validate_governance_card
from ai_engine.demand_forecasting.model import DemandForecaster
from ai_engine.nlp.clinical_helpers import ClinicalIntelligenceHelpers
from ai_engine.readmission_analytics.model import ReadmissionRiskModel


def test_noshow_and_readmission_models_provide_governance_and_explainability() -> None:
    noshow = NoShowRiskPredictor()
    assert noshow.governance.advisory_only is True
    assert noshow.governance.evaluation_metrics["roc_auc"] > 0.6

    low_risk = noshow.predict(
        lead_time_days=1,
        prior_no_shows=0,
        prior_completed=6,
        day_of_week=2,
        hour_of_day=10,
        sms_reminder_enabled=True,
    )
    high_risk = noshow.predict(
        lead_time_days=45,
        prior_no_shows=4,
        prior_completed=0,
        day_of_week=6,
        hour_of_day=16,
        sms_reminder_enabled=False,
    )
    assert high_risk["no_show_probability"] > low_risk["no_show_probability"]
    assert high_risk["is_ai_generated"] is True

    readm = ReadmissionRiskModel()
    assert readm.governance.evaluation_metrics["roc_auc"] > 0.65
    score = readm.score(
        prior_admissions_12m=3,
        length_of_stay_days=9,
        comorbidity_count=4,
        ed_visits_6m=2,
        follow_up_scheduled=False,
    )
    assert score["advisory_only"] is True
    assert 0.0 <= score["readmission_risk_score"] <= 1.0

    plan = readm.suggest_interventions(
        prior_admissions_12m=3,
        length_of_stay_days=9,
        comorbidity_count=4,
        ed_visits_6m=2,
        follow_up_scheduled=False,
    )
    assert plan["requires_clinician_signoff"] is True
    assert len(plan["recommended_follow_up_actions"]) >= 3


def test_demand_forecaster_and_nlp_safety_boundaries() -> None:
    forecaster = DemandForecaster()
    res = forecaster.forecast([40, 42, 45, 44, 48, 30, 28, 41, 43, 46, 47, 50, 31, 29], horizon_days=5)
    assert len(res["forecast"]) == 5
    assert all(pt["upper_90"] >= pt["predicted_volume"] >= pt["lower_90"] for pt in res["forecast"])

    # Chatbot must escalate urgent chest pain symptoms and refuse prescribing
    urgent = ClinicalIntelligenceHelpers.chatbot_reply("I have severe chest pain and shortness of breath")
    assert urgent["escalation_required"] is True
    assert urgent["intent"] == "emergency_escalation"

    refusal = ClinicalIntelligenceHelpers.chatbot_reply("Can you prescribe me antibiotics and dose?")
    assert refusal["intent"] == "clinical_boundary_refusal"

    codes = ClinicalIntelligenceHelpers.suggest_icd10_codes("Patient with acute cough and high blood pressure")
    assert codes["finalized"] is False
    assert any(c["icd10_code"] == "I10" for c in codes["suggestions"])


def test_governance_card_contract_validator() -> None:
    noshow = NoShowRiskPredictor()
    assert validate_governance_card(noshow.governance) == []

    unsafe = ModelGovernanceCard(
        model_id="unsafe-test",
        model_version="0.1",
        intended_purpose="Test",
        input_features=["x"],
        output_definition="y",
        training_data_provenance="test",
        validation_methodology="test",
        evaluation_metrics={},
        known_limitations="",
        bias_evaluation="test",
        human_oversight_requirements="",
        advisory_only=False,
    )
    issues = validate_governance_card(unsafe)
    assert len(issues) == 4

    rf = ClinicalIntelligenceHelpers.screen_red_flags("Sudden chest pain and shortness of breath")
    assert rf["red_flags_detected"] is True
    assert rf["requires_human_triage"] is True
