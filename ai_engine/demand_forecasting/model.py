"""Operational healthcare demand forecasting using regularized seasonal regression."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
from sklearn.linear_model import Ridge

from ai_engine.base import ModelGovernanceCard


class DemandForecaster:
    """Forecasts daily outpatient, lab, pharmacy, or bed occupancy demand."""

    def __init__(self) -> None:
        self.governance = ModelGovernanceCard(
            model_id="demand-forecast-v1",
            model_version="1.0.0",
            intended_purpose="Short-term hospital staffing, appointment, lab, and bed capacity planning.",
            input_features=["day_index", "sin_weekly", "cos_weekly", "is_weekend"],
            output_definition="Point forecast and 90% residual interval per forecast horizon day.",
            training_data_provenance="Historical facility utilization series supplied at inference time.",
            validation_methodology="In-sample residual standard error estimation.",
            evaluation_metrics={"default_horizon_days": 14.0},
            known_limitations="Assumes stationarity without unmodeled external public health shocks.",
            bias_evaluation="Aggregated facility counts only; no patient-level features.",
            human_oversight_requirements="Operations managers review staffing recommendations prior to roster changes.",
        )

    @staticmethod
    def _featurize(day_idx: np.ndarray, start_weekday: int) -> np.ndarray:
        weekdays = (start_weekday + day_idx) % 7
        sin_w = np.sin(2 * np.pi * weekdays / 7.0)
        cos_w = np.cos(2 * np.pi * weekdays / 7.0)
        is_weekend = (weekdays >= 5).astype(float)
        return np.column_stack([day_idx, sin_w, cos_w, is_weekend])

    def forecast(
        self,
        history_counts: list[float],
        *,
        horizon_days: int = 7,
        start_date: date | None = None,
    ) -> dict[str, Any]:
        if len(history_counts) < 7:
            raise ValueError("Provide at least 7 days of historical counts for forecasting.")

        anchor = start_date or date.today()
        hist_start = anchor - timedelta(days=len(history_counts))
        idx_hist = np.arange(len(history_counts), dtype=float)
        X_hist = self._featurize(idx_hist, hist_start.weekday())
        y_hist = np.asarray(history_counts, dtype=float)

        model = Ridge(alpha=1.0)
        model.fit(X_hist, y_hist)
        residuals = y_hist - model.predict(X_hist)
        sigma = float(np.std(residuals)) if len(residuals) > 1 else 1.0

        idx_fut = np.arange(len(history_counts), len(history_counts) + horizon_days, dtype=float)
        X_fut = self._featurize(idx_fut, hist_start.weekday())
        preds = np.maximum(0.0, model.predict(X_fut))

        series = []
        for step, val in enumerate(preds):
            day = anchor + timedelta(days=step)
            lower = max(0.0, float(val - 1.645 * sigma))
            upper = float(val + 1.645 * sigma)
            series.append({
                "date": day.isoformat(),
                "predicted_volume": round(float(val), 2),
                "lower_90": round(lower, 2),
                "upper_90": round(upper, 2),
            })

        return {
            "is_ai_generated": True,
            "advisory_only": True,
            "model_version": self.governance.model_version,
            "horizon_days": horizon_days,
            "forecast": series,
        }
