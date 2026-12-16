"""Research-oriented 30-day hospital readmission risk decision-support model."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ai_engine.base import ModelGovernanceCard

READMISSION_FEATURES = [
    "prior_admissions_12m",
    "length_of_stay_days",
    "comorbidity_count",
    "ed_visits_6m",
    "follow_up_scheduled",
]


class ReadmissionRiskModel:
    """Calibrated logistic decision-support model for post-discharge follow-up prioritization."""

    def __init__(self) -> None:
        rng = np.random.default_rng(7)
        n = 700
        prior_adm = rng.poisson(0.8, size=n)
        los = rng.integers(1, 18, size=n)
        comorb = rng.integers(0, 7, size=n)
        ed_visits = rng.poisson(0.7, size=n)
        followup = rng.integers(0, 2, size=n)

        logit = -2.2 + 0.65 * prior_adm + 0.08 * los + 0.25 * comorb + 0.45 * ed_visits - 0.55 * followup
        y = rng.binomial(1, 1.0 / (1.0 + np.exp(-logit)))
        X = np.column_stack([prior_adm, los, comorb, ed_visits, followup]).astype(float)

        split = int(n * 0.8)
        self.pipeline = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=500, random_state=7)),
        ])
        self.pipeline.fit(X[:split], y[:split])
        val_probs = self.pipeline.predict_proba(X[split:])[:, 1]

        self.governance = ModelGovernanceCard(
            model_id="readmission-risk-v1",
            model_version="1.0.0",
            intended_purpose="Research & care-coordination decision support to prioritize post-discharge follow-up.",
            input_features=READMISSION_FEATURES,
            output_definition="30-day readmission risk score [0, 1], tier, and feature attributions.",
            training_data_provenance="Synthetic inpatient cohort (n=700, zero real PHI).",
            validation_methodology="80/20 holdout evaluation with discrimination and Brier calibration score.",
            evaluation_metrics={
                "roc_auc": round(float(roc_auc_score(y[split:], val_probs)), 4),
                "brier_score": round(float(brier_score_loss(y[split:], val_probs)), 4),
            },
            known_limitations="Not clinically validated for autonomous discharge or treatment denial.",
            bias_evaluation="Demographics excluded; monitor subgroup calibration periodically in deployment.",
            human_oversight_requirements="Discharge eligibility remains strictly with the attending physician.",
        )

    def score(
        self,
        *,
        prior_admissions_12m: int,
        length_of_stay_days: float,
        comorbidity_count: int,
        ed_visits_6m: int,
        follow_up_scheduled: bool,
    ) -> dict[str, Any]:
        row = np.array([[
            float(prior_admissions_12m),
            float(length_of_stay_days),
            float(comorbidity_count),
            float(ed_visits_6m),
            1.0 if follow_up_scheduled else 0.0,
        ]])
        prob = float(self.pipeline.predict_proba(row)[0, 1])
        scaler: StandardScaler = self.pipeline.named_steps["scaler"]
        clf: LogisticRegression = self.pipeline.named_steps["clf"]
        z = scaler.transform(row)[0]
        contribs = {
            name: round(float(z[idx] * clf.coef_[0][idx]), 4)
            for idx, name in enumerate(READMISSION_FEATURES)
        }
        tier = "high" if prob >= 0.55 else ("moderate" if prob >= 0.25 else "low")
        return {
            "is_ai_generated": True,
            "advisory_only": True,
            "model_version": self.governance.model_version,
            "readmission_risk_score": round(prob, 4),
            "risk_tier": tier,
            "feature_contributions": contribs,
            "advisory_disclaimer": "Research/decision-support estimate only; must not determine discharge eligibility.",
        }

    def suggest_interventions(
        self,
        *,
        prior_admissions_12m: int,
        length_of_stay_days: float,
        comorbidity_count: int,
        ed_visits_6m: int,
        follow_up_scheduled: bool,
    ) -> dict[str, Any]:
        """Generate advisory transitional-care follow-up recommendations paired with risk drivers."""
        assessment = self.score(
            prior_admissions_12m=prior_admissions_12m,
            length_of_stay_days=length_of_stay_days,
            comorbidity_count=comorbidity_count,
            ed_visits_6m=ed_visits_6m,
            follow_up_scheduled=follow_up_scheduled,
        )
        interventions: list[str] = []
        if not follow_up_scheduled:
            interventions.append("Schedule outpatient follow-up within 7 days of discharge.")
        if prior_admissions_12m >= 2 or ed_visits_6m >= 2:
            interventions.append("Assign care-coordinator phone check-in within 48 hours.")
        if comorbidity_count >= 3:
            interventions.append("Conduct pharmacist medication reconciliation prior to discharge.")
        if length_of_stay_days >= 7.0:
            interventions.append("Provide structured discharge education & red-flag return instructions.")
        if not interventions:
            interventions.append("Standard discharge summary and routine follow-up instructions.")

        return {
            **assessment,
            "recommended_follow_up_actions": interventions,
            "requires_clinician_signoff": True,
        }
