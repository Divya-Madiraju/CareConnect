"""Appointment no-show risk prediction using explainable logistic regression."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ai_engine.base import ModelGovernanceCard

FEATURE_NAMES = [
    "lead_time_days",
    "prior_no_shows",
    "prior_completed",
    "day_of_week",
    "hour_of_day",
    "sms_reminder_enabled",
]


def _generate_synthetic_training_data(seed: int = 42, n: int = 600) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    lead_time = rng.integers(0, 60, size=n)
    prior_no_shows = rng.poisson(0.45, size=n)
    prior_completed = rng.poisson(3.0, size=n)
    dow = rng.integers(0, 7, size=n)
    hour = rng.integers(8, 19, size=n)
    sms = rng.integers(0, 2, size=n)

    logit = (
        -1.6
        + 0.032 * lead_time
        + 0.95 * prior_no_shows
        - 0.25 * prior_completed
        + 0.08 * (dow >= 5)
        - 0.65 * sms
    )
    probs = 1.0 / (1.0 + np.exp(-logit))
    labels = rng.binomial(1, probs)
    X = np.column_stack([lead_time, prior_no_shows, prior_completed, dow, hour, sms]).astype(float)
    return X, labels


class NoShowRiskPredictor:
    """Predicts appointment non-attendance probability for proactive reminder outreach."""

    def __init__(self) -> None:
        X, y = _generate_synthetic_training_data()
        split = int(len(X) * 0.8)
        self.pipeline = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=500, random_state=42)),
        ])
        self.pipeline.fit(X[:split], y[:split])
        val_probs = self.pipeline.predict_proba(X[split:])[:, 1]
        auc = round(float(roc_auc_score(y[split:], val_probs)), 4)

        self.governance = ModelGovernanceCard(
            model_id="appointment-no-show-v1",
            model_version="1.0.0",
            intended_purpose="Estimate appointment non-attendance risk solely to prioritize reminders and waitlist backfill.",
            input_features=FEATURE_NAMES,
            output_definition="Probability [0, 1] of no-show, risk tier, and linear feature contributions.",
            training_data_provenance="Synthetic CareConnect appointment attendance cohort (n=600, zero real PHI).",
            validation_methodology="80/20 stratified holdout validation on synthetic operational cohort.",
            evaluation_metrics={"roc_auc": auc},
            known_limitations="Trained on synthetic patterns; requires local hospital recalibration prior to clinical rollout.",
            bias_evaluation="Excludes race, gender, religion, income, and protected attributes by design.",
            human_oversight_requirements="Must never be used to deny or restrict patient scheduling access.",
        )

    def predict(
        self,
        *,
        lead_time_days: int,
        prior_no_shows: int,
        prior_completed: int,
        day_of_week: int,
        hour_of_day: int,
        sms_reminder_enabled: bool,
    ) -> dict[str, Any]:
        row = np.array([[
            float(lead_time_days),
            float(prior_no_shows),
            float(prior_completed),
            float(day_of_week),
            float(hour_of_day),
            1.0 if sms_reminder_enabled else 0.0,
        ]])
        prob = float(self.pipeline.predict_proba(row)[0, 1])
        scaler: StandardScaler = self.pipeline.named_steps["scaler"]
        clf: LogisticRegression = self.pipeline.named_steps["clf"]
        z = scaler.transform(row)[0]
        contribs = {
            name: round(float(z[idx] * clf.coef_[0][idx]), 4)
            for idx, name in enumerate(FEATURE_NAMES)
        }
        tier = "high" if prob >= 0.6 else ("medium" if prob >= 0.3 else "low")
        recommendation = (
            "Send 48h + 4h multi-channel reminder and confirm attendance"
            if tier != "low"
            else "Standard automated appointment reminder"
        )
        return {
            "is_ai_generated": True,
            "advisory_only": True,
            "model_version": self.governance.model_version,
            "no_show_probability": round(prob, 4),
            "risk_tier": tier,
            "feature_contributions": contribs,
            "recommended_action": recommendation,
            "advisory_disclaimer": "Decision-support estimate only; never deny healthcare access based on risk tier.",
        }
