"""Clinical risk stratification, bed occupancy forecasting, and structured documentation assistant."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import Ridge
from sklearn.metrics import roc_auc_score

from ai_engine.base import ModelGovernanceCard


class ClinicalRiskStratifier:
    """Combines transparent physiological acuity rules with GradientBoosting chronic risk scoring."""

    def __init__(self) -> None:
        rng = np.random.default_rng(19)
        n = 600
        age_years = rng.integers(18, 90, size=n)
        chronic_conditions = rng.integers(0, 7, size=n)
        ed_visits_12m = rng.poisson(0.8, size=n)
        abnormal_labs_30d = rng.poisson(1.1, size=n)
        missed_followups = rng.poisson(0.5, size=n)

        logit = (
            -3.0
            + 0.025 * age_years
            + 0.35 * chronic_conditions
            + 0.45 * ed_visits_12m
            + 0.30 * abnormal_labs_30d
            + 0.25 * missed_followups
        )
        y = rng.binomial(1, 1.0 / (1.0 + np.exp(-logit)))
        X = np.column_stack([age_years, chronic_conditions, ed_visits_12m, abnormal_labs_30d, missed_followups]).astype(float)

        split = int(n * 0.8)
        self.model = GradientBoostingClassifier(n_estimators=40, max_depth=3, random_state=19)
        self.model.fit(X[:split], y[:split])
        probs = self.model.predict_proba(X[split:])[:, 1]

        self.governance = ModelGovernanceCard(
            model_id="clinical-risk-stratifier-v1",
            model_version="1.0.0",
            intended_purpose="Population care-management stratification and proactive follow-up scheduling.",
            input_features=["age_years", "chronic_conditions", "ed_visits_12m", "abnormal_labs_30d", "missed_followups"],
            output_definition="Care-coordination risk score [0, 1], physiological acuity flags, and global feature importances.",
            training_data_provenance="Synthetic CareConnect care-coordination cohort (n=600, zero real PHI).",
            validation_methodology="80/20 holdout ROC-AUC validation.",
            evaluation_metrics={"roc_auc": round(float(roc_auc_score(y[split:], probs)), 4)},
            known_limitations="Advisory tool only; must never override bedside clinical assessment or deny care.",
            bias_evaluation="Monitor age/subgroup calibration prior to local operational deployment.",
            human_oversight_requirements="Care coordinators and attending physicians review high-risk cohorts.",
        )

    def stratify(
        self,
        *,
        age_years: int,
        chronic_conditions: int,
        ed_visits_12m: int,
        abnormal_labs_30d: int,
        missed_followups: int,
        spo2_percent: float | None = None,
        systolic_bp: int | None = None,
        heart_rate_bpm: int | None = None,
    ) -> dict[str, Any]:
        row = np.array([[float(age_years), float(chronic_conditions), float(ed_visits_12m), float(abnormal_labs_30d), float(missed_followups)]])
        prob = float(self.model.predict_proba(row)[0, 1])

        acuity_flags: list[str] = []
        if spo2_percent is not None and spo2_percent < 92.0:
            acuity_flags.append("Hypoxemia (SpO2 < 92%)")
        if systolic_bp is not None and systolic_bp < 90:
            acuity_flags.append("Hypotension (SBP < 90 mmHg)")
        if heart_rate_bpm is not None and (heart_rate_bpm > 120 or heart_rate_bpm < 45):
            acuity_flags.append("Heart rate out of safe range")

        tier = "high" if (prob >= 0.6 or acuity_flags) else ("moderate" if prob >= 0.3 else "low")
        importances = dict(
            zip(
                self.governance.input_features,
                [round(float(v), 4) for v in self.model.feature_importances_],
            )
        )
        return {
            "is_ai_generated": True,
            "advisory_only": True,
            "model_version": self.governance.model_version,
            "stratification_score": round(prob, 4),
            "risk_tier": tier,
            "acuity_flags": acuity_flags,
            "feature_importances": importances,
            "advisory_disclaimer": "Advisory stratification only; clinician verification required.",
        }


class BedOccupancyForecaster:
    """Forecasts bed occupancy percentage and surge alert status against licensed capacity."""

    @staticmethod
    def forecast_occupancy(
        *,
        total_beds: int,
        occupied_history: list[int],
        horizon_days: int = 7,
    ) -> dict[str, Any]:
        if total_beds <= 0:
            raise ValueError("total_beds must be positive.")
        if len(occupied_history) < 7:
            raise ValueError("Provide at least 7 days of occupied bed counts.")

        x = np.arange(len(occupied_history), dtype=float).reshape(-1, 1)
        y = np.asarray(occupied_history, dtype=float)
        model = Ridge(alpha=1.0).fit(x, y)

        today = date.today()
        points = []
        for step in range(horizon_days):
            idx = float(len(occupied_history) + step)
            pred_occ = float(np.clip(model.predict([[idx]])[0], 0.0, float(total_beds)))
            pct = round((pred_occ / total_beds) * 100.0, 2)
            points.append({
                "date": (today + timedelta(days=step)).isoformat(),
                "predicted_occupied_beds": round(pred_occ, 1),
                "occupancy_percent": pct,
                "surge_warning": pct >= 85.0,
            })

        return {
            "is_ai_generated": True,
            "advisory_only": True,
            "total_beds": total_beds,
            "forecast": points,
        }


class ClinicalDocumentationAssistant:
    """Structures clinician-supplied inputs into an editable draft SOAP note without fabricating findings."""

    @staticmethod
    def draft_soap(
        *,
        chief_complaint: str,
        vitals_summary: str | None = None,
        clinician_observations: str | None = None,
        working_assessment: str | None = None,
    ) -> dict[str, Any]:
        subj = f"Chief complaint reported: {chief_complaint.strip()}."
        obj = f"Recorded vitals/observations: {vitals_summary or 'Pending'}. {clinician_observations or ''}".strip()
        assess = working_assessment or "Pending clinician diagnostic assessment."
        plan = "Pending clinician signature and treatment plan confirmation."
        return {
            "is_ai_generated": True,
            "draft_status": "DRAFT_REQUIRES_CLINICIAN_SIGNATURE",
            "subjective": subj,
            "objective": obj,
            "assessment": assess,
            "plan": plan,
        }
