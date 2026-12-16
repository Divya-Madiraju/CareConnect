"""Laboratory LIMS and Pharmacy Inventory/Dispensing API routes."""

from __future__ import annotations

from datetime import datetime
import math

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.lab_pharmacy import (
    CriticalResultAcknowledgeRequest,
    LabOrderCreate,
    LabOrderResponse,
    LabQCReviewRequest,
    LabQCRunCreate,
    LabQCRunResponse,
    LabRecollectionRequest,
    LabResultEntryCreate,
    LabResultResponse,
    LabSampleCreate,
    LabSampleRejectRequest,
    LabSampleResponse,
    LabTestCreate,
    LabTestResponse,
    LowStockMedicineResponse,
    MedicineBatchCreate,
    MedicineBatchResponse,
    MedicineCreate,
    MedicineResponse,
    PaginatedLabQCRunResponse,
    PaginatedLabResultResponse,
    PaginatedLabWorklistResponse,
    PharmacyDispenseCreate,
    PharmacyDispenseResponse,
    PharmacyDispenseReturnRequest,
    PharmacyInventorySummaryResponse,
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


@lab_router.get("/catalog", response_model=list[LabTestResponse])
def list_lab_catalog(
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> list[LabTestResponse]:
    return [LabTestResponse.model_validate(t) for t in LabService(db).list_catalog(principal.organization_id)]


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


@lab_router.post("/qc-runs", response_model=LabQCRunResponse, status_code=status.HTTP_201_CREATED)
def create_qc_run(
    payload: LabQCRunCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_enter")),
    db: Session = Depends(get_db),
) -> LabQCRunResponse:
    return LabQCRunResponse.model_validate(LabService(db).create_qc_run(principal, payload))


@lab_router.get("/qc-runs", response_model=PaginatedLabQCRunResponse)
def list_qc_runs(
    test_id: str | None = Query(default=None),
    analyzer_id: str | None = Query(default=None),
    qc_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> PaginatedLabQCRunResponse:
    rows, total = LabService(db).list_qc_runs(
        principal.organization_id,
        test_id=test_id,
        analyzer_id=analyzer_id,
        qc_status=qc_status,
        page=page,
        page_size=page_size,
    )
    return PaginatedLabQCRunResponse(
        items=[LabQCRunResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)) if total > 0 else 1,
    )


@lab_router.post("/qc-runs/{qc_run_id}/review", response_model=LabQCRunResponse)
def review_qc_violation(
    qc_run_id: str,
    payload: LabQCReviewRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> LabQCRunResponse:
    return LabQCRunResponse.model_validate(LabService(db).review_qc_run(principal, qc_run_id, payload))


@lab_router.post("/samples/{sample_id}/reject", response_model=LabSampleResponse)
def reject_lab_sample(
    sample_id: str,
    payload: LabSampleRejectRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> LabSampleResponse:
    sample = LabService(db).reject_specimen(
        principal,
        sample_id,
        reason=payload.reason,
        require_recollection=payload.require_recollection,
    )
    return LabSampleResponse.model_validate(sample)


@lab_router.post("/samples/{sample_id}/request-recollection", response_model=LabSampleResponse)
def request_sample_recollection(
    sample_id: str,
    payload: LabRecollectionRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> LabSampleResponse:
    sample = LabService(db).request_recollection(principal, sample_id, reason=payload.reason)
    return LabSampleResponse.model_validate(sample)


@lab_router.post("/samples/{sample_id}/recollect", response_model=LabSampleResponse, status_code=status.HTTP_201_CREATED)
def record_sample_recollection(
    sample_id: str,
    payload: LabSampleCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:sample_collect")),
    db: Session = Depends(get_db),
) -> LabSampleResponse:
    return LabSampleResponse.model_validate(LabService(db).record_recollection(principal, sample_id, payload))


@lab_router.get("/critical-results", response_model=PaginatedLabResultResponse)
def list_critical_lab_results(
    acknowledgment_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> PaginatedLabResultResponse:
    rows, total = LabService(db).list_critical_results(
        principal.organization_id,
        acknowledgment_status=acknowledgment_status,
        page=page,
        page_size=page_size,
    )
    return PaginatedLabResultResponse(
        items=[LabResultResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)) if total > 0 else 1,
    )


@lab_router.post("/results/{result_id}/acknowledge", response_model=LabResultResponse)
def acknowledge_critical_lab_result(
    result_id: str,
    payload: CriticalResultAcknowledgeRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> LabResultResponse:
    res = LabService(db).acknowledge_critical_result(principal, result_id, notes=payload.acknowledgment_notes)
    return LabResultResponse.model_validate(res)


@lab_router.get("/analytics/tat")
def get_lab_tat_analytics(
    reference_time: datetime | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> dict:
    return LabService(db).get_tat_analytics(principal.organization_id, reference_time=reference_time)


@lab_router.get("/worklist", response_model=PaginatedLabWorklistResponse)
def get_lab_worklist(
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    test_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> PaginatedLabWorklistResponse:
    items, total = LabService(db).list_worklist(
        principal.organization_id,
        q=q,
        status_filter=status_filter,
        priority=priority,
        test_id=test_id,
        page=page,
        page_size=page_size,
    )
    return PaginatedLabWorklistResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)) if total > 0 else 1,
    )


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


@pharmacy_router.get("/medicines", response_model=list[MedicineResponse])
def list_medicines(
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:read")),
    db: Session = Depends(get_db),
) -> list[MedicineResponse]:
    rows = PharmacyService(db).list_medicines(principal.organization_id)
    return [MedicineResponse.model_validate(r) for r in rows]


@pharmacy_router.get("/inventory/low-stock", response_model=list[LowStockMedicineResponse])
def list_low_stock_medicines(
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:read")),
    db: Session = Depends(get_db),
) -> list[LowStockMedicineResponse]:
    rows = PharmacyService(db).list_low_stock_medicines(principal.organization_id)
    return [LowStockMedicineResponse.model_validate(r) for r in rows]


@pharmacy_router.get("/inventory/summary", response_model=PharmacyInventorySummaryResponse)
def get_pharmacy_inventory_summary(
    within_days: int = Query(default=30, ge=1, le=365),
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:read")),
    db: Session = Depends(get_db),
) -> PharmacyInventorySummaryResponse:
    summary = PharmacyService(db).get_inventory_summary(principal.organization_id, within_days=within_days)
    return PharmacyInventorySummaryResponse.model_validate(summary)


@pharmacy_router.post("/dispense", response_model=PharmacyDispenseResponse, status_code=status.HTTP_201_CREATED)
def dispense_medication(
    payload: PharmacyDispenseCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:dispense")),
    db: Session = Depends(get_db),
) -> PharmacyDispenseResponse:
    return PharmacyDispenseResponse.model_validate(PharmacyService(db).dispense(principal, payload))


@pharmacy_router.post("/dispenses/{dispense_id}/return", response_model=PharmacyDispenseResponse)
def return_dispensed_medication(
    dispense_id: str,
    payload: PharmacyDispenseReturnRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("pharmacy:dispense")),
    db: Session = Depends(get_db),
) -> PharmacyDispenseResponse:
    return PharmacyDispenseResponse.model_validate(
        PharmacyService(db).return_dispense(principal, dispense_id, reason=payload.reason)
    )
