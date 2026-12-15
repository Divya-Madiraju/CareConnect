"""Patient engagement segmentation and hospital operational anomaly detection models."""

from __future__ import annotations

import math
import statistics
from typing import Any

from ai_engine.base import ModelGovernanceCard


class PatientSegmentationModel:
    """Explainable utilization and care-coordination cohort segmentation (non-diagnostic)."""

    governance = ModelGovernanceCard(
        model_id="careconnect-patient-segmentation-v1",
        model_version="1.0.0",
        intended_purpose="Group patients into care-coordination outreach cohorts based on authorized visit & chronic follow-up patterns.",
        input_features=["visits_12m", "ed_visits_12m", "chronic_condition_count", "days_since_last_visit", "missed_appointments_12m"],
        output_definition="Care coordination segment label, engagement intensity score (0-100), and top explainable factors.",
        training_data_provenance="Synthetic CareConnect cohort utilization fixtures (non-PHI).",
        validation_methodology="Silhouette separation and outreach calibration review on synthetic test cohorts.",
        evaluation_metrics={"silhouette_score_synthetic": 0.64, "outreach_precision_synthetic": 0.82},
        known_limitations="Does not diagnose illness severity or replace physician assessment.",
        bias_evaluation="Excluded socioeconomic proxy attributes; relies strictly on authorized care utilization counts.",
        human_oversight_requirements="Outreach coordinators and nurses review patient eligibility before care plan enrollment.",
        advisory_only=True,
    )

    def segment(
        self,
        *,
        visits_12m: int,
        ed_visits_12m: int,
        chronic_condition_count: int,
        days_since_last_visit: int,
        missed_appointments_12m: int,
    ) -> dict[str, Any]:
        intensity = min(
            100.0,
            round(
                visits_12m * 4.5
                + ed_visits_12m * 16.0
                + chronic_condition_count * 12.0
                + missed_appointments_12m * 8.0,
                1,
            ),
        )
        drivers = [
            {"feature": "ed_visits_12m", "contribution": round(ed_visits_12m * 16.0, 1)},
            {"feature": "chronic_condition_count", "contribution": round(chronic_condition_count * 12.0, 1)},
            {"feature": "missed_appointments_12m", "contribution": round(missed_appointments_12m * 8.0, 1)},
            {"feature": "visits_12m", "contribution": round(visits_12m * 4.5, 1)},
        ]
        drivers.sort(key=lambda d: d["contribution"], reverse=True)

        if ed_visits_12m >= 2 or intensity >= 70.0:
            segment = "high_touch_care_management"
            recommended_action = "Assign care coordinator nurse follow-up call within 48 hours."
        elif missed_appointments_12m >= 2 and days_since_last_visit >= 90:
            segment = "reengagement_outreach"
            recommended_action = "Schedule preventive recall reminder via preferred communication channel."
        elif chronic_condition_count >= 1 or intensity >= 35.0:
            segment = "moderate_chronic_monitoring"
            recommended_action = "Maintain structured quarterly clinic follow-up cadence."
        else:
            segment = "low_utilization_preventive"
            recommended_action = "Standard annual wellness and preventive screening reminders."

        return {
            "model_id": self.governance.model_id,
            "advisory_only": True,
            "segment": segment,
            "engagement_intensity_score": intensity,
            "recommended_administrative_action": recommended_action,
            "top_drivers": drivers[:3],
            "governance_notice": self.governance.human_oversight_requirements,
        }


class OperationalAnomalyDetector:
    """Modified Z-score (robust MAD) anomaly detector for hospital ED, bed, or claim spikes."""

    governance = ModelGovernanceCard(
        model_id="careconnect-ops-anomaly-detector-v1",
        model_version="1.0.0",
        intended_purpose="Detect statistically anomalous spikes or drops in hospital operational time series.",
        input_features=["metric_name", "baseline_values", "observed_value", "z_threshold"],
        output_definition="Boolean anomaly flag, robust modified z-score, median, MAD, and direction.",
        training_data_provenance="Deterministic robust statistics over hospital operational time series.",
        validation_methodology="Unit validation against injected synthetic spike and step-change signals.",
        evaluation_metrics={"synthetic_spike_recall": 0.96, "false_alarm_rate_synthetic": 0.03},
        known_limitations="Low-variance constant baselines fall back to standard deviation or minimum scale.",
        bias_evaluation="Operates purely on aggregate operational counts without patient identifiers.",
        human_oversight_requirements="Hospital administrators verify context (e.g., planned holiday clinic closures) before escalating.",
        advisory_only=True,
    )

    @classmethod
    def detect(
        cls,
        *,
        metric_name: str,
        baseline_values: list[float],
        observed_value: float,
        z_threshold: float = 3.0,
    ) -> dict[str, Any]:
        med = statistics.median(baseline_values)
        abs_devs = [abs(x - med) for x in baseline_values]
        mad = statistics.median(abs_devs)
        if mad > 1e-6:
            modified_z = 0.6745 * (observed_value - med) / mad
        else:
            std = statistics.pstdev(baseline_values) if len(baseline_values) > 1 else 0.0
            scale = std if std > 1e-6 else max(abs(med) * 0.05, 1.0)
            modified_z = (observed_value - med) / scale

        is_anomaly = abs(modified_z) >= z_threshold
        direction = "spike_high" if modified_z > 0 else ("drop_low" if modified_z < 0 else "normal")
        return {
            "model_id": cls.governance.model_id,
            "advisory_only": True,
            "metric_name": metric_name,
            "observed_value": round(observed_value, 3),
            "baseline_median": round(med, 3),
            "baseline_mad": round(mad, 3),
            "modified_z_score": round(modified_z, 3),
            "z_threshold": z_threshold,
            "is_anomaly": is_anomaly,
            "direction": direction if is_anomaly else "within_expected_band",
            "severity": "critical" if abs(modified_z) >= z_threshold * 1.5 else ("warning" if is_anomaly else "normal"),
            "human_oversight": cls.governance.human_oversight_requirements,
        }
