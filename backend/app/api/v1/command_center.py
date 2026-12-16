"""API routes for Hospital Command Center, Patient Transport, Housekeeping, Incident RCA, and Satisfaction."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, get_current_principal, require_permissions
from backend.app.db.session import get_db
from backend.app.services.hospital_command_service import HospitalCommandService

router = APIRouter(prefix="/command-center", tags=["hospital-command-and-operations"])


class CommandAlertCreate(BaseModel):
    branch_id: str
    surge_tier: Literal["green", "amber", "red", "black"] = "amber"
    diversion_active: bool = False
    category: str = Field(min_length=2, max_length=48)
    summary: str = Field(min_length=5)


class CommandAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    alert_code: str
    branch_id: str
    surge_tier: str
    diversion_active: bool
    category: str
    summary: str
    status: str


class TransportCreate(BaseModel):
    patient_id: str
    origin_location: str = Field(min_length=2, max_length=120)
    destination_location: str = Field(min_length=2, max_length=120)
    transport_mode: Literal["wheelchair", "stretcher", "icu_bed"] = "wheelchair"
    oxygen_required: bool = False
    priority: Literal["routine", "urgent", "stat"] = "routine"


class TransportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    patient_id: str
    origin_location: str
    destination_location: str
    transport_mode: str
    oxygen_required: bool
    priority: str
    porter_name: str | None
    status: str


class HousekeepingCreate(BaseModel):
    branch_id: str
    bed_id: str | None = None
    location_label: str = Field(min_length=2, max_length=120)
    cleaning_type: Literal["routine", "discharge_turnover", "isolation_terminal"] = "discharge_turnover"


class HousekeepingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    branch_id: str
    bed_id: str | None
    location_label: str
    cleaning_type: str
    status: str
    verified_at: datetime | None


class InvestigationCreate(BaseModel):
    incident_report_id: str
    severity_tier: Literal["minor", "moderate", "major", "sentinel"] = "moderate"
    root_cause_summary: str = Field(min_length=5)
    corrective_actions: str = Field(min_length=5)
    close_investigation: bool = False


class InvestigationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    incident_report_id: str
    severity_tier: str
    status: str
    closed_at: datetime | None


class SatisfactionCreate(BaseModel):
    patient_id: str | None = None
    department_id: str | None = None
    overall_score: int = Field(ge=1, le=5)
    communication_score: int = Field(ge=1, le=5)
    cleanliness_score: int = Field(ge=1, le=5)
    nps_score: int = Field(ge=0, le=10)
    service_category: Literal["outpatient", "inpatient", "emergency", "telemedicine"] = "outpatient"
    comments: str | None = None


class SatisfactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    overall_score: int
    communication_score: int
    cleanliness_score: int
    nps_score: int
    service_category: str


@router.get("/summary")
def get_command_center_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> dict:
    return HospitalCommandService(db).get_command_summary(principal.organization_id)


@router.post("/alerts", response_model=CommandAlertResponse, status_code=status.HTTP_201_CREATED)
def raise_command_alert(
    payload: CommandAlertCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> CommandAlertResponse:
    alert = HospitalCommandService(db).create_command_alert(principal, **payload.model_dump())
    return CommandAlertResponse.model_validate(alert)


@router.get("/alerts", response_model=list[CommandAlertResponse])
def list_command_alerts(
    status_filter: str | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> list[CommandAlertResponse]:
    rows = HospitalCommandService(db).list_command_alerts(principal.organization_id, status_filter=status_filter)
    return [CommandAlertResponse.model_validate(r) for r in rows]


@router.get("/experience-metrics")
def get_experience_and_ancillary_metrics(
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> dict:
    return HospitalCommandService(db).get_experience_and_ancillary_metrics(principal.organization_id)


@router.post("/transport", response_model=TransportResponse, status_code=status.HTTP_201_CREATED)
def request_patient_transport(
    payload: TransportCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> TransportResponse:
    req = HospitalCommandService(db).request_transport(principal, **payload.model_dump())
    return TransportResponse.model_validate(req)


@router.post("/transport/{transport_id}/complete", response_model=TransportResponse)
def complete_patient_transport(
    transport_id: str,
    porter_name: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> TransportResponse:
    done = HospitalCommandService(db).complete_transport(principal, transport_id, porter_name=porter_name)
    return TransportResponse.model_validate(done)


@router.post("/housekeeping", response_model=HousekeepingResponse, status_code=status.HTTP_201_CREATED)
def create_housekeeping_task(
    payload: HousekeepingCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> HousekeepingResponse:
    task = HospitalCommandService(db).create_housekeeping_task(principal, **payload.model_dump())
    return HousekeepingResponse.model_validate(task)


@router.post("/housekeeping/{task_id}/verify", response_model=HousekeepingResponse)
def verify_housekeeping_task(
    task_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:write")),
    db: Session = Depends(get_db),
) -> HousekeepingResponse:
    verified = HospitalCommandService(db).verify_housekeeping_task(principal, task_id)
    return HousekeepingResponse.model_validate(verified)


@router.post("/investigations", response_model=InvestigationResponse, status_code=status.HTTP_201_CREATED)
def record_incident_investigation(
    payload: InvestigationCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> InvestigationResponse:
    rca = HospitalCommandService(db).create_incident_investigation(principal, **payload.model_dump())
    return InvestigationResponse.model_validate(rca)


@router.post("/surveys", response_model=SatisfactionResponse, status_code=status.HTTP_201_CREATED)
def submit_patient_satisfaction(
    payload: SatisfactionCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> SatisfactionResponse:
    survey = HospitalCommandService(db).submit_satisfaction_survey(principal, **payload.model_dump())
    return SatisfactionResponse.model_validate(survey)
