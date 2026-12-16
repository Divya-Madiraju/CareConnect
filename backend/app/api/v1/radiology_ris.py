"""Radiology Information System (RIS) API routes under /api/v1/enterprise/radiology."""

from __future__ import annotations

from datetime import date, datetime
import math

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.exceptions import AuthorizationError
from backend.app.core.security import AuthenticatedPrincipal, get_current_principal
from backend.app.db.session import get_db
from backend.app.schemas.radiology_ris import (
    CriticalFindingAcknowledgeRequest,
    CriticalFindingCreate,
    CriticalFindingResponse,
    ModalityCreate,
    ModalityResponse,
    ModalityStatusUpdate,
    PacsInstanceCreate,
    PacsInstanceResponse,
    PacsSeriesCreate,
    PacsSeriesResponse,
    PacsStudyCreate,
    PacsStudyResponse,
    PaginatedRadiologyWorklistResponse,
    RadiologyAddendumRequest,
    RadiologyOrderExtendedResponse,
    RadiologyOrderTransitionRequest,
    RadiologyPreliminaryReportRequest,
    RadiologyReportVersionResponse,
    RadiologyRescheduleRequest,
    RadiologyScheduleCancelRequest,
    RadiologyScheduleCreate,
    RadiologyScheduleResponse,
    RadiologyVerifyReportRequest,
)
from backend.app.services.radiology_ris_service import RadiologyRisService

router = APIRouter(prefix="/enterprise/radiology", tags=["radiology-ris"])


def _require_roles(principal: AuthenticatedPrincipal, allowed_roles: set[str], message: str) -> None:
    if principal.role not in allowed_roles and principal.role != "super_admin":
        raise AuthorizationError(message)


# ------------------------------------------------------------------
# Modalities
# ------------------------------------------------------------------
@router.post("/modalities", response_model=ModalityResponse, status_code=status.HTTP_201_CREATED)
def create_radiology_modality(
    payload: ModalityCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ModalityResponse:
    _require_roles(principal, {"hospital_admin", "radiologist"}, "Only radiology or hospital admins may register modalities.")
    return ModalityResponse.model_validate(RadiologyRisService(db).create_modality(principal, payload))


@router.get("/modalities", response_model=list[ModalityResponse])
def list_radiology_modalities(
    modality_type: str | None = Query(default=None),
    available_only: bool = Query(default=False),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ModalityResponse]:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "doctor", "lab_tech", "receptionist", "nurse"},
        "Role lacks radiology modality visibility.",
    )
    rows = RadiologyRisService(db).list_modalities(
        principal.organization_id,
        modality_type=modality_type,
        available_only=available_only,
    )
    return [ModalityResponse.model_validate(m) for m in rows]


@router.patch("/modalities/{modality_id}/status", response_model=ModalityResponse)
def update_radiology_modality_status(
    modality_id: str,
    payload: ModalityStatusUpdate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ModalityResponse:
    _require_roles(principal, {"hospital_admin", "radiologist"}, "Only radiology or hospital admins may update modality status.")
    return ModalityResponse.model_validate(
        RadiologyRisService(db).update_modality_status(principal, modality_id, payload)
    )


@router.get("/modalities/{modality_id}/availability")
def get_radiology_modality_availability(
    modality_id: str,
    target_date: date = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "doctor", "lab_tech", "receptionist"},
        "Role lacks radiology schedule visibility.",
    )
    return RadiologyRisService(db).get_modality_availability(
        principal.organization_id,
        modality_id,
        target_date=target_date,
    )


# ------------------------------------------------------------------
# Scheduling & Conflict Detection
# ------------------------------------------------------------------
@router.post("/schedules", response_model=RadiologyScheduleResponse, status_code=status.HTTP_201_CREATED)
def schedule_radiology_exam(
    payload: RadiologyScheduleCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyScheduleResponse:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "receptionist", "doctor", "lab_tech"},
        "Role not authorized to schedule radiology exams.",
    )
    return RadiologyScheduleResponse.model_validate(RadiologyRisService(db).schedule_imaging(principal, payload))


@router.post("/schedules/{schedule_id}/reschedule", response_model=RadiologyScheduleResponse)
def reschedule_radiology_exam(
    schedule_id: str,
    payload: RadiologyRescheduleRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyScheduleResponse:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "receptionist", "doctor", "lab_tech"},
        "Role not authorized to reschedule radiology exams.",
    )
    return RadiologyScheduleResponse.model_validate(
        RadiologyRisService(db).reschedule_imaging(principal, schedule_id, payload)
    )


