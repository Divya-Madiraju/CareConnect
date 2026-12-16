"""Advanced enterprise healthcare API routes: telemedicine, blood bank, radiology, surgery, equipment, and quality."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal, get_current_principal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.enterprise import (
    BloodUnit,
    ImagingOrder,
    MedicalEquipment,
    SafetyIncidentReport,
    SurgerySchedule,
    TelemedicineSession,
)
from backend.app.models.radiology_ris import RadiologyReportVersion
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService

router = APIRouter(prefix="/enterprise", tags=["enterprise-modules"])


class TelemedicineCreate(BaseModel):
    patient_id: str
    doctor_id: str
    appointment_id: str | None = None
    patient_consent_captured: bool
    identity_verified: bool = True


class TelemedicineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    session_code: str
    patient_id: str
    doctor_id: str
    provider_mode: str
    join_room_token: str
    patient_consent_captured: bool
    identity_verified: bool
    status: str


class BloodUnitCreate(BaseModel):
    blood_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    component_type: Literal["packed_rbc", "plasma", "platelets", "whole_blood"] = "packed_rbc"
    collected_on: date
    expires_on: date
    storage_location: str = Field(min_length=2, max_length=80)


class BloodIssueRequest(BaseModel):
    patient_id: str
    compatibility_verified: bool


class BloodUnitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    unit_code: str
    blood_group: str
    component_type: str
    expires_on: date
    status: str
    issued_to_patient_id: str | None


class ImagingOrderCreate(BaseModel):
    patient_id: str
    modality: Literal["XRAY", "CT", "MRI", "US"]
    body_part: str = Field(min_length=2, max_length=100)
    clinical_indication: str = Field(min_length=3)


class ImagingReportUpdate(BaseModel):
    report_findings: str = Field(min_length=3)


class ImagingOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    order_number: str
    patient_id: str
    modality: str
    body_part: str
    status: str
    report_findings: str | None


class SurgeryCreate(BaseModel):
    patient_id: str
    lead_surgeon_id: str
    theatre_room: str = Field(min_length=2, max_length=40)
    procedure_name: str = Field(min_length=3, max_length=200)
    scheduled_start: datetime
    scheduled_end: datetime


class SurgeryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    surgery_number: str
    theatre_room: str
    procedure_name: str
    scheduled_start: datetime
    scheduled_end: datetime
    status: str


class EquipmentCreate(BaseModel):
    asset_tag: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    branch_id: str
    next_calibration_date: date | None = None


class IncidentCreate(BaseModel):
    category: Literal["medication_near_miss", "fall", "infection_control", "equipment_fault", "other"]
    severity: Literal["low", "moderate", "high", "critical"] = "moderate"
    description: str = Field(min_length=5)


@router.post("/telemedicine/sessions", response_model=TelemedicineResponse, status_code=status.HTTP_201_CREATED)
def create_telemedicine_session(
    payload: TelemedicineCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("telemedicine:conduct")),
    db: Session = Depends(get_db),
) -> TelemedicineResponse:
    if not payload.patient_consent_captured:
        raise ClinicalSafetyError("Explicit patient telemedicine consent is required before starting a session.")
    sess = TelemedicineSession(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        session_code=f"TEL-{uuid.uuid4().hex[:8].upper()}",
        patient_id=payload.patient_id,
        doctor_id=payload.doctor_id,
        appointment_id=payload.appointment_id,
        provider_mode="local_demo",
        join_room_token=f"demo-room-{uuid.uuid4().hex[:12]}",
        patient_consent_captured=payload.patient_consent_captured,
        identity_verified=payload.identity_verified,
        status="active",
        started_at=datetime.now(timezone.utc),
    )
    db.add(sess)
    db.flush()
    db.refresh(sess)
    return TelemedicineResponse.model_validate(sess)


class TelemedicineReadinessCheck(BaseModel):
    patient_id: str
    camera_ready: bool = True
    microphone_ready: bool = True
    bandwidth_kbps: int = Field(ge=0)
    consent_captured: bool
    identity_verified: bool


@router.post("/telemedicine/readiness-check")
def check_telemedicine_readiness(
    payload: TelemedicineReadinessCheck,
    _principal: AuthenticatedPrincipal = Depends(require_permissions("telemedicine:conduct")),
) -> dict:
    blockers: list[str] = []
    if not payload.consent_captured:
        blockers.append("patient_consent_missing")
    if not payload.identity_verified:
        blockers.append("identity_unverified")
    if not payload.camera_ready or not payload.microphone_ready:
        blockers.append("av_hardware_incomplete")
    if payload.bandwidth_kbps < 500:
        blockers.append("low_bandwidth_fallback_audio_recommended")
    return {
        "patient_id": payload.patient_id,
        "ready": len(blockers) == 0,
        "recommended_mode": "video" if payload.bandwidth_kbps >= 500 else "audio_only",
        "blockers": blockers,
    }


@router.get("/telemedicine/sessions", response_model=list[TelemedicineResponse])
def list_telemedicine_sessions(
    status_filter: str | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(require_permissions("telemedicine:conduct")),
    db: Session = Depends(get_db),
) -> list[TelemedicineResponse]:
    stmt = select(TelemedicineSession).where(TelemedicineSession.organization_id == principal.organization_id)
    if status_filter:
        stmt = stmt.where(TelemedicineSession.status == status_filter)
    rows = db.scalars(stmt.order_by(TelemedicineSession.created_at.desc())).all()
    return [TelemedicineResponse.model_validate(r) for r in rows]


@router.post("/telemedicine/sessions/{session_id}/complete", response_model=TelemedicineResponse)
def complete_telemedicine_session(
    session_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("telemedicine:conduct")),
    db: Session = Depends(get_db),
) -> TelemedicineResponse:
    sess = TenantScopedRepository(TelemedicineSession, db).get_by_id(session_id, principal.organization_id)
    if sess.status == "completed":
        raise ValidationConflictError("Telemedicine session is already completed.")
    sess.status = "completed"
    sess.ended_at = datetime.now(timezone.utc)
    sess.updated_by = principal.user_id
    db.flush()
    AuditService(db).record(
        organization_id=principal.organization_id,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action="TELEMEDICINE_SESSION_COMPLETED",
        resource_type="TelemedicineSession",
        resource_id=sess.id,
    )
    return TelemedicineResponse.model_validate(sess)


@router.post("/blood-bank/units", response_model=BloodUnitResponse, status_code=status.HTTP_201_CREATED)
def add_blood_unit(
    payload: BloodUnitCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> BloodUnitResponse:
    unit = BloodUnit(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        unit_code=f"BLD-{uuid.uuid4().hex[:8].upper()}",
        **payload.model_dump(),
    )
    db.add(unit)
    db.flush()
    db.refresh(unit)
    return BloodUnitResponse.model_validate(unit)


@router.post("/blood-bank/units/{unit_id}/issue", response_model=BloodUnitResponse)
def issue_blood_unit(
    unit_id: str,
    payload: BloodIssueRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:result_verify")),
    db: Session = Depends(get_db),
) -> BloodUnitResponse:
    if not payload.compatibility_verified:
        raise ClinicalSafetyError("Qualified cross-match compatibility verification is mandatory before blood issue.")
    unit = TenantScopedRepository(BloodUnit, db).get_by_id(unit_id, principal.organization_id)
    if unit.status != "available" or unit.expires_on < date.today():
        raise ValidationConflictError("Blood unit is unavailable or expired.")
    unit.status = "issued"
    unit.compatibility_verified_by = principal.user_id
    unit.issued_to_patient_id = payload.patient_id
    db.flush()
    return BloodUnitResponse.model_validate(unit)


RBC_COMPATIBLE_DONORS: dict[str, list[str]] = {
    "O-": ["O-"],
    "O+": ["O-", "O+"],
    "A-": ["O-", "A-"],
    "A+": ["O-", "O+", "A-", "A+"],
    "B-": ["O-", "B-"],
    "B+": ["O-", "O+", "B-", "B+"],
    "AB-": ["O-", "A-", "B-", "AB-"],
    "AB+": ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"],
}


@router.get("/blood-bank/compatibility-check")
def check_compatible_blood_units(
    recipient_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] = Query(...),
    component_type: Literal["packed_rbc", "plasma", "platelets", "whole_blood"] = Query(default="packed_rbc"),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> dict:
    """List available unexpired blood units compatible with the recipient ABO/Rh blood group."""
    compatible_groups = RBC_COMPATIBLE_DONORS[recipient_group]
    today = date.today()
    units = list(
        db.scalars(
            select(BloodUnit).where(
                BloodUnit.organization_id == principal.organization_id,
                BloodUnit.status == "available",
                BloodUnit.component_type == component_type,
                BloodUnit.expires_on >= today,
                BloodUnit.blood_group.in_(compatible_groups),
            )
        ).all()
    )
    return {
        "recipient_group": recipient_group,
        "component_type": component_type,
        "compatible_donor_groups": compatible_groups,
        "available_unit_count": len(units),
        "units": [BloodUnitResponse.model_validate(u) for u in units],
    }


@router.get("/blood-bank/inventory-summary")
def get_blood_bank_inventory_summary(
    within_days: int = Query(default=7, ge=1, le=90),
    principal: AuthenticatedPrincipal = Depends(require_permissions("lab:read")),
    db: Session = Depends(get_db),
) -> dict:
    today = date.today()
    units = list(
        db.scalars(
            select(BloodUnit).where(BloodUnit.organization_id == principal.organization_id)
        ).all()
    )
    by_group: dict[str, int] = {}
    expiring_soon = 0
    expired_available = 0
    for u in units:
        if u.status == "available" and u.expires_on >= today:
            by_group[u.blood_group] = by_group.get(u.blood_group, 0) + 1
            if (u.expires_on - today).days <= within_days:
                expiring_soon += 1
        elif u.status == "available" and u.expires_on < today:
            expired_available += 1
    return {
        "total_units": len(units),
        "available_by_group": by_group,
        "expiring_soon_count": expiring_soon,
        "expired_available_count": expired_available,
    }


@router.post("/radiology/orders", response_model=ImagingOrderResponse, status_code=status.HTTP_201_CREATED)
def create_imaging_order(
    payload: ImagingOrderCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("radiology:order")),
    db: Session = Depends(get_db),
) -> ImagingOrderResponse:
    order = ImagingOrder(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        order_number=f"RAD-{uuid.uuid4().hex[:8].upper()}",
        ordered_by_user_id=principal.user_id,
        **payload.model_dump(),
    )
    db.add(order)
    db.flush()
    db.refresh(order)
    return ImagingOrderResponse.model_validate(order)


@router.post("/radiology/orders/{order_id}/verify-report", response_model=ImagingOrderResponse)
def verify_imaging_report(
    order_id: str,
    payload: ImagingReportUpdate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("radiology:order")),
    db: Session = Depends(get_db),
) -> ImagingOrderResponse:
    order = TenantScopedRepository(ImagingOrder, db).get_by_id(order_id, principal.organization_id)
    if order.status.lower() in {"verified", "addendum"}:
        raise ClinicalSafetyError("Verified reports cannot be edited directly; submit an addendum instead.")
    now = datetime.now(timezone.utc)
    prev_status = order.status.lower()
    order.report_findings = payload.report_findings
    order.report_verified_by = principal.user_id
    order.verified_at = now
    order.status = "verified"
    order.transition_history = [
        *list(order.transition_history or []),
        {
            "from_status": prev_status,
            "to_status": "verified",
            "actor_id": principal.user_id,
            "actor_role": principal.role,
            "at": now.isoformat(),
            "notes": "Direct verification",
        },
    ]
    db.add(
        RadiologyReportVersion(
            organization_id=principal.organization_id,
            imaging_order_id=order.id,
            version_number=1,
            report_stage="verified",
            clinical_indication=order.clinical_indication,
            findings=payload.report_findings,
            author_user_id=principal.user_id,
            verified_by_user_id=principal.user_id,
            verified_at=now,
        )
    )
    db.flush()
    return ImagingOrderResponse.model_validate(order)


@router.post("/surgery/schedules", response_model=SurgeryResponse, status_code=status.HTTP_201_CREATED)
def schedule_surgery(
    payload: SurgeryCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> SurgeryResponse:
    if payload.scheduled_end <= payload.scheduled_start:
        raise ValidationConflictError("Surgery end time must be after start time.")
    existing = db.scalars(
        select(SurgerySchedule).where(
            SurgerySchedule.organization_id == principal.organization_id,
            SurgerySchedule.theatre_room == payload.theatre_room,
            SurgerySchedule.status == "scheduled",
        )
    ).all()

    def _utc(dt: datetime) -> datetime:
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)

    s_start, s_end = _utc(payload.scheduled_start), _utc(payload.scheduled_end)
    for ex in existing:
        if s_start < _utc(ex.scheduled_end) and s_end > _utc(ex.scheduled_start):
            raise ValidationConflictError("Operating theatre room has a conflicting surgery schedule.")

    surgery = SurgerySchedule(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        surgery_number=f"OT-{uuid.uuid4().hex[:8].upper()}",
        patient_id=payload.patient_id,
        lead_surgeon_id=payload.lead_surgeon_id,
        theatre_room=payload.theatre_room,
        procedure_name=payload.procedure_name,
        scheduled_start=s_start,
        scheduled_end=s_end,
    )
    db.add(surgery)
    db.flush()
    db.refresh(surgery)
    return SurgeryResponse.model_validate(surgery)


class SurgicalChecklistRequest(BaseModel):
    phase: Literal["sign_in", "time_out", "sign_out"]
    patient_identity_confirmed: bool = False
    surgical_site_marked: bool = False
    anesthesia_safety_checked: bool = False
    antibiotic_prophylaxis_confirmed: bool = False
    instrument_sponge_count_verified: bool = False


@router.post("/surgery/schedules/{surgery_id}/checklist", response_model=SurgeryResponse)
def submit_surgical_checklist(
    surgery_id: str,
    payload: SurgicalChecklistRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> SurgeryResponse:
    """Enforce WHO surgical safety checklist gates prior to incision and closure."""
    surgery = TenantScopedRepository(SurgerySchedule, db).get_by_id(surgery_id, principal.organization_id)
    if payload.phase == "sign_in":
        if not (payload.patient_identity_confirmed and payload.surgical_site_marked and payload.anesthesia_safety_checked):
            raise ClinicalSafetyError("WHO Sign-In requires identity, site marking, and anesthesia checks.")
        surgery.status = "sign_in_verified"
    elif payload.phase == "time_out":
        if not (payload.patient_identity_confirmed and payload.antibiotic_prophylaxis_confirmed):
            raise ClinicalSafetyError("WHO Time-Out requires team confirmation and antibiotic prophylaxis check.")
        surgery.status = "in_progress"
    else:
        if not payload.instrument_sponge_count_verified:
            raise ClinicalSafetyError("WHO Sign-Out requires verified instrument and sponge count before closure.")
        surgery.status = "completed"

    surgery.updated_by = principal.user_id
    db.flush()
    AuditService(db).record(
        organization_id=principal.organization_id,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action=f"SURGERY_CHECKLIST_{payload.phase.upper()}",
        resource_type="SurgerySchedule",
        resource_id=surgery.id,
        details={"phase": payload.phase, "status": surgery.status},
    )
    return SurgeryResponse.model_validate(surgery)


@router.get("/surgery/utilization")
def get_theatre_utilization(
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> dict:
    """Summarize operating theatre case load and scheduled minutes by room."""
    cases = list(
        db.scalars(
            select(SurgerySchedule).where(SurgerySchedule.organization_id == principal.organization_id)
        ).all()
    )
    by_room: dict[str, dict] = {}
    for c in cases:
        s_start = c.scheduled_start.replace(tzinfo=timezone.utc) if c.scheduled_start.tzinfo is None else c.scheduled_start
        s_end = c.scheduled_end.replace(tzinfo=timezone.utc) if c.scheduled_end.tzinfo is None else c.scheduled_end
        mins = max(0, int((s_end - s_start).total_seconds() // 60))
        entry = by_room.setdefault(c.theatre_room, {"cases": 0, "completed": 0, "scheduled_minutes": 0})
        entry["cases"] += 1
        if c.status == "completed":
            entry["completed"] += 1
        entry["scheduled_minutes"] += mins
    return {
        "total_cases": len(cases),
        "completed_cases": sum(1 for c in cases if c.status == "completed"),
        "by_theatre_room": by_room,
    }


@router.post("/equipment", status_code=status.HTTP_201_CREATED)
def register_equipment(
    payload: EquipmentCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> dict:
    eq = MedicalEquipment(organization_id=principal.organization_id, **payload.model_dump())
    db.add(eq)
    db.flush()
    db.refresh(eq)
    return {"id": eq.id, "asset_tag": eq.asset_tag, "status": eq.status}


@router.post("/quality/incidents", status_code=status.HTTP_201_CREATED)
def report_safety_incident(
    payload: IncidentCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    inc = SafetyIncidentReport(
        organization_id=principal.organization_id,
        incident_number=f"INC-{uuid.uuid4().hex[:8].upper()}",
        reported_by_user_id=principal.user_id,
        **payload.model_dump(),
    )
    db.add(inc)
    db.flush()
    db.refresh(inc)
    return {"id": inc.id, "incident_number": inc.incident_number, "status": inc.status}
