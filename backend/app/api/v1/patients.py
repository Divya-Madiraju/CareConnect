"""Patient registry, search, deduplication, contacts, consents, and authorized export routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.pagination import PageParams, PaginatedResponse
from backend.app.core.security import AuthenticatedPrincipal, get_current_principal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.patient import (
    DuplicateCandidate,
    DuplicateCheckRequest,
    EmergencyContactCreate,
    EmergencyContactResponse,
    PatientConsentCreate,
    PatientConsentResponse,
    PatientConsentSummaryResponse,
    PatientCreate,
    PatientDetailResponse,
    PatientExportBundle,
    PatientResponse,
    PatientUpdate,
    ScoredDuplicateCandidate,
)
from backend.app.services.patient_service import PatientService

router = APIRouter(prefix="/patients", tags=["patients"])


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def register_patient(
    payload: PatientCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:write")),
    db: Session = Depends(get_db),
) -> PatientResponse:
    created = PatientService(db).register_patient(principal, payload)
    return PatientResponse.model_validate(created)


@router.get("", response_model=PaginatedResponse[PatientResponse])
def search_patients(
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> PaginatedResponse[PatientResponse]:
    return PatientService(db).search_patients(
        principal,
        q=q,
        status_filter=status_filter,
        params=PageParams(page=page, page_size=page_size),
    )


@router.post("/duplicate-check", response_model=list[DuplicateCandidate])
def check_duplicates(
    payload: DuplicateCheckRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[DuplicateCandidate]:
    return PatientService(db).find_duplicates(principal.organization_id, payload)


@router.post("/duplicate-score", response_model=list[ScoredDuplicateCandidate])
def score_duplicates(
    payload: DuplicateCheckRequest,
    min_score: float = Query(default=0.45, ge=0.1, le=1.0),
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[ScoredDuplicateCandidate]:
    return PatientService(db).score_duplicates(principal.organization_id, payload, min_score=min_score)


@router.get("/{patient_id}", response_model=PatientDetailResponse)
def get_patient(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PatientDetailResponse:
    patient = PatientService(db).get_authorized_patient(principal, patient_id)
    return PatientDetailResponse.model_validate(patient)


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:write")),
    db: Session = Depends(get_db),
) -> PatientResponse:
    updated = PatientService(db).update_patient(principal, patient_id, payload)
    return PatientResponse.model_validate(updated)


@router.post("/{patient_id}/contacts", response_model=EmergencyContactResponse, status_code=status.HTTP_201_CREATED)
def add_emergency_contact(
    patient_id: str,
    payload: EmergencyContactCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:write")),
    db: Session = Depends(get_db),
) -> EmergencyContactResponse:
    contact = PatientService(db).add_emergency_contact(principal, patient_id, payload)
    return EmergencyContactResponse.model_validate(contact)


@router.post("/{patient_id}/consents", response_model=PatientConsentResponse, status_code=status.HTTP_201_CREATED)
def record_consent(
    patient_id: str,
    payload: PatientConsentCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PatientConsentResponse:
    consent = PatientService(db).record_consent(principal, patient_id, payload)
    return PatientConsentResponse.model_validate(consent)


@router.get("/{patient_id}/consents/summary", response_model=PatientConsentSummaryResponse)
def get_patient_consent_summary(
    patient_id: str,
    within_days: int = Query(default=30, ge=1, le=365),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PatientConsentSummaryResponse:
    return PatientService(db).get_consent_summary(principal, patient_id, within_days=within_days)


@router.get("/{patient_id}/export", response_model=PatientExportBundle)
def export_patient_data(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PatientExportBundle:
    return PatientService(db).export_patient_data(principal, patient_id)
