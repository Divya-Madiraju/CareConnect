"""Hospital operations service for beds, admissions, transfers, discharges, nursing, and emergency triage."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.operations import (
    Admission,
    Bed,
    EmergencyEncounter,
    NursingAssignment,
    NursingNote,
    PatientTransfer,
    Room,
    Ward,
)
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.operations import (
    AdmissionCreate,
    AdmissionResponse,
    AdmissionTransferRequest,
    BedCreate,
    DischargeRequest,
    EmergencyDispositionRequest,
    EmergencyIntakeCreate,
    NursingAssignmentCreate,
    NursingNoteCreate,
    RoomCreate,
    WardCreate,
)
from backend.app.services.audit_service import AuditService


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class OperationsService:
    """Manages inpatient beds, admissions, transfers, nursing workflows, and emergency triage."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.ward_repo = TenantScopedRepository(Ward, session)
        self.bed_repo = TenantScopedRepository(Bed, session)
        self.admission_repo = TenantScopedRepository(Admission, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def create_ward(self, principal: AuthenticatedPrincipal, payload: WardCreate) -> Ward:
        return self.ward_repo.create(Ward(organization_id=principal.organization_id, **payload.model_dump()))

    def create_room(self, principal: AuthenticatedPrincipal, payload: RoomCreate) -> Room:
        self.ward_repo.get_by_id(payload.ward_id, principal.organization_id)
        room = Room(organization_id=principal.organization_id, **payload.model_dump())
        self.session.add(room)
        self.session.flush()
        self.session.refresh(room)
        return room

    def create_bed(self, principal: AuthenticatedPrincipal, payload: BedCreate) -> Bed:
        self.ward_repo.get_by_id(payload.ward_id, principal.organization_id)
        return self.bed_repo.create(Bed(organization_id=principal.organization_id, **payload.model_dump()))

    def list_available_beds(self, organization_id: str, *, ward_id: str | None = None) -> list[Bed]:
        stmt = select(Bed).where(
            Bed.organization_id == organization_id,
            Bed.is_deleted.is_(False),
            Bed.status == "available",
        )
        if ward_id:
            stmt = stmt.where(Bed.ward_id == ward_id)
        return list(self.session.scalars(stmt).all())

    def admit_patient(self, principal: AuthenticatedPrincipal, payload: AdmissionCreate) -> Admission:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        bed = self.bed_repo.get_by_id(payload.bed_id, principal.organization_id)
        if bed.status != "available":
            raise ValidationConflictError("Selected bed is not available for admission.")

        now = datetime.now(timezone.utc)
        admission = Admission(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            admission_number=f"ADM-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            admitting_doctor_id=payload.admitting_doctor_id,
            ward_id=payload.ward_id,
            bed_id=bed.id,
            admission_type=payload.admission_type,
            status="admitted",
            admitted_at=now,
            admission_reason=payload.admission_reason,
        )
        created = self.admission_repo.create(admission)
        bed.status = "occupied"
        bed.current_admission_id = created.id
        self.session.flush()

        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PATIENT_ADMITTED",
            resource_type="Admission",
            resource_id=created.id,
            details={"patient_id": patient.id, "bed_id": bed.id},
        )
        return created

    def transfer_patient(
        self,
        principal: AuthenticatedPrincipal,
        admission_id: str,
        payload: AdmissionTransferRequest,
    ) -> Admission:
        admission = self.admission_repo.get_by_id(admission_id, principal.organization_id)
        if admission.status != "admitted":
            raise ValidationConflictError("Only active admitted patients can be transferred.")

        target_bed = self.bed_repo.get_by_id(payload.to_bed_id, principal.organization_id)
        if target_bed.status != "available":
            raise ValidationConflictError("Target bed is not available.")

        old_bed_id = admission.bed_id
        if old_bed_id:
            old_bed = self.bed_repo.get_by_id(old_bed_id, principal.organization_id)
            old_bed.status = "available"
            old_bed.current_admission_id = None

        target_bed.status = "occupied"
        target_bed.current_admission_id = admission.id
        admission.bed_id = target_bed.id
        admission.ward_id = target_bed.ward_id
        admission.updated_by = principal.user_id

        self.session.add(
            PatientTransfer(
                organization_id=principal.organization_id,
                admission_id=admission.id,
                from_bed_id=old_bed_id,
                to_bed_id=target_bed.id,
                transferred_by=principal.user_id,
                transferred_at=datetime.now(timezone.utc),
                reason=payload.reason,
            )
        )
        self.session.flush()
        return admission

    def discharge_patient(
        self,
        principal: AuthenticatedPrincipal,
        admission_id: str,
        payload: DischargeRequest,
    ) -> AdmissionResponse:
        admission = self.admission_repo.get_by_id(admission_id, principal.organization_id)
        if admission.status != "admitted":
            raise ValidationConflictError("Patient is not currently admitted.")

        now = datetime.now(timezone.utc)
        admission.status = "discharged"
        admission.discharged_at = now
        admission.discharge_summary = payload.discharge_summary
        admission.discharge_approved_by = principal.user_id

        if admission.bed_id:
            bed = self.bed_repo.get_by_id(admission.bed_id, principal.organization_id)
            bed.status = "available"
            bed.current_admission_id = None

        self.session.flush()
        los_hours = None
        if admission.admitted_at:
            los_hours = round((_as_utc(now) - _as_utc(admission.admitted_at)).total_seconds() / 3600.0, 2)

        resp = AdmissionResponse.model_validate(admission)
        resp.length_of_stay_hours = los_hours
        return resp

    def assign_nurse(self, principal: AuthenticatedPrincipal, payload: NursingAssignmentCreate) -> NursingAssignment:
        assignment = NursingAssignment(organization_id=principal.organization_id, **payload.model_dump())
        self.session.add(assignment)
        self.session.flush()
        self.session.refresh(assignment)
        return assignment

    def add_nursing_note(self, principal: AuthenticatedPrincipal, payload: NursingNoteCreate) -> NursingNote:
        note = NursingNote(
            organization_id=principal.organization_id,
            author_user_id=principal.user_id,
            **payload.model_dump(),
        )
        self.session.add(note)
        self.session.flush()
        self.session.refresh(note)
        return note

    def emergency_intake(self, principal: AuthenticatedPrincipal, payload: EmergencyIntakeCreate) -> EmergencyEncounter:
        """Immediate ED intake: succeeds even when patient_id is not yet registered."""
        if not payload.patient_id and not payload.unregistered_patient_alias:
            raise ValidationConflictError("Provide either patient_id or unregistered_patient_alias for ED intake.")

        now = datetime.now(timezone.utc)
        timeline = [{"event": "TRIAGED", "at": now.isoformat(), "triage_level": payload.triage_level, "by": principal.user_id}]
        enc = EmergencyEncounter(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            triage_number=f"ED-{uuid.uuid4().hex[:8].upper()}",
            patient_id=payload.patient_id,
            unregistered_patient_alias=payload.unregistered_patient_alias,
            branch_id=payload.branch_id,
            triage_level=payload.triage_level,
            chief_complaint=payload.chief_complaint,
            assigned_clinician_id=payload.assigned_clinician_id,
            status="triaged",
            arrived_at=now,
            timeline_json=json.dumps(timeline),
        )
        self.session.add(enc)
        self.session.flush()
        self.session.refresh(enc)
        return enc

    def emergency_queue(self, organization_id: str) -> list[EmergencyEncounter]:
        return list(
            self.session.scalars(
                select(EmergencyEncounter)
                .where(
                    EmergencyEncounter.organization_id == organization_id,
                    EmergencyEncounter.disposition.is_(None),
                )
                .order_by(EmergencyEncounter.triage_level.asc(), EmergencyEncounter.arrived_at.asc())
            ).all()
        )

    def set_emergency_disposition(
        self,
        principal: AuthenticatedPrincipal,
        encounter_id: str,
        payload: EmergencyDispositionRequest,
    ) -> EmergencyEncounter:
        enc = TenantScopedRepository(EmergencyEncounter, self.session).get_by_id(
            encounter_id, principal.organization_id
        )
        enc.disposition = payload.disposition
        enc.status = "completed"
        timeline = json.loads(enc.timeline_json or "[]")
        timeline.append(
            {
                "event": "DISPOSITION",
                "disposition": payload.disposition,
                "notes": payload.notes,
                "at": datetime.now(timezone.utc).isoformat(),
                "by": principal.user_id,
            }
        )
        enc.timeline_json = json.dumps(timeline)
        self.session.flush()
        return enc

    def get_bed_occupancy_summary(self, organization_id: str) -> dict:
        """Compute per-ward and overall inpatient bed occupancy percentages."""
        wards = list(
            self.session.scalars(
                select(Ward).where(Ward.organization_id == organization_id, Ward.is_deleted.is_(False))
            ).all()
        )
        beds = list(
            self.session.scalars(
                select(Bed).where(Bed.organization_id == organization_id, Bed.is_deleted.is_(False))
            ).all()
        )

        ward_items: list[dict] = []
        for ward in wards:
            ward_beds = [b for b in beds if b.ward_id == ward.id]
            total = len(ward_beds)
            occupied = sum(1 for b in ward_beds if b.status == "occupied")
            available = sum(1 for b in ward_beds if b.status == "available")
            rate = round((occupied / total) * 100.0, 2) if total > 0 else 0.0
            ward_items.append(
                {
                    "ward_id": ward.id,
                    "ward_name": ward.name,
                    "ward_type": ward.ward_type,
                    "total_beds": total,
                    "occupied_beds": occupied,
                    "available_beds": available,
                    "occupancy_rate_pct": rate,
                }
            )

        total_all = len(beds)
        occupied_all = sum(1 for b in beds if b.status == "occupied")
        available_all = sum(1 for b in beds if b.status == "available")
        overall_rate = round((occupied_all / total_all) * 100.0, 2) if total_all > 0 else 0.0
        return {
            "total_beds": total_all,
            "occupied_beds": occupied_all,
            "available_beds": available_all,
            "overall_occupancy_rate_pct": overall_rate,
            "wards": ward_items,
        }

    def get_emergency_sla_status(
        self,
        organization_id: str,
        *,
        reference_time: datetime | None = None,
    ) -> dict:
        """Evaluate active ED triage encounters against acuity-based waiting SLA budgets."""
        sla_by_level = {1: 5, 2: 15, 3: 30, 4: 60, 5: 120}
        now = _as_utc(reference_time) if reference_time else datetime.now(timezone.utc)
        queue = self.emergency_queue(organization_id)
        items: list[dict] = []
        breached_count = 0
        for enc in queue:
            wait_min = max(0.0, round((now - _as_utc(enc.arrived_at)).total_seconds() / 60.0, 2))
            target = sla_by_level.get(enc.triage_level, 60)
            breached = wait_min > target
            if breached:
                breached_count += 1
            items.append(
                {
                    "encounter_id": enc.id,
                    "triage_number": enc.triage_number,
                    "triage_level": enc.triage_level,
                    "chief_complaint": enc.chief_complaint,
                    "wait_minutes": wait_min,
                    "sla_target_minutes": target,
                    "sla_breached": breached,
                }
            )
        return {
            "active_count": len(items),
            "breached_count": breached_count,
            "items": items,
        }