@router.post("/schedules/{schedule_id}/cancel", response_model=RadiologyScheduleResponse)
def cancel_radiology_schedule(
    schedule_id: str,
    payload: RadiologyScheduleCancelRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyScheduleResponse:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "receptionist", "doctor"},
        "Role not authorized to cancel radiology schedules.",
    )
    return RadiologyScheduleResponse.model_validate(
        RadiologyRisService(db).cancel_schedule(principal, schedule_id, reason=payload.cancellation_reason)
    )


@router.get("/schedules", response_model=list[RadiologyScheduleResponse])
def list_radiology_schedules(
    modality_id: str | None = Query(default=None),
    schedule_date: date | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[RadiologyScheduleResponse]:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "receptionist", "doctor", "lab_tech"},
        "Role lacks radiology schedule visibility.",
    )
    rows = RadiologyRisService(db).list_schedules(
        principal.organization_id,
        modality_id=modality_id,
        schedule_date=schedule_date,
    )
    return [RadiologyScheduleResponse.model_validate(s) for s in rows]


@router.get("/schedules/conflicts")
def check_radiology_schedule_conflicts(
    modality_id: str = Query(...),
    start_time: datetime = Query(...),
    end_time: datetime = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _require_roles(
        principal,
        {"hospital_admin", "radiologist", "receptionist", "doctor", "lab_tech"},
        "Role lacks radiology schedule conflict access.",
    )
    return RadiologyRisService(db).detect_schedule_conflicts(
        principal.organization_id,
        modality_id=modality_id,
        start_time=start_time,
        end_time=end_time,
    )


# ------------------------------------------------------------------
# Worklist & Order Lifecycle Transitions
# ------------------------------------------------------------------
@router.get("/worklist", response_model=PaginatedRadiologyWorklistResponse)
def get_radiology_worklist(
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None),
    modality: str | None = Query(default=None),
    assigned_radiologist_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PaginatedRadiologyWorklistResponse:
    _require_roles(
        principal,
        {"radiologist", "doctor", "lab_tech", "nurse", "hospital_admin"},
        "Role lacks radiology worklist access.",
    )
    rows, total = RadiologyRisService(db).search_worklist(
        principal.organization_id,
        q=q,
        status_filter=status_filter,
        modality=modality,
        assigned_radiologist_id=assigned_radiologist_id,
        page=page,
        page_size=page_size,
    )
    return PaginatedRadiologyWorklistResponse(
        items=[RadiologyOrderExtendedResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)) if total > 0 else 1,
    )


