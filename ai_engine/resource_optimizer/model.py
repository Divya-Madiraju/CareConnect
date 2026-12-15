"""Hospital staffing optimization and deterministic financial revenue forecaster."""

from __future__ import annotations

import math
import statistics
from typing import Any

from ai_engine.base import ModelGovernanceCard


class HospitalResourceOptimizer:
    """Acuity-weighted nursing allocation optimizer and weighted revenue trajectory forecaster."""

    governance = ModelGovernanceCard(
        model_id="careconnect-resource-optimizer-v1",
        model_version="1.0.0",
        intended_purpose="Recommend nurse staffing levels by ward acuity and forecast short-term hospital revenue.",
        input_features=["general_patients", "step_down_patients", "icu_patients", "available_nurses"],
        output_definition="Minimum required nurses, staffing gap, surge action, and advisory ratio breakdown.",
        training_data_provenance="Institutional clinical staffing ratio standards (ICU 1:2, Step-down 1:3, General 1:5).",
        validation_methodology="Deterministic boundary & sensitivity testing across synthetic census levels.",
        evaluation_metrics={"ratio_compliance_accuracy": 1.0},
        known_limitations="Assumes standard 1:2 ICU, 1:3 step-down, and 1:5 general ward staffing ratios unless overridden by policy.",
        bias_evaluation="Purely mathematical census-to-ratio model.",
        human_oversight_requirements="Nursing supervisor reviews float-pool assignments prior to shift lock.",
        advisory_only=True,
    )

    @classmethod
    def optimize_nurse_staffing(
        cls,
        *,
        general_patients: int,
        step_down_patients: int,
        icu_patients: int,
        available_nurses: int,
    ) -> dict[str, Any]:
        req_icu = math.ceil(icu_patients / 2.0)
        req_step = math.ceil(step_down_patients / 3.0)
        req_gen = math.ceil(general_patients / 5.0)
        total_required = req_icu + req_step + req_gen
        gap = total_required - available_nurses

        return {
            "model_id": cls.governance.model_id,
            "advisory_only": True,
            "required_nurses": {
                "icu_1_to_2": req_icu,
                "step_down_1_to_3": req_step,
                "general_1_to_5": req_gen,
                "total": total_required,
            },
            "available_nurses": available_nurses,
            "staffing_gap": gap,
            "status": "understaffed_activate_float_pool" if gap > 0 else "adequately_staffed",
            "human_oversight": cls.governance.human_oversight_requirements,
        }

    @classmethod
    def forecast_revenue_series(
        cls,
        *,
        monthly_revenue_history: list[float],
        horizon_months: int = 3,
    ) -> dict[str, Any]:
        n = len(monthly_revenue_history)
        x_vals = list(range(n))
        x_mean = statistics.mean(x_vals)
        y_mean = statistics.mean(monthly_revenue_history)
        denom = sum((x - x_mean) ** 2 for x in x_vals) or 1.0
        slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_vals, monthly_revenue_history)) / denom
        intercept = y_mean - slope * x_mean

        residuals = [y - (intercept + slope * x) for x, y in zip(x_vals, monthly_revenue_history)]
        std_err = statistics.pstdev(residuals) if len(residuals) > 1 else max(y_mean * 0.05, 1.0)

        predictions = []
        for step in range(1, horizon_months + 1):
            x_future = n - 1 + step
            point = max(0.0, intercept + slope * x_future)
            band = 1.96 * std_err * math.sqrt(1.0 + step * 0.15)
            predictions.append(
                {
                    "month_step": step,
                    "projected_revenue": round(point, 2),
                    "ci_low_95": round(max(0.0, point - band), 2),
                    "ci_high_95": round(point + band, 2),
                }
            )

        return {
            "model_id": "careconnect-revenue-forecaster-v1",
            "advisory_only": True,
            "monthly_slope": round(slope, 2),
            "predictions": predictions,
            "known_limitations": "Linear OLS trend assumes stable payer mix and no planned capacity expansion.",
        }
