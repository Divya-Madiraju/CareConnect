"""Medical records archiving, healthcare workforce, and quality accreditation API routes."""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.governance import (
    AccreditationChecklistItem,
    MedicalRecordArchive,
    StaffCredential,
    WorkforceShiftLog,
)
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository

router = APIRouter(prefix="/governance", tags=["archiving-workforce-quality"])


class ArchiveCreate(BaseModel):
    patient_id: str
    record_category: str = Field(min_length=2, max_length=60)
    retention_years: int = Field(default=7, ge=1, le=50)
    legal_hold: bool = False
    payload_summary: str = Field(min_length=3)


class ArchiveResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    archive_code: str
    patient_id: str
    retention_until: date
    legal_hold: bool
    checksum_sha256: str


class CredentialCreate(BaseModel):
    user_id: str
    credential_type: Literal["medical_license", "nursing_reg", "pharmacy_reg", "bls_acls"]
    license_number: str = Field(min_length=3, max_length=80)
    issuing_authority: str = Field(min_length=2, max_length=160)
    expires_on: date


class ShiftLogCreate(BaseModel):
    user_id: str
    branch_id: str
    week_start_date: date
    scheduled_hours: float = Field(gt=0, le=100)


class AccreditationCreate(BaseModel):
    framework: Literal["NABH", "JCI", "ISO9001"] = "NABH"
    standard_code: str = Field(min_length=2, max_length=40)
    chapter_title: str = Field(min_length=2, max_length=160)
    compliance_status: Literal["compliant", "partial", "non_compliant"] = "partial"
    evidence_summary: str | None = None


@router.post("/archive", response_model=ArchiveResponse, status_code=status.HTTP_201_CREATED)
def archive_patient_record(
    payload: ArchiveCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> ArchiveResponse:
    TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    code = f"ARC-{uuid.uuid4().hex[:8].upper()}"
    digest = hashlib.sha256(payload.payload_summary.encode("utf-8")).hexdigest()
    rec = MedicalRecordArchive(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        archive_code=code,
        patient_id=payload.patient_id,
        record_category=payload.record_category,
        retention_until=date.today() + timedelta(days=365 * payload.retention_years),
        legal_hold=payload.legal_hold,
        checksum_sha256=digest,
        storage_uri=f"archive://{principal.organization_id}/{code}.bundle",
        archived_at=datetime.now(timezone.utc),
    )
    db.add(rec)
    db.flush()
    db.refresh(rec)
    return ArchiveResponse.model_validate(rec)


@router.delete("/archive/{archive_id}", status_code=status.HTTP_204_NO_CONTENT)
def purge_archived_record(
    archive_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> None:
    rec = TenantScopedRepository(MedicalRecordArchive, db).get_by_id(archive_id, principal.organization_id)
    if rec.legal_hold or rec.retention_until > date.today():
        raise ValidationConflictError("Record is protected by active retention period or legal hold.")
    db.delete(rec)
    db.flush()


@router.post("/workforce/credentials", status_code=status.HTTP_201_CREATED)
def register_credential(
    payload: CredentialCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("staff:write")),
    db: Session = Depends(get_db),
) -> dict:
    cred = StaffCredential(organization_id=principal.organization_id, created_by=principal.user_id, **payload.model_dump())
    db.add(cred)
    db.flush()
    db.refresh(cred)
    return {"id": cred.id, "expires_on": cred.expires_on.isoformat()}


@router.get("/workforce/credentials/expiring")
def list_expiring_credentials(
    within_days: int = Query(default=60, ge=1, le=365),
    principal: AuthenticatedPrincipal = Depends(require_permissions("staff:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    cutoff = date.today() + timedelta(days=within_days)
    rows = db.scalars(
        select(StaffCredential).where(
            StaffCredential.organization_id == principal.organization_id,
            StaffCredential.expires_on <= cutoff,
        )
    ).all()
    return [{"id": r.id, "user_id": r.user_id, "credential_type": r.credential_type, "expires_on": r.expires_on.isoformat()} for r in rows]


@router.post("/workforce/shifts", status_code=status.HTTP_201_CREATED)
def log_workforce_shift(
    payload: ShiftLogCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("staff:write")),
    db: Session = Depends(get_db),
) -> dict:
    overtime = max(0.0, round(payload.scheduled_hours - 40.0, 2))
    fatigue = payload.scheduled_hours > 48.0
    row = WorkforceShiftLog(
        organization_id=principal.organization_id,
        overtime_hours=overtime,
        fatigue_alert=fatigue,
        **payload.model_dump(),
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return {"id": row.id, "overtime_hours": overtime, "fatigue_alert": fatigue}


@router.post("/quality/accreditation", status_code=status.HTTP_201_CREATED)
def add_accreditation_item(
    payload: AccreditationCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> dict:
    points = 10 if payload.compliance_status == "compliant" else (5 if payload.compliance_status == "partial" else 0)
    item = AccreditationChecklistItem(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        score_points=points,
        **payload.model_dump(),
    )
    db.add(item)
    db.flush()
    db.refresh(item)
    return {"id": item.id, "standard_code": item.standard_code, "score_points": points}


@router.get("/quality/accreditation/readiness")
def accreditation_readiness_summary(
    framework: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(AccreditationChecklistItem).where(
        AccreditationChecklistItem.organization_id == principal.organization_id
    )
    if framework:
        stmt = stmt.where(AccreditationChecklistItem.framework == framework)
    rows = db.scalars(stmt).all()
    total = len(rows)
    max_points = total * 10
    earned = sum(r.score_points for r in rows)
    pct = round((earned / max_points) * 100.0, 2) if max_points else 0.0
    gaps = [
        {"standard_code": r.standard_code, "chapter_title": r.chapter_title, "compliance_status": r.compliance_status}
        for r in rows
        if r.compliance_status != "compliant"
    ]
    return {
        "total_items": total,
        "earned_points": earned,
        "max_points": max_points,
        "readiness_percent": pct,
        "non_compliant_or_partial_gaps": gaps,
    }


@router.get("/workforce/shifts/fatigue-summary")
def workforce_fatigue_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("staff:read")),
    db: Session = Depends(get_db),
) -> dict:
    rows = list(
        db.scalars(
            select(WorkforceShiftLog).where(WorkforceShiftLog.organization_id == principal.organization_id)
        ).all()
    )
    fatigue_logs = [r for r in rows if r.fatigue_alert]
    return {
        "total_shift_logs": len(rows),
        "fatigue_alert_count": len(fatigue_logs),
        "total_overtime_hours": round(sum(float(r.overtime_hours) for r in rows), 2),
        "flagged_user_ids": sorted({r.user_id for r in fatigue_logs}),
    }
