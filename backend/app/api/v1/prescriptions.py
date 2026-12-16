"""Digital prescription, safety reference, pharmacy verification, and PDF routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.prescription import Prescription
from backend.app.schemas.prescription import (
    DrugInteractionCreate,
    DrugInteractionResponse,
    MedicationReferenceCreate,
    MedicationReferenceResponse,
    PrescriptionCancelRequest,
    PrescriptionCreate,
    PrescriptionResponse,
    PrescriptionSafetyPreviewResponse,
)
from backend.app.services.prescription_service import PrescriptionService

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


@router.post("/references/medications", response_model=MedicationReferenceResponse, status_code=status.HTTP_201_CREATED)
def add_medication_reference(
    payload: MedicationReferenceCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:write")),
    db: Session = Depends(get_db),
) -> MedicationReferenceResponse:
    ref = PrescriptionService(db).add_medication_reference(principal, payload)
    return MedicationReferenceResponse.model_validate(ref)


@router.post("/references/interactions", response_model=DrugInteractionResponse, status_code=status.HTTP_201_CREATED)
def add_drug_interaction(
    payload: DrugInteractionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:write")),
    db: Session = Depends(get_db),
) -> DrugInteractionResponse:
    ref = PrescriptionService(db).add_drug_interaction(principal, payload)
    return DrugInteractionResponse.model_validate(ref)


@router.get("/references/medications", response_model=list[MedicationReferenceResponse])
def list_medication_references(
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:read")),
    db: Session = Depends(get_db),
) -> list[MedicationReferenceResponse]:
    rows = PrescriptionService(db).list_medication_references(principal.organization_id)
    return [MedicationReferenceResponse.model_validate(r) for r in rows]


@router.get("/references/interactions", response_model=list[DrugInteractionResponse])
def list_drug_interactions(
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:read")),
    db: Session = Depends(get_db),
) -> list[DrugInteractionResponse]:
    rows = PrescriptionService(db).list_drug_interactions(principal.organization_id)
    return [DrugInteractionResponse.model_validate(r) for r in rows]


@router.post("/safety-preview", response_model=PrescriptionSafetyPreviewResponse)
def preview_prescription_safety(
    payload: PrescriptionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:prescribe")),
    db: Session = Depends(get_db),
) -> PrescriptionSafetyPreviewResponse:
    result = PrescriptionService(db).preview_safety(principal.organization_id, payload)
    return PrescriptionSafetyPreviewResponse.model_validate(result)


@router.post("", response_model=PrescriptionResponse, status_code=status.HTTP_201_CREATED)
def create_prescription(
    payload: PrescriptionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:prescribe")),
    db: Session = Depends(get_db),
) -> PrescriptionResponse:
    svc = PrescriptionService(db)
    rx, _ = svc.create_prescription(principal, payload)
    return svc.to_response(rx)


@router.get("/patient/{patient_id}", response_model=list[PrescriptionResponse])
def list_patient_prescriptions(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:read")),
    db: Session = Depends(get_db),
) -> list[PrescriptionResponse]:
    svc = PrescriptionService(db)
    rows = db.scalars(
        select(Prescription)
        .where(
            Prescription.organization_id == principal.organization_id,
            Prescription.patient_id == patient_id,
            Prescription.is_deleted.is_(False),
        )
        .order_by(Prescription.created_at.desc())
    ).all()
    return [svc.to_response(r) for r in rows]


@router.post("/{prescription_id}/transmit", response_model=PrescriptionResponse)
def transmit_to_pharmacy(
    prescription_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:prescribe")),
    db: Session = Depends(get_db),
) -> PrescriptionResponse:
    svc = PrescriptionService(db)
    return svc.to_response(svc.transmit_to_pharmacy(principal, prescription_id))


@router.post("/{prescription_id}/verify", response_model=PrescriptionResponse)
def verify_prescription(
    prescription_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:dispense")),
    db: Session = Depends(get_db),
) -> PrescriptionResponse:
    svc = PrescriptionService(db)
    return svc.to_response(svc.verify_prescription(principal, prescription_id))


@router.post("/{prescription_id}/cancel", response_model=PrescriptionResponse)
def cancel_prescription(
    prescription_id: str,
    payload: PrescriptionCancelRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:prescribe")),
    db: Session = Depends(get_db),
) -> PrescriptionResponse:
    svc = PrescriptionService(db)
    return svc.to_response(svc.cancel_prescription(principal, prescription_id, payload))


@router.get("/{prescription_id}/pdf")
def download_prescription_pdf(
    prescription_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("prescription:read")),
    db: Session = Depends(get_db),
) -> Response:
    pdf_bytes = PrescriptionService(db).generate_pdf_bytes(principal, prescription_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{prescription_id}.pdf"'},
    )
