"""API routes for Clinical Trial Administration, Research, Preventive Care & Immunization Campaigns."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.services.research_preventive_service import ResearchPreventiveService

router = APIRouter(prefix="/programs", tags=["clinical-trials-preventive-immunization"])


class ClinicalTrialCreate(BaseModel):
    study_code: str = Field(min_length=3, max_length=40)
    title: str = Field(min_length=5, max_length=240)
    phase: Literal["phase_1", "phase_2", "phase_3", "phase_4", "observational"]
    therapeutic_area: str = Field(min_length=2, max_length=120)
    sponsor_name: str = Field(min_length=2, max_length=160)
    irb_approval_number: str = Field(min_length=3, max_length=80)
    status: Literal["draft", "recruiting", "active", "completed", "suspended"] = "recruiting"
    target_enrollment: int = Field(default=50, ge=1, le=50000)
    protocol_summary: str | None = None


class ClinicalTrialResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    study_code: str
    title: str
    phase: str
    therapeutic_area: str
    sponsor_name: str
    irb_approval_number: str
    status: str
    target_enrollment: int


class TrialEnrollmentCreate(BaseModel):
    patient_id: str
    consent_signed: bool
    arm_assignment: str = Field(default="intervention", min_length=2, max_length=60)
    eligibility_notes: str | None = None


class TrialEnrollmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    study_id: str
    patient_id: str
    consent_signed: bool
    consent_signed_at: datetime | None
    arm_assignment: str
    enrollment_status: str


class PreventiveProgramCreate(BaseModel):
    program_code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=3, max_length=160)
    screening_category: Literal[
        "cancer_screening",
        "cardiovascular",
        "maternal_child",
        "metabolic",
        "immunization_drive",
    ]
    target_age_min: int = Field(default=0, ge=0, le=120)
    target_age_max: int = Field(default=120, ge=0, le=120)
    recommended_interval_days: int = Field(default=365, ge=1, le=3650)
    clinical_guidance: str | None = None


class PreventiveProgramResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    program_code: str
    name: str
    screening_category: str
    target_age_min: int
    target_age_max: int
    recommended_interval_days: int
    is_active: bool


class ImmunizationDoseCreate(BaseModel):
    program_id: str | None = None
    patient_id: str
    vaccine_name: str = Field(min_length=2, max_length=160)
    cvx_code: str = Field(min_length=1, max_length=24)
    dose_number: int = Field(default=1, ge=1, le=20)
    lot_number: str = Field(min_length=2, max_length=60)
    administration_site: str = Field(default="left_deltoid", min_length=2, max_length=60)
    next_due_date: date | None = None
    adverse_reaction_notes: str | None = None


class ImmunizationDoseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    program_id: str | None
    patient_id: str
    vaccine_name: str
    cvx_code: str
    dose_number: int
    lot_number: str
    administered_at: datetime
    next_due_date: date | None


@router.post("/trials", response_model=ClinicalTrialResponse, status_code=status.HTTP_201_CREATED)
def create_clinical_trial(
    payload: ClinicalTrialCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ClinicalTrialResponse:
    created = ResearchPreventiveService(db).create_study(principal, **payload.model_dump())
    return ClinicalTrialResponse.model_validate(created)


@router.get("/trials", response_model=list[ClinicalTrialResponse])
def list_clinical_trials(
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[ClinicalTrialResponse]:
    studies = ResearchPreventiveService(db).list_studies(principal.organization_id)
    return [ClinicalTrialResponse.model_validate(s) for s in studies]


@router.post("/trials/{study_id}/enroll", response_model=TrialEnrollmentResponse, status_code=status.HTTP_201_CREATED)
def enroll_trial_patient(
    study_id: str,
    payload: TrialEnrollmentCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> TrialEnrollmentResponse:
    enrolled = ResearchPreventiveService(db).enroll_patient(
        principal,
        study_id=study_id,
        **payload.model_dump(),
    )
    return TrialEnrollmentResponse.model_validate(enrolled)


@router.post("/preventive", response_model=PreventiveProgramResponse, status_code=status.HTTP_201_CREATED)
def create_preventive_program(
    payload: PreventiveProgramCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> PreventiveProgramResponse:
    program = ResearchPreventiveService(db).create_preventive_program(principal, **payload.model_dump())
    return PreventiveProgramResponse.model_validate(program)


@router.get("/preventive", response_model=list[PreventiveProgramResponse])
def list_preventive_programs(
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[PreventiveProgramResponse]:
    programs = ResearchPreventiveService(db).list_preventive_programs(principal.organization_id)
    return [PreventiveProgramResponse.model_validate(p) for p in programs]


@router.post("/immunizations", response_model=ImmunizationDoseResponse, status_code=status.HTTP_201_CREATED)
def record_immunization_dose(
    payload: ImmunizationDoseCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ImmunizationDoseResponse:
    dose = ResearchPreventiveService(db).administer_immunization_dose(principal, **payload.model_dump())
    return ImmunizationDoseResponse.model_validate(dose)


@router.get("/immunizations/recalls", response_model=list[ImmunizationDoseResponse])
def list_due_immunization_recalls(
    as_of: date | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[ImmunizationDoseResponse]:
    recalls = ResearchPreventiveService(db).list_due_immunization_recalls(
        principal.organization_id,
        as_of=as_of,
    )
    return [ImmunizationDoseResponse.model_validate(r) for r in recalls]


@router.get("/trials/{study_id}/progress")
def get_clinical_trial_progress(
    study_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> dict:
    return ResearchPreventiveService(db).get_trial_progress(principal.organization_id, study_id)


@router.get("/preventive/eligible/{patient_id}", response_model=list[PreventiveProgramResponse])
def get_eligible_preventive_programs(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[PreventiveProgramResponse]:
    programs = ResearchPreventiveService(db).list_eligible_preventive_programs(principal.organization_id, patient_id)
    return [PreventiveProgramResponse.model_validate(p) for p in programs]
