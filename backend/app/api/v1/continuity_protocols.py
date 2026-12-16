"""API routes for Clinical Protocols, Referrals, Capacity Planning, and Disaster Recovery."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.services.continuity_protocols_service import ContinuityProtocolsService

router = APIRouter(prefix="/continuity", tags=["protocols-referrals-capacity-dr"])


class ProtocolCreate(BaseModel):
    protocol_code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=4, max_length=200)
    specialty: str = Field(min_length=2, max_length=80)
    evidence_grade: Literal["A", "B", "C", "consensus"] = "A"
    steps: list[str] = Field(min_length=1)


class ProtocolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    protocol_code: str
    title: str
    specialty: str
    evidence_grade: str
    version: int
    steps: list[str]
    approval_status: str
    approved_by_id: str | None
    effective_date: date | None


class ReferralCreate(BaseModel):
    patient_id: str
    target_facility_name: str = Field(min_length=3, max_length=180)
    target_specialty: str = Field(min_length=2, max_length=80)
    urgency: Literal["routine", "urgent", "emergency"] = "routine"
    clinical_summary: str = Field(min_length=5)


class ReferralStatusUpdate(BaseModel):
    status: Literal["pending", "accepted", "completed", "declined"]
    handoff_notes: str | None = None


class ReferralResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    referral_number: str
    patient_id: str
    target_facility_name: str
    target_specialty: str
    urgency: str
    status: str
    handoff_notes: str | None


class CapacitySnapshotCreate(BaseModel):
    branch_id: str
    window_label: str = Field(min_length=2, max_length=60)
    licensed_beds: int = Field(ge=1, le=5000)
    staffed_beds: int = Field(ge=1, le=5000)
    surge_reserve_beds: int = Field(default=0, ge=0, le=1000)
    projected_occupancy_pct: float = Field(ge=0.0, le=150.0)
    mitigation_plan: str | None = None


class CapacitySnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    branch_id: str
    window_label: str
    licensed_beds: int
    staffed_beds: int
    surge_reserve_beds: int
    projected_occupancy_pct: float
    surge_alert_level: str


class DRDrillCreate(BaseModel):
    drill_code: str = Field(min_length=3, max_length=40)
    scenario_type: Literal["ransomware_isolation", "power_failover", "db_restore_test", "ehr_downtime_paper"]
    rpo_target_minutes: int = Field(ge=1, le=1440)
    rto_target_minutes: int = Field(ge=1, le=2880)
    achieved_rpo_minutes: int = Field(ge=0, le=10080)
    achieved_rto_minutes: int = Field(ge=0, le=10080)
    findings_summary: str | None = None


class DRDrillResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    drill_code: str
    scenario_type: str
    rpo_target_minutes: int
    rto_target_minutes: int
    achieved_rpo_minutes: int
    achieved_rto_minutes: int
    outcome: str
    executed_at: datetime


@router.post("/protocols", response_model=ProtocolResponse, status_code=status.HTTP_201_CREATED)
def create_protocol(
    payload: ProtocolCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ProtocolResponse:
    created = ContinuityProtocolsService(db).create_protocol(principal, **payload.model_dump())
    return ProtocolResponse.model_validate(created)


@router.post("/protocols/{protocol_id}/approve", response_model=ProtocolResponse)
def approve_protocol(
    protocol_id: str,
    effective_date: date | None = None,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> ProtocolResponse:
    approved = ContinuityProtocolsService(db).approve_protocol(
        principal,
        protocol_id,
        effective_date=effective_date,
    )
    return ProtocolResponse.model_validate(approved)


@router.get("/protocols", response_model=list[ProtocolResponse])
def list_protocols(
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[ProtocolResponse]:
    items = ContinuityProtocolsService(db).list_protocols(principal.organization_id)
    return [ProtocolResponse.model_validate(p) for p in items]


@router.post("/referrals", response_model=ReferralResponse, status_code=status.HTTP_201_CREATED)
def create_referral(
    payload: ReferralCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ReferralResponse:
    created = ContinuityProtocolsService(db).create_referral(principal, **payload.model_dump())
    return ReferralResponse.model_validate(created)


@router.post("/referrals/{referral_id}/status", response_model=ReferralResponse)
def update_referral_status(
    referral_id: str,
    payload: ReferralStatusUpdate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> ReferralResponse:
    updated = ContinuityProtocolsService(db).update_referral_status(
        principal,
        referral_id,
        **payload.model_dump(),
    )
    return ReferralResponse.model_validate(updated)


@router.post("/capacity-plans", response_model=CapacitySnapshotResponse, status_code=status.HTTP_201_CREATED)
def create_capacity_snapshot(
    payload: CapacitySnapshotCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("bed:write")),
    db: Session = Depends(get_db),
) -> CapacitySnapshotResponse:
    snap = ContinuityProtocolsService(db).create_capacity_snapshot(principal, **payload.model_dump())
    return CapacitySnapshotResponse.model_validate(snap)


@router.post("/dr-drills", response_model=DRDrillResponse, status_code=status.HTTP_201_CREATED)
def record_dr_drill(
    payload: DRDrillCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> DRDrillResponse:
    drill = ContinuityProtocolsService(db).record_dr_drill(principal, **payload.model_dump())
    return DRDrillResponse.model_validate(drill)


@router.get("/referrals", response_model=list[ReferralResponse])
def list_referrals(
    status_filter: str | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[ReferralResponse]:
    rows = ContinuityProtocolsService(db).list_referrals(principal.organization_id, status_filter=status_filter)
    return [ReferralResponse.model_validate(r) for r in rows]


@router.get("/summary")
def get_continuity_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> dict:
    return ContinuityProtocolsService(db).get_continuity_summary(principal.organization_id)
