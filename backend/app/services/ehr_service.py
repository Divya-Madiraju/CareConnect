"""EHR clinical documentation service with non-destructive note versioning."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ResourceNotFoundError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.appointment import Appointment, DoctorProfile
from backend.app.models.ehr import (
    Allergy,
    ClinicalNote,
    Condition,
    Encounter,
    Immunization,
    VitalSign,
)
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.ehr import (
    AllergyCreate,
    AllergyResponse,
    ClinicalNoteCreate,
    ClinicalNoteResponse,
    ClinicalNoteRevisionCreate,
    ConditionCreate,
    ConditionResponse,
    EncounterCompleteRequest,
    EncounterCreate,
    EncounterResponse,
    ImmunizationCreate,
    ImmunizationResponse,
    LongitudinalRecordResponse,
    VitalSignCreate,
    VitalSignResponse,
)
from backend.app.services.audit_service import AuditService


class EhrService:
    """Handles encounters, versioned clinical notes, allergies, conditions, vitals, and immunizations."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.doctor_repo = TenantScopedRepository(DoctorProfile, session)
        self.encounter_repo = TenantScopedRepository(Encounter, session)
        self.audit = AuditService(session)

    def start_encounter(self, principal: AuthenticatedPrincipal, payload: EncounterCreate) -> Encounter:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        doctor = self.doctor_repo.get_by_id(payload.doctor_id, principal.organization_id)

        if payload.appointment_id:
            appt = TenantScopedRepository(Appointment, self.session).get_by_id(
                payload.appointment_id, principal.organization_id
            )
            appt.status = "in_consultation"

        encounter = Encounter(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            encounter_number=f"ENC-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            doctor_id=doctor.id,
            department_id=doctor.department_id,
            appointment_id=payload.appointment_id,
            encounter_class=payload.encounter_class,
            status="in_progress",
            chief_complaint=payload.chief_complaint,
            started_at=datetime.now(timezone.utc),
        )
        created = self.encounter_repo.create(encounter)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="ENCOUNTER_STARTED",
            resource_type="Encounter",
            resource_id=created.id,
            details={"patient_id": patient.id},
        )
        return created

    def complete_encounter(
        self,
        principal: AuthenticatedPrincipal,
        encounter_id: str,
        payload: EncounterCompleteRequest,
    ) -> Encounter:
        encounter = self.encounter_repo.get_by_id(encounter_id, principal.organization_id)
        encounter.status = "completed"
        encounter.ended_at = datetime.now(timezone.utc)
        encounter.follow_up_instructions = payload.follow_up_instructions
        encounter.updated_by = principal.user_id

        if encounter.appointment_id:
            appt = self.session.get(Appointment, encounter.appointment_id)
            if appt is not None:
                appt.status = "completed"

        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="ENCOUNTER_COMPLETED",
            resource_type="Encounter",
            resource_id=encounter.id,
        )
        return encounter

    def create_clinical_note(
        self,
        principal: AuthenticatedPrincipal,
        payload: ClinicalNoteCreate,
    ) -> ClinicalNote:
        encounter = self.encounter_repo.get_by_id(payload.encounter_id, principal.organization_id)
        now = datetime.now(timezone.utc)
        note = ClinicalNote(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            note_group_id=str(uuid.uuid4()),
            encounter_id=encounter.id,
            patient_id=encounter.patient_id,
            author_user_id=principal.user_id,
            note_type=payload.note_type,
            subjective=payload.subjective,
            objective=payload.objective,
            assessment=payload.assessment,
            plan=payload.plan,
            content=payload.content,
            version_number=1,
            is_current_version=True,
            previous_version_id=None,
            is_signed=payload.sign_immediately,
            signed_at=now if payload.sign_immediately else None,
        )
        self.session.add(note)
        self.session.flush()
        self.session.refresh(note)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_NOTE_CREATED",
            resource_type="ClinicalNote",
            resource_id=note.id,
            details={"version": 1, "note_group_id": note.note_group_id},
        )
        return note

    def revise_clinical_note(
        self,
        principal: AuthenticatedPrincipal,
        note_group_id: str,
        payload: ClinicalNoteRevisionCreate,
    ) -> ClinicalNote:
        """Append a new immutable clinical note version without overwriting history."""
        current = self.session.scalar(
            select(ClinicalNote).where(
                ClinicalNote.organization_id == principal.organization_id,
                ClinicalNote.note_group_id == note_group_id,
                ClinicalNote.is_current_version.is_(True),
            )
        )
        if current is None:
            raise ResourceNotFoundError("Clinical note group not found.")

        current.is_current_version = False
        now = datetime.now(timezone.utc)
        revision = ClinicalNote(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            note_group_id=current.note_group_id,
            encounter_id=current.encounter_id,
            patient_id=current.patient_id,
            author_user_id=principal.user_id,
            note_type=current.note_type,
            subjective=payload.subjective,
            objective=payload.objective,
            assessment=payload.assessment,
            plan=payload.plan,
            content=payload.content,
            version_number=current.version_number + 1,
            is_current_version=True,
            previous_version_id=current.id,
            is_signed=payload.sign_immediately,
            signed_at=now if payload.sign_immediately else None,
        )
        self.session.add(revision)
        self.session.flush()
        self.session.refresh(revision)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_NOTE_REVISED",
            resource_type="ClinicalNote",
            resource_id=revision.id,
            details={"version": revision.version_number, "previous_version_id": current.id},
        )
        return revision

    def list_note_versions(self, organization_id: str, note_group_id: str) -> list[ClinicalNote]:
        rows = self.session.scalars(
            select(ClinicalNote)
            .where(
                ClinicalNote.organization_id == organization_id,
                ClinicalNote.note_group_id == note_group_id,
            )
            .order_by(ClinicalNote.version_number.asc())
        ).all()
        if not rows:
            raise ResourceNotFoundError("Clinical note history not found.")
        return list(rows)

    def add_allergy(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: AllergyCreate,
    ) -> Allergy:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        allergy = Allergy(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            patient_id=patient.id,
            **payload.model_dump(),
        )
        self.session.add(allergy)
        self.session.flush()
        self.session.refresh(allergy)
        return allergy

    def add_condition(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: ConditionCreate,
    ) -> Condition:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        condition = Condition(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            patient_id=patient.id,
            **payload.model_dump(),
        )
        self.session.add(condition)
        self.session.flush()
        self.session.refresh(condition)
        return condition

    def record_vitals(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: VitalSignCreate,
    ) -> VitalSign:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        vital = VitalSign(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            patient_id=patient.id,
            recorded_at=datetime.now(timezone.utc),
            **payload.model_dump(),
        )
        self.session.add(vital)
        self.session.flush()
        self.session.refresh(vital)
        return vital

    def add_immunization(
        self,
        principal: AuthenticatedPrincipal,
        patient_id: str,
        payload: ImmunizationCreate,
    ) -> Immunization:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        imm = Immunization(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            patient_id=patient.id,
            **payload.model_dump(),
        )
        self.session.add(imm)
        self.session.flush()
        self.session.refresh(imm)
        return imm

    def get_longitudinal_record(self, organization_id: str, patient_id: str) -> LongitudinalRecordResponse:
        patient = self.patient_repo.get_by_id(patient_id, organization_id)

        encounters = self.session.scalars(
            select(Encounter)
            .where(Encounter.organization_id == organization_id, Encounter.patient_id == patient.id)
            .order_by(desc(Encounter.started_at))
        ).all()
        notes = self.session.scalars(
            select(ClinicalNote)
            .where(
                ClinicalNote.organization_id == organization_id,
                ClinicalNote.patient_id == patient.id,
                ClinicalNote.is_current_version.is_(True),
            )
            .order_by(desc(ClinicalNote.created_at))
        ).all()
        allergies = self.session.scalars(
            select(Allergy)
            .where(Allergy.organization_id == organization_id, Allergy.patient_id == patient.id, Allergy.is_deleted.is_(False))
        ).all()
        conditions = self.session.scalars(
            select(Condition)
            .where(Condition.organization_id == organization_id, Condition.patient_id == patient.id, Condition.is_deleted.is_(False))
        ).all()
        vitals = self.session.scalars(
            select(VitalSign)
            .where(VitalSign.organization_id == organization_id, VitalSign.patient_id == patient.id)
            .order_by(desc(VitalSign.recorded_at))
        ).all()
        immunizations = self.session.scalars(
            select(Immunization)
            .where(Immunization.organization_id == organization_id, Immunization.patient_id == patient.id)
            .order_by(desc(Immunization.administered_on))
        ).all()

        return LongitudinalRecordResponse(
            patient_id=patient.id,
            encounters=[EncounterResponse.model_validate(e) for e in encounters],
            current_notes=[ClinicalNoteResponse.model_validate(n) for n in notes],
            allergies=[AllergyResponse.model_validate(a) for a in allergies],
            conditions=[ConditionResponse.model_validate(c) for c in conditions],
            vitals=[VitalSignResponse.model_validate(v) for v in vitals],
            immunizations=[ImmunizationResponse.model_validate(i) for i in immunizations],
        )
