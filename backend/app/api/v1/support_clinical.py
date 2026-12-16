"""Infection control, therapeutic nutrition safety, and biomedical waste API routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.ehr import Allergy
from backend.app.models.patient import Patient
from backend.app.models.support_clinical import (
    BioMedicalWasteBatch,
    HandHygieneAudit,
    InfectionSurveillanceCase,
    TherapeuticMealOrder,
)
from backend.app.repositories.base import TenantScopedRepository

router = APIRouter(prefix="/support-clinical", tags=["infection-nutrition-waste"])


class InfectionCaseCreate(BaseModel):
    patient_id: str
    ward_id: str | None = None
    infection_category: Literal["CAUTI", "CLABSI", "VAP", "SSI", "MDRO", "OTHER"]
    pathogen: str | None = None
    isolation_precaution: Literal["standard", "contact", "droplet", "airborne", "protective"] = "contact"
    is_hospital_acquired: bool = True
    notes: str | None = None


class InfectionCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    case_number: str
    patient_id: str
    infection_category: str
    isolation_precaution: str
    is_hospital_acquired: bool
    status: str


class HandHygieneCreate(BaseModel):
    ward_id: str
    opportunities_observed: int = Field(ge=1)
    compliant_actions: int = Field(ge=0)


class MealOrderCreate(BaseModel):
    patient_id: str
    admission_id: str | None = None
    diet_type: Literal["normal", "diabetic", "renal", "cardiac_low_sodium", "dysphagia_pureed", "npo", "enteral"]
    meal_slot: Literal["breakfast", "lunch", "dinner", "snack"] = "lunch"
    target_calories_kcal: int | None = Field(default=1800, ge=0, le=5000)
    ingredients_tags: list[str] = Field(default_factory=list)
    texture_modification: str | None = None


class MealOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    patient_id: str
    diet_type: str
    meal_slot: str
    ingredients_tags: str
    status: str


class WasteBatchCreate(BaseModel):
    branch_id: str
    ward_id: str | None = None
    waste_category: Literal["yellow_infectious", "red_plastic", "white_sharps", "blue_glass"]
    weight_kg: float = Field(gt=0)
    treatment_method: Literal["autoclave", "incineration", "chemical_disinfection", "shredding"] = "autoclave"
    vendor_name: str | None = None


class WasteBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    manifest_code: str
    waste_category: str
    weight_kg: float
    treatment_method: str
    status: str


@router.post("/infection/cases", response_model=InfectionCaseResponse, status_code=status.HTTP_201_CREATED)
def report_infection_case(
    payload: InfectionCaseCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> InfectionCaseResponse:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    case = InfectionSurveillanceCase(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        case_number=f"IPC-{uuid.uuid4().hex[:8].upper()}",
        detected_at=datetime.now(timezone.utc),
        **payload.model_dump(),
    )
    db.add(case)
    db.flush()
    db.refresh(case)
    return InfectionCaseResponse.model_validate(case)


@router.post("/infection/hand-hygiene", status_code=status.HTTP_201_CREATED)
def record_hand_hygiene_audit(
    payload: HandHygieneCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("nursing:write")),
    db: Session = Depends(get_db),
) -> dict:
    if payload.compliant_actions > payload.opportunities_observed:
        raise ValidationConflictError("Compliant actions cannot exceed observed opportunities.")
    pct = round((payload.compliant_actions / payload.opportunities_observed) * 100.0, 2)
    audit = HandHygieneAudit(
        organization_id=principal.organization_id,
        ward_id=payload.ward_id,
        auditor_user_id=principal.user_id,
        opportunities_observed=payload.opportunities_observed,
        compliant_actions=payload.compliant_actions,
        compliance_percent=pct,
        audited_at=datetime.now(timezone.utc),
    )
    db.add(audit)
    db.flush()
    db.refresh(audit)
    return {"id": audit.id, "compliance_percent": pct}


@router.post("/nutrition/meals", response_model=MealOrderResponse, status_code=status.HTTP_201_CREATED)
def create_meal_order(
    payload: MealOrderCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("nursing:write")),
    db: Session = Depends(get_db),
) -> MealOrderResponse:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    allergies = db.scalars(
        select(Allergy).where(
            Allergy.organization_id == principal.organization_id,
            Allergy.patient_id == payload.patient_id,
            Allergy.is_deleted.is_(False),
            Allergy.status == "active",
        )
    ).all()
    allergy_substances = [a.substance.lower() for a in allergies]
    meal_tags = [t.strip().lower() for t in payload.ingredients_tags if t.strip()]

    for tag in meal_tags:
        for sub in allergy_substances:
            if sub in tag or tag in sub:
                raise ClinicalSafetyError(
                    f"Meal order blocked: patient has active allergy to '{sub}' matching ingredient '{tag}'."
                )

    meal = TherapeuticMealOrder(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        patient_id=payload.patient_id,
        admission_id=payload.admission_id,
        diet_type=payload.diet_type,
        meal_slot=payload.meal_slot,
        target_calories_kcal=0 if payload.diet_type == "npo" else payload.target_calories_kcal,
        ingredients_tags=",".join(meal_tags),
        texture_modification=payload.texture_modification,
        ordered_at=datetime.now(timezone.utc),
    )
    db.add(meal)
    db.flush()
    db.refresh(meal)
    return MealOrderResponse.model_validate(meal)


@router.post("/waste/batches", response_model=WasteBatchResponse, status_code=status.HTTP_201_CREATED)
def register_waste_batch(
    payload: WasteBatchCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> WasteBatchResponse:
    batch = BioMedicalWasteBatch(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        manifest_code=f"BMW-{uuid.uuid4().hex[:8].upper()}",
        collected_at=datetime.now(timezone.utc),
        **payload.model_dump(),
    )
    db.add(batch)
    db.flush()
    db.refresh(batch)
    return WasteBatchResponse.model_validate(batch)


@router.post("/waste/batches/{batch_id}/dispose", response_model=WasteBatchResponse)
def dispose_waste_batch(
    batch_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> WasteBatchResponse:
    batch = TenantScopedRepository(BioMedicalWasteBatch, db).get_by_id(batch_id, principal.organization_id)
    batch.status = "treated_disposed"
    batch.disposed_at = datetime.now(timezone.utc)
    db.flush()
    return WasteBatchResponse.model_validate(batch)


@router.get("/infection/summary")
def get_infection_surveillance_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> dict:
    cases = list(
        db.scalars(
            select(InfectionSurveillanceCase).where(
                InfectionSurveillanceCase.organization_id == principal.organization_id
            )
        ).all()
    )
    audits = list(
        db.scalars(
            select(HandHygieneAudit).where(HandHygieneAudit.organization_id == principal.organization_id)
        ).all()
    )
    by_cat: dict[str, int] = {}
    for c in cases:
        by_cat[c.infection_category] = by_cat.get(c.infection_category, 0) + 1
    avg_hh = round(sum(float(a.compliance_percent) for a in audits) / len(audits), 2) if audits else None
    return {
        "total_cases": len(cases),
        "hospital_acquired_count": sum(1 for c in cases if c.is_hospital_acquired),
        "by_category": by_cat,
        "hand_hygiene_audit_count": len(audits),
        "average_hand_hygiene_compliance_pct": avg_hh,
    }


@router.get("/waste/summary")
def get_biomedical_waste_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> dict:
    batches = list(
        db.scalars(
            select(BioMedicalWasteBatch).where(BioMedicalWasteBatch.organization_id == principal.organization_id)
        ).all()
    )
    by_category_kg: dict[str, float] = {}
    for b in batches:
        by_category_kg[b.waste_category] = round(by_category_kg.get(b.waste_category, 0.0) + float(b.weight_kg), 2)
    return {
        "total_batches": len(batches),
        "disposed_batches": sum(1 for b in batches if b.status == "treated_disposed"),
        "pending_batches": sum(1 for b in batches if b.status != "treated_disposed"),
        "total_weight_kg": round(sum(float(b.weight_kg) for b in batches), 2),
        "weight_by_category_kg": by_category_kg,
    }
