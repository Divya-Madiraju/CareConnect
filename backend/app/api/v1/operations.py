"""Hospital operations API routes: wards, beds, admissions, transfers, nursing, and ED triage."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.operations import (
    AdmissionCreate,
    AdmissionResponse,
    AdmissionTransferRequest,
    BedCreate,
    BedOccupancySummaryResponse,
    BedResponse,
    DischargeRequest,
    EmergencyDispositionRequest,
    EmergencyEncounterResponse,
    EmergencyIntakeCreate,
    EmergencySlaStatusResponse,
    NursingAssignmentCreate,
    NursingNoteCreate,
    NursingNoteResponse,
    RoomCreate,
    RoomResponse,
    WardCreate,
    WardResponse,
)
from backend.app.services.operations_service import OperationsService

router = APIRouter(prefix="/operations", tags=["hospital-operations"])


@router.post("/wards", response_model=WardResponse, status_code=status.HTTP_201_CREATED)
def create_ward(
    payload: WardCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:write")),
    db: Session = Depends(get_db),
) -> WardResponse:
    return WardResponse.model_validate(OperationsService(db).create_ward(principal, payload))


@router.post("/rooms", response_model=RoomResponse, status_code=status.HTTP_201_CREATED)
def create_room(
    payload: RoomCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:write")),
    db: Session = Depends(get_db),
) -> RoomResponse:
    return RoomResponse.model_validate(OperationsService(db).create_room(principal, payload))


@router.post("/beds", response_model=BedResponse, status_code=status.HTTP_201_CREATED)
def create_bed(
    payload: BedCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:write")),
    db: Session = Depends(get_db),
) -> BedResponse:
    return BedResponse.model_validate(OperationsService(db).create_bed(principal, payload))


@router.get("/beds/available", response_model=list[BedResponse])
def list_available_beds(
    ward_id: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> list[BedResponse]:
    beds = OperationsService(db).list_available_beds(principal.organization_id, ward_id=ward_id)
    return [BedResponse.model_validate(b) for b in beds]


@router.get("/beds/occupancy", response_model=BedOccupancySummaryResponse)
def get_bed_occupancy_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> BedOccupancySummaryResponse:
    return BedOccupancySummaryResponse.model_validate(
        OperationsService(db).get_bed_occupancy_summary(principal.organization_id)
    )


@router.post("/admissions", response_model=AdmissionResponse, status_code=status.HTTP_201_CREATED)
def admit_patient(
    payload: AdmissionCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("admission:request")),
    db: Session = Depends(get_db),
) -> AdmissionResponse:
    return AdmissionResponse.model_validate(OperationsService(db).admit_patient(principal, payload))


@router.post("/admissions/{admission_id}/transfer", response_model=AdmissionResponse)
def transfer_patient(
    admission_id: str,
    payload: AdmissionTransferRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:read")),
    db: Session = Depends(get_db),
) -> AdmissionResponse:
    return AdmissionResponse.model_validate(OperationsService(db).transfer_patient(principal, admission_id, payload))


@router.post("/admissions/{admission_id}/discharge", response_model=AdmissionResponse)
def discharge_patient(
    admission_id: str,
    payload: DischargeRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("discharge:approve")),
    db: Session = Depends(get_db),
) -> AdmissionResponse:
    return OperationsService(db).discharge_patient(principal, admission_id, payload)


@router.post("/nursing/assignments", status_code=status.HTTP_201_CREATED)
def assign_nurse(
    payload: NursingAssignmentCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("staff:write")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    assignment = OperationsService(db).assign_nurse(principal, payload)
    return {"id": assignment.id, "shift_label": assignment.shift_label}


@router.post("/nursing/notes", response_model=NursingNoteResponse, status_code=status.HTTP_201_CREATED)
def add_nursing_note(
    payload: NursingNoteCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("nursing:write")),
    db: Session = Depends(get_db),
) -> NursingNoteResponse:
    return NursingNoteResponse.model_validate(OperationsService(db).add_nursing_note(principal, payload))


@router.post("/emergency/intake", response_model=EmergencyEncounterResponse, status_code=status.HTTP_201_CREATED)
def emergency_intake(
    payload: EmergencyIntakeCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> EmergencyEncounterResponse:
    return EmergencyEncounterResponse.model_validate(OperationsService(db).emergency_intake(principal, payload))


@router.get("/emergency/queue", response_model=list[EmergencyEncounterResponse])
def emergency_queue(
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> list[EmergencyEncounterResponse]:
    queue = OperationsService(db).emergency_queue(principal.organization_id)
    return [EmergencyEncounterResponse.model_validate(e) for e in queue]


@router.get("/emergency/sla-status", response_model=EmergencySlaStatusResponse)
def emergency_sla_status(
    reference_time: datetime | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> EmergencySlaStatusResponse:
    return EmergencySlaStatusResponse.model_validate(
        OperationsService(db).get_emergency_sla_status(principal.organization_id, reference_time=reference_time)
    )


@router.post("/emergency/{encounter_id}/disposition", response_model=EmergencyEncounterResponse)
def emergency_disposition(
    encounter_id: str,
    payload: EmergencyDispositionRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> EmergencyEncounterResponse:
    return EmergencyEncounterResponse.model_validate(
        OperationsService(db).set_emergency_disposition(principal, encounter_id, payload)
    )