@router.post("/orders/{order_id}/transition", response_model=RadiologyOrderExtendedResponse)
def transition_radiology_order(
    order_id: str,
    payload: RadiologyOrderTransitionRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyOrderExtendedResponse:
    updated = RadiologyRisService(db).transition_order(
        principal,
        order_id,
        **payload.model_dump(),
    )
    return RadiologyOrderExtendedResponse.model_validate(updated)


# ------------------------------------------------------------------
# Structured Versioned Radiology Reporting
# ------------------------------------------------------------------
@router.post("/orders/{order_id}/reports/preliminary", response_model=RadiologyReportVersionResponse)
def create_preliminary_radiology_report(
    order_id: str,
    payload: RadiologyPreliminaryReportRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyReportVersionResponse:
    ver = RadiologyRisService(db).create_preliminary_report(principal, order_id, payload)
    return RadiologyReportVersionResponse.model_validate(ver)


@router.post("/orders/{order_id}/reports/verify", response_model=RadiologyReportVersionResponse)
def verify_final_radiology_report(
    order_id: str,
    payload: RadiologyVerifyReportRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyReportVersionResponse:
    ver = RadiologyRisService(db).verify_final_report(principal, order_id, payload)
    return RadiologyReportVersionResponse.model_validate(ver)


@router.post("/orders/{order_id}/reports/addendum", response_model=RadiologyReportVersionResponse)
def add_radiology_report_addendum(
    order_id: str,
    payload: RadiologyAddendumRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> RadiologyReportVersionResponse:
    ver = RadiologyRisService(db).create_addendum(principal, order_id, payload)
    return RadiologyReportVersionResponse.model_validate(ver)


@router.get("/orders/{order_id}/reports/history", response_model=list[RadiologyReportVersionResponse])
def get_radiology_report_history(
    order_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[RadiologyReportVersionResponse]:
    _require_roles(
        principal,
        {"radiologist", "doctor", "hospital_admin", "lab_tech"},
        "Role lacks radiology report history access.",
    )
    versions = RadiologyRisService(db).list_report_history(principal.organization_id, order_id)
    return [RadiologyReportVersionResponse.model_validate(v) for v in versions]


# ------------------------------------------------------------------
# PACS & DICOM Metadata Sandbox
# ------------------------------------------------------------------
@router.post("/pacs/studies", response_model=PacsStudyResponse, status_code=status.HTTP_201_CREATED)
def register_pacs_study_metadata(
    payload: PacsStudyCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PacsStudyResponse:
    _require_roles(principal, {"radiologist", "lab_tech"}, "Only radiology staff may register PACS studies.")
    return PacsStudyResponse.model_validate(RadiologyRisService(db).register_pacs_study(principal, payload))


@router.post("/pacs/studies/{study_id}/series", response_model=PacsSeriesResponse, status_code=status.HTTP_201_CREATED)
def register_pacs_series_metadata(
    study_id: str,
    payload: PacsSeriesCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PacsSeriesResponse:
    _require_roles(principal, {"radiologist", "lab_tech"}, "Only radiology staff may register PACS series.")
    return PacsSeriesResponse.model_validate(RadiologyRisService(db).register_pacs_series(principal, study_id, payload))


@router.post("/pacs/series/{series_id}/instances", response_model=PacsInstanceResponse, status_code=status.HTTP_201_CREATED)
def register_pacs_instance_metadata(
    series_id: str,
    payload: PacsInstanceCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PacsInstanceResponse:
    _require_roles(principal, {"radiologist", "lab_tech"}, "Only radiology staff may register PACS instances.")
    return PacsInstanceResponse.model_validate(
        RadiologyRisService(db).register_pacs_instance(principal, series_id, payload)
    )


@router.get("/pacs/orders/{order_id}")
def get_order_pacs_metadata(
    order_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _require_roles(principal, {"radiologist", "lab_tech", "doctor"}, "Role lacks PACS metadata access.")
    return RadiologyRisService(db).get_pacs_study_bundle(principal.organization_id, order_id)


# ------------------------------------------------------------------
# Critical Imaging Findings
# ------------------------------------------------------------------
@router.post("/critical-findings", response_model=CriticalFindingResponse, status_code=status.HTTP_201_CREATED)
def escalate_critical_imaging_finding(
    payload: CriticalFindingCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> CriticalFindingResponse:
    return CriticalFindingResponse.model_validate(
        RadiologyRisService(db).create_critical_finding(principal, payload)
    )


@router.get("/critical-findings", response_model=list[CriticalFindingResponse])
def list_critical_imaging_findings(
    acknowledgment_status: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[CriticalFindingResponse]:
    _require_roles(
        principal,
        {"radiologist", "doctor", "emergency_clinician", "hospital_admin"},
        "Role lacks critical imaging findings visibility.",
    )
    rows = RadiologyRisService(db).list_critical_findings(
        principal.organization_id,
        acknowledgment_status=acknowledgment_status,
    )
    return [CriticalFindingResponse.model_validate(f) for f in rows]


@router.post("/critical-findings/{finding_id}/acknowledge", response_model=CriticalFindingResponse)
def acknowledge_critical_imaging_finding(
    finding_id: str,
    payload: CriticalFindingAcknowledgeRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> CriticalFindingResponse:
    return CriticalFindingResponse.model_validate(
        RadiologyRisService(db).acknowledge_critical_finding(
            principal,
            finding_id,
            notes=payload.acknowledgment_notes,
        )
    )


@router.get("/critical-findings/{finding_id}/escalation-history")
def get_critical_finding_escalation_history(
    finding_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _require_roles(
        principal,
        {"radiologist", "doctor", "emergency_clinician", "hospital_admin"},
        "Role lacks critical finding escalation history visibility.",
    )
    return RadiologyRisService(db).get_critical_escalation_history(principal.organization_id, finding_id)


# ------------------------------------------------------------------
# Analytics
# ------------------------------------------------------------------
@router.get("/analytics")
def get_radiology_analytics(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _require_roles(
        principal,
        {"radiologist", "hospital_admin", "doctor"},
        "Role lacks radiology analytics access.",
    )
    return RadiologyRisService(db).get_radiology_analytics(principal.organization_id)
