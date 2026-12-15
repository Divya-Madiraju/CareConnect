"""Healthcare intelligence and AI decision-support API endpoints."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ai_engine.appointment_prediction.model import NoShowRiskPredictor
from ai_engine.demand_forecasting.model import DemandForecaster
from ai_engine.nlp.clinical_helpers import ClinicalIntelligenceHelpers
from ai_engine.readmission_analytics.model import ReadmissionRiskModel
from backend.app.core.security import AuthenticatedPrincipal, get_current_principal

router = APIRouter(prefix="/ai", tags=["healthcare-intelligence"])

_noshow_model = NoShowRiskPredictor()
_readmission_model = ReadmissionRiskModel()
_demand_forecaster = DemandForecaster()


class NoShowPredictionRequest(BaseModel):
    lead_time_days: int = Field(ge=0, le=365)
    prior_no_shows: int = Field(ge=0, le=50)
    prior_completed: int = Field(ge=0, le=200)
    day_of_week: int = Field(ge=0, le=6)
    hour_of_day: int = Field(ge=0, le=23)
    sms_reminder_enabled: bool = True


class ReadmissionRiskRequest(BaseModel):
    prior_admissions_12m: int = Field(ge=0, le=50)
    length_of_stay_days: float = Field(ge=0.5, le=365)
    comorbidity_count: int = Field(ge=0, le=30)
    ed_visits_6m: int = Field(ge=0, le=50)
    follow_up_scheduled: bool = True


class DemandForecastRequest(BaseModel):
    history_counts: list[float] = Field(min_length=7, max_length=365)
    horizon_days: int = Field(default=7, ge=1, le=30)
    start_date: date | None = None


class TextPayload(BaseModel):
    text: str = Field(min_length=2, max_length=10000)


@router.get("/models")
def list_model_governance_cards(
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict]:
    return [
        _noshow_model.governance.to_dict(),
        _readmission_model.governance.to_dict(),
        _demand_forecaster.governance.to_dict(),
        ClinicalIntelligenceHelpers.summarizer_card.to_dict(),
    ]


@router.post("/no-show-risk")
def predict_no_show_risk(
    payload: NoShowPredictionRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return _noshow_model.predict(**payload.model_dump())


@router.post("/readmission-risk")
def score_readmission_risk(
    payload: ReadmissionRiskRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return _readmission_model.score(**payload.model_dump())


@router.post("/demand-forecast")
def forecast_demand(
    payload: DemandForecastRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return _demand_forecaster.forecast(
        payload.history_counts,
        horizon_days=payload.horizon_days,
        start_date=payload.start_date,
    )


@router.post("/summarize-report")
def summarize_report(
    payload: TextPayload,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return ClinicalIntelligenceHelpers.summarize_text(payload.text)


@router.post("/feedback-analyze")
def analyze_feedback(
    payload: TextPayload,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return ClinicalIntelligenceHelpers.analyze_feedback(payload.text)


@router.post("/chatbot")
def administrative_chatbot(
    payload: TextPayload,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return ClinicalIntelligenceHelpers.chatbot_reply(payload.text)


@router.post("/coding-suggest")
def suggest_icd10_codes(
    payload: TextPayload,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return ClinicalIntelligenceHelpers.suggest_icd10_codes(payload.text)
