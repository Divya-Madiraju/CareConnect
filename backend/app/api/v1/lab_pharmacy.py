"""Laboratory LIMS and Pharmacy Inventory/Dispensing API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.lab_pharmacy import (
    LabOrderCreate,
    LabOrderResponse,
    LabResultEntryCreate,
    LabResultResponse,
    LabSampleCreate,
    LabSampleResponse,
    LabTestCreate,
    LabTestResponse,
    MedicineBatchCreate,
    MedicineBatchResponse,
    MedicineCreate,
    MedicineResponse,
    PharmacyDispenseCreate,
    PharmacyDispenseResponse,
)
from backend.app.services.lab_pharmacy_service import LabService, PharmacyService

lab_router = APIRouter(prefix="/lab", tags=["laboratory"])
pharmacy_router = APIRouter(prefix="/pharmacy", tags=["pharmacy"])


@lab_router.post("/catalog", response_model=LabTestResponse, status_code=status.HTTP_201_CREATED)
def add_lab_test(
    payload: LabTestCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> LabTestResponse:
    return LabTestResponse.model_validate(LabService(db).add_test(principal, payload))


@lab_router.post("/orders", response_model=LabOrderResponse, status_code=status.HTTP_201_CREATED)
def create_lab_order(
    payload: LabOrderCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:order")),
    db: Session = Depends(get_db),
) -> LabOrderResponse:
    return LabOrderResponse.model_validate(LabService(db).create_order(principal, payload))


@lab_router.post("/orders/{order_id}/sample", response_model=LabSampleResponse, status_code=status.HTTP_201_CREATED)
def collect_sample(
    order_id: str,
    payload: LabSampleCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:sample_collect")),
    db: Session = Depends(get_db),
) -> LabSampleResponse:
    return LabSampleResponse.model_validate(LabService(db).collect_sample(principal, order_id, payload))


@lab_router.post("/orders/{order_id}/results", response_model=LabResultResponse, status_code=status.HTTP_201_CREATED)
def enter_draft_result(
    order_id: str,
    payload: LabResultEntryCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_enter")),
    db: Session = Depends(get_db),
) -> LabResultResponse:
    return LabResultResponse.model_validate(LabService(db).enter_draft_result(principal, order_id, payload))


@lab_router.post("/results/{result_id}/verify", response_model=LabResultResponse)
def verify_and_release_result(
    result_id: str,
    release: bool = Query(default=True),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> LabResultResponse:
    return LabResultResponse.model_validate(LabService(db).verify_and_release(principal, result_id, release=release))


@lab_router.get("/patients/{patient_id}/reports", response_model=list[LabResultResponse])
def get_released_reports(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> list[LabResultResponse]:
    rows = LabService(db).list_released_reports_for_patient(principal.organization_id, patient_id)
    return [LabResultResponse.model_validate(r) for r in rows]


@pharmacy_router.post("/medicines", response_model=MedicineResponse, status_code=status.HTTP_201_CREATED)
def add_medicine(
    payload: MedicineCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:write")),
    db: Session = Depends(get_db),
) -> MedicineResponse:
    return MedicineResponse.model_validate(PharmacyService(db).add_medicine(principal, payload))


@pharmacy_router.post("/batches", response_model=MedicineBatchResponse, status_code=status.HTTP_201_CREATED)
def add_batch(
    payload: MedicineBatchCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:write")),
    db: Session = Depends(get_db),
) -> MedicineBatchResponse:
    return MedicineBatchResponse.model_validate(PharmacyService(db).add_batch(principal, payload))


@pharmacy_router.get("/batches/expiring", response_model=list[MedicineBatchResponse])
def list_expiring_batches(
    within_days: int = Query(default=30, ge=1, le=365),
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:read")),
    db: Session = Depends(get_db),
) -> list[MedicineBatchResponse]:
    rows = PharmacyService(db).list_expiring_batches(principal.organization_id, within_days=within_days)
    return [MedicineBatchResponse.model_validate(r) for r in rows]


@pharmacy_router.post("/dispense", response_model=PharmacyDispenseResponse, status_code=status.HTTP_201_CREATED)
def dispense_medication(
    payload: PharmacyDispenseCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:dispense")),
    db: Session = Depends(get_db),
) -> PharmacyDispenseResponse:
    return PharmacyDispenseResponse.model_validate(PharmacyService(db).dispense(principal, payload))
