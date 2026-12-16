"""Specialty clinical API routes: rehab, physio, maternal/neonatal, dialysis, oncology, dental, mental health."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError
from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.patient import Patient
from backend.app.models.specialty_care import (
    BehavioralHealthAssessment,
    ChemotherapyCycle,
    DentalProcedure,
    DialysisSession,
    NeonatalDeliveryOutcome,
    ObstetricRecord,
    OncologyCase,
    PhysiotherapySession,
    RehabCarePlan,
)
from backend.app.repositories.base import TenantScopedRepository

router = APIRouter(prefix="/specialty", tags=["specialty-clinical"])


class RehabPlanCreate(BaseModel):
    patient_id: str
    diagnosis_summary: str = Field(min_length=3, max_length=255)
    baseline_mobility_score: int = Field(ge=0, le=100)
    target_mobility_score: int = Field(ge=0, le=100)
    planned_sessions: int = Field(default=12, ge=1, le=200)


class PhysioSessionCreate(BaseModel):
    rehab_plan_id: str
    patient_id: str
    modality_used: str = Field(min_length=2, max_length=120)
    achieved_mobility_score: int = Field(ge=0, le=100)
    rom_notes: str | None = None


class ObstetricCreate(BaseModel):
    patient_id: str
    gravida: int = Field(ge=1)
    para: int = Field(ge=0)
    gestational_weeks: int = Field(ge=4, le=44)
    expected_delivery_date: date
    risk_category: Literal["routine", "moderate", "high_risk"] = "routine"


class DeliveryCreate(BaseModel):
    obstetric_record_id: str
    delivery_mode: Literal["vaginal", "cesarean", "assisted"]
    birth_weight_grams: int = Field(ge=300, le=7000)
    apgar_1min: int = Field(ge=0, le=10)
    apgar_5min: int = Field(ge=0, le=10)


class DialysisCreate(BaseModel):
    patient_id: str
    modality: Literal["hemodialysis", "peritoneal"] = "hemodialysis"
    dry_weight_kg: float = Field(gt=10, le=300)
    pre_weight_kg: float = Field(gt=10, le=300)
    post_weight_kg: float = Field(gt=10, le=300)
    ultrafiltration_ml: int = Field(ge=0, le=8000)
    kt_v_achieved: float = Field(ge=0.2, le=4.0)


class OncologyCaseCreate(BaseModel):
    patient_id: str
    primary_site: str = Field(min_length=2, max_length=120)
    tnm_stage: str = Field(min_length=2, max_length=32)
    regimen_name: str = Field(min_length=2, max_length=120)
    body_surface_area_m2: float = Field(ge=0.4, le=3.5)


class ChemoCycleCreate(BaseModel):
    oncology_case_id: str
    cycle_number: int = Field(ge=1)
    planned_dose_mg: float = Field(gt=0)
    administered_dose_mg: float = Field(gt=0)
    toxicity_grade: int = Field(default=0, ge=0, le=5)


class DentalCreate(BaseModel):
    patient_id: str
    fdi_tooth_number: int = Field(ge=11, le=48)
    procedure_name: str = Field(min_length=2, max_length=160)
    tooth_surface: str | None = None
    notes: str | None = None


class MentalHealthCreate(BaseModel):
    patient_id: str
    phq9_score: int = Field(ge=0, le=27)
    gad7_score: int = Field(ge=0, le=21)
    safety_plan_active: bool = False


class RehabPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    patient_id: str
    baseline_mobility_score: int
    target_mobility_score: int
    status: str


@router.post("/rehab/plans", response_model=RehabPlanResponse, status_code=status.HTTP_201_CREATED)
def create_rehab_plan(
    payload: RehabPlanCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> RehabPlanResponse:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    plan = RehabCarePlan(organization_id=principal.organization_id, created_by=principal.user_id, **payload.model_dump())
    db.add(plan)
    db.flush()
    db.refresh(plan)
    return RehabPlanResponse.model_validate(plan)


@router.post("/rehab/physio-sessions", status_code=status.HTTP_201_CREATED)
def log_physio_session(
    payload: PhysioSessionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(RehabCarePlan, db).get_by_id(payload.rehab_plan_id, principal.organization_id)
    sess = PhysiotherapySession(
        organization_id=principal.organization_id,
        therapist_user_id=principal.user_id,
        session_at=datetime.now(timezone.utc),
        **payload.model_dump(),
    )
    db.add(sess)
    db.flush()
    db.refresh(sess)
    return {"id": sess.id, "achieved_mobility_score": sess.achieved_mobility_score}


@router.post("/maternal/obstetric", status_code=status.HTTP_201_CREATED)
def create_obstetric_record(
    payload: ObstetricCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    rec = ObstetricRecord(organization_id=principal.organization_id, created_by=principal.user_id, **payload.model_dump())
    db.add(rec)
    db.flush()
    db.refresh(rec)
    return {"id": rec.id, "gestational_weeks": rec.gestational_weeks, "risk_category": rec.risk_category}


@router.post("/maternal/delivery", status_code=status.HTTP_201_CREATED)
def record_delivery(
    payload: DeliveryCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    rec = TenantScopedRepository(ObstetricRecord, db).get_by_id(payload.obstetric_record_id, principal.organization_id)
    nicu = payload.apgar_5min < 7 or payload.birth_weight_grams < 2500
    outcome = NeonatalDeliveryOutcome(
        organization_id=principal.organization_id,
        obstetric_record_id=rec.id,
        mother_patient_id=rec.patient_id,
        delivered_at=datetime.now(timezone.utc),
        nicu_admission_required=nicu,
        **payload.model_dump(exclude={"obstetric_record_id"}),
    )
    rec.status = "delivered"
    db.add(outcome)
    db.flush()
    db.refresh(outcome)
    return {"id": outcome.id, "nicu_admission_required": outcome.nicu_admission_required}


@router.post("/dialysis/sessions", status_code=status.HTTP_201_CREATED)
def record_dialysis_session(
    payload: DialysisCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    sess = DialysisSession(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        session_at=datetime.now(timezone.utc),
        **payload.model_dump(),
    )
    db.add(sess)
    db.flush()
    db.refresh(sess)
    return {"id": sess.id, "kt_v_achieved": sess.kt_v_achieved, "adequate": sess.kt_v_achieved >= 1.2}


@router.post("/oncology/cases", status_code=status.HTTP_201_CREATED)
def create_oncology_case(
    payload: OncologyCaseCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    case = OncologyCase(organization_id=principal.organization_id, created_by=principal.user_id, **payload.model_dump())
    db.add(case)
    db.flush()
    db.refresh(case)
    return {"id": case.id, "regimen_name": case.regimen_name}


@router.post("/oncology/cycles", status_code=status.HTTP_201_CREATED)
def record_chemo_cycle(
    payload: ChemoCycleCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:prescribe")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(OncologyCase, db).get_by_id(payload.oncology_case_id, principal.organization_id)
    if payload.administered_dose_mg > payload.planned_dose_mg * 1.1:
        raise ClinicalSafetyError("Administered chemotherapy dose exceeds planned dose by >10% safety limit.")
    cycle = ChemotherapyCycle(
        organization_id=principal.organization_id,
        administered_at=datetime.now(timezone.utc),
        **payload.model_dump(),
    )
    db.add(cycle)
    db.flush()
    db.refresh(cycle)
    return {"id": cycle.id, "cycle_number": cycle.cycle_number, "toxicity_grade": cycle.toxicity_grade}


@router.post("/dental/procedures", status_code=status.HTTP_201_CREATED)
def record_dental_procedure(
    payload: DentalCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    proc = DentalProcedure(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        performed_at=datetime.now(timezone.utc),
        **payload.model_dump(),
    )
    db.add(proc)
    db.flush()
    db.refresh(proc)
    return {"id": proc.id, "fdi_tooth_number": proc.fdi_tooth_number, "procedure_name": proc.procedure_name}


@router.post("/mental-health/assessments", status_code=status.HTTP_201_CREATED)
def record_mental_health_assessment(
    payload: MentalHealthCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    s = payload.phq9_score
    severity = (
        "severe"
        if s >= 20
        else ("moderately_severe" if s >= 15 else ("moderate" if s >= 10 else ("mild" if s >= 5 else "minimal")))
    )
    assess = BehavioralHealthAssessment(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        patient_id=payload.patient_id,
        phq9_score=payload.phq9_score,
        gad7_score=payload.gad7_score,
        depression_severity=severity,
        safety_plan_active=payload.safety_plan_active,
        assessed_at=datetime.now(timezone.utc),
    )
    db.add(assess)
    db.flush()
    db.refresh(assess)
    return {"id": assess.id, "depression_severity": severity, "confidentiality_restricted": True}


@router.get("/dialysis/patients/{patient_id}/summary")
def get_patient_dialysis_summary(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> dict:
    TenantScopedRepository(Patient, db).get_by_id(patient_id, principal.organization_id)
    sessions = list(
        db.scalars(
            select(DialysisSession).where(
                DialysisSession.organization_id == principal.organization_id,
                DialysisSession.patient_id == patient_id,
            )
        ).all()
    )
    kt_vals = [float(s.kt_v_achieved) for s in sessions]
    adequate_count = sum(1 for v in kt_vals if v >= 1.2)
    return {
        "patient_id": patient_id,
        "total_sessions": len(sessions),
        "adequate_sessions": adequate_count,
        "adequacy_rate_pct": round((adequate_count / len(sessions)) * 100.0, 2) if sessions else 0.0,
        "average_kt_v": round(sum(kt_vals) / len(kt_vals), 2) if kt_vals else None,
        "average_ultrafiltration_ml": (
            round(sum(s.ultrafiltration_ml for s in sessions) / len(sessions), 2) if sessions else None
        ),
    }


@router.get("/oncology/cases/{case_id}/summary")
def get_oncology_case_summary(
    case_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> dict:
    case = TenantScopedRepository(OncologyCase, db).get_by_id(case_id, principal.organization_id)
    cycles = list(
        db.scalars(
            select(ChemotherapyCycle)
            .where(
                ChemotherapyCycle.organization_id == principal.organization_id,
                ChemotherapyCycle.oncology_case_id == case.id,
            )
            .order_by(ChemotherapyCycle.cycle_number.asc())
        ).all()
    )
    max_tox = max((c.toxicity_grade for c in cycles), default=0)
    return {
        "case_id": case.id,
        "regimen_name": case.regimen_name,
        "tnm_stage": case.tnm_stage,
        "cycles_administered": len(cycles),
        "total_administered_dose_mg": round(sum(float(c.administered_dose_mg) for c in cycles), 2),
        "max_toxicity_grade": max_tox,
        "dose_reduction_review_recommended": max_tox >= 3,
    }
