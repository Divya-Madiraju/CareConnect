"""EHR encounters, versioned clinical notes, allergies, conditions, vitals, and immunizations API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.ehr import (
    AllergyCreate,
    AllergyResponse,
    ClinicalNoteCreate,
    ClinicalNoteResponse,
    ClinicalNoteRevisionCreate,
    ConditionCreate,
    ConditionResponse,
    EncounterCompleteRequest,
    EncounterCompletenessResponse,
    EncounterCreate,
    EncounterResponse,
    ImmunizationCreate,
    ImmunizationResponse,
    LongitudinalRecordResponse,
    News2Response,
    VitalSignCreate,
    VitalSignResponse,
)
from backend.app.services.ehr_service import EhrService

router = APIRouter(prefix="/ehr", tags=["ehr"])


@router.post("/encounters", response_model=EncounterResponse, status_code=status.HTTP_201_CREATED)
def start_encounter(
    payload: EncounterCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> EncounterResponse:
    return EncounterResponse.model_validate(EhrService(db).start_encounter(principal, payload))


@router.post("/encounters/{encounter_id}/complete", response_model=EncounterResponse)
def complete_encounter(
    encounter_id: str,
    payload: EncounterCompleteRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> EncounterResponse:
    return EncounterResponse.model_validate(EhrService(db).complete_encounter(principal, encounter_id, payload))


@router.post("/notes", response_model=ClinicalNoteResponse, status_code=status.HTTP_201_CREATED)
def create_clinical_note(
    payload: ClinicalNoteCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ClinicalNoteResponse:
    return ClinicalNoteResponse.model_validate(EhrService(db).create_clinical_note(principal, payload))


@router.post("/notes/{note_group_id}/revise", response_model=ClinicalNoteResponse, status_code=status.HTTP_201_CREATED)
def revise_clinical_note(
    note_group_id: str,
    payload: ClinicalNoteRevisionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ClinicalNoteResponse:
    return ClinicalNoteResponse.model_validate(EhrService(db).revise_clinical_note(principal, note_group_id, payload))


@router.get("/notes/{note_group_id}/versions", response_model=list[ClinicalNoteResponse])
def list_note_versions(
    note_group_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> list[ClinicalNoteResponse]:
    versions = EhrService(db).list_note_versions(principal.organization_id, note_group_id)
    return [ClinicalNoteResponse.model_validate(v) for v in versions]


@router.post("/patients/{patient_id}/allergies", response_model=AllergyResponse, status_code=status.HTTP_201_CREATED)
def add_allergy(
    patient_id: str,
    payload: AllergyCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> AllergyResponse:
    return AllergyResponse.model_validate(EhrService(db).add_allergy(principal, patient_id, payload))


@router.post("/patients/{patient_id}/conditions", response_model=ConditionResponse, status_code=status.HTTP_201_CREATED)
def add_condition(
    patient_id: str,
    payload: ConditionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ConditionResponse:
    return ConditionResponse.model_validate(EhrService(db).add_condition(principal, patient_id, payload))


@router.post("/patients/{patient_id}/vitals", response_model=VitalSignResponse, status_code=status.HTTP_201_CREATED)
def record_vitals(
    patient_id: str,
    payload: VitalSignCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("vitals:write")),
    db: Session = Depends(get_db),
) -> VitalSignResponse:
    return VitalSignResponse.model_validate(EhrService(db).record_vitals(principal, patient_id, payload))


@router.post("/patients/{patient_id}/immunizations", response_model=ImmunizationResponse, status_code=status.HTTP_201_CREATED)
def add_immunization(
    patient_id: str,
    payload: ImmunizationCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ImmunizationResponse:
    return ImmunizationResponse.model_validate(EhrService(db).add_immunization(principal, patient_id, payload))


@router.get("/patients/{patient_id}/record", response_model=LongitudinalRecordResponse)
def get_longitudinal_record(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> LongitudinalRecordResponse:
    return EhrService(db).get_longitudinal_record(principal.organization_id, patient_id)


@router.get("/patients/{patient_id}/news2", response_model=News2Response)
def get_patient_news2_score(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> News2Response:
    return News2Response.model_validate(EhrService(db).get_latest_news2(principal.organization_id, patient_id))


@router.get("/encounters/{encounter_id}/completeness", response_model=EncounterCompletenessResponse)
def get_encounter_completeness(
    encounter_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> EncounterCompletenessResponse:
    return EncounterCompletenessResponse.model_validate(
        EhrService(db).get_encounter_completeness(principal.organization_id, encounter_id)
    )
