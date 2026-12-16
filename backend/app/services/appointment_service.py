"""Appointment scheduling, slot generation, conflict detection, and waitlist service."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ResourceNotFoundError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.appointment import (
    Appointment,
    DoctorProfile,
    DoctorSchedule,
    WaitingListEntry,
)
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.appointment import (
    AppointmentCancelRequest,
    AppointmentCreate,
    AppointmentRescheduleRequest,
    AvailableSlotResponse,
    DoctorProfileCreate,
    DoctorScheduleCreate,
    WaitlistCreate,
)
from backend.app.services.audit_service import AuditService

ACTIVE_APPOINTMENT_STATUSES = {"booked", "confirmed", "checked_in", "in_consultation"}


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AppointmentService:
    """Manages doctor schedules, conflict-safe booking, lifecycle transitions, and waitlists."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.doctor_repo = TenantScopedRepository(DoctorProfile, session)
        self.appointment_repo = TenantScopedRepository(Appointment, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def create_doctor_profile(
        self,
        principal: AuthenticatedPrincipal,
        payload: DoctorProfileCreate,
    ) -> DoctorProfile:
        existing = self.session.scalar(
            select(DoctorProfile).where(
                DoctorProfile.organization_id == principal.organization_id,
                DoctorProfile.license_number == payload.license_number,
                DoctorProfile.is_deleted.is_(False),
            )
        )
        if existing is not None:
            raise ValidationConflictError("Doctor license number already registered in organization.")

        doctor = DoctorProfile(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            **payload.model_dump(),
        )
        return self.doctor_repo.create(doctor)

    def list_doctors(
        self,
        organization_id: str,
        *,
        department_id: str | None = None,
    ) -> list[DoctorProfile]:
        stmt = select(DoctorProfile).where(
            DoctorProfile.organization_id == organization_id,
            DoctorProfile.is_deleted.is_(False),
        )
        if department_id:
            stmt = stmt.where(DoctorProfile.department_id == department_id)
        return list(self.session.scalars(stmt.order_by(DoctorProfile.full_name)).all())

    def add_schedule(
        self,
        principal: AuthenticatedPrincipal,
        doctor_id: str,
        payload: DoctorScheduleCreate,
    ) -> DoctorSchedule:
        doctor = self.doctor_repo.get_by_id(doctor_id, principal.organization_id)
        if payload.end_time <= payload.start_time:
            raise ValidationConflictError("Schedule end_time must be after start_time.")

        schedule = DoctorSchedule(
            organization_id=principal.organization_id,
            doctor_id=doctor.id,
            day_of_week=payload.day_of_week,
            start_time=payload.start_time,
            end_time=payload.end_time,
            slot_duration_minutes=payload.slot_duration_minutes,
        )
        self.session.add(schedule)
        self.session.flush()
        self.session.refresh(schedule)
        return schedule

    def get_slots_for_date(
        self,
        organization_id: str,
        doctor_id: str,
        target_date: date,
    ) -> list[AvailableSlotResponse]:
        doctor = self.doctor_repo.get_by_id(doctor_id, organization_id)
        weekday = target_date.weekday()
        schedules = self.session.scalars(
            select(DoctorSchedule).where(
                DoctorSchedule.doctor_id == doctor.id,
                DoctorSchedule.day_of_week == weekday,
                DoctorSchedule.is_active.is_(True),
            )
        ).all()

        day_start = datetime.combine(target_date, datetime.min.time(), tzinfo=timezone.utc)
        day_end = day_start + timedelta(days=1)
        existing = self.session.scalars(
            select(Appointment).where(
                Appointment.organization_id == organization_id,
                Appointment.doctor_id == doctor.id,
                Appointment.is_deleted.is_(False),
                Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
                Appointment.scheduled_start >= day_start,
                Appointment.scheduled_start < day_end,
            )
        ).all()
        busy_ranges = [(_as_utc(a.scheduled_start), _as_utc(a.scheduled_end)) for a in existing]

        slots: list[AvailableSlotResponse] = []
        for sched in schedules:
            cursor = datetime.combine(target_date, sched.start_time, tzinfo=timezone.utc)
            block_end = datetime.combine(target_date, sched.end_time, tzinfo=timezone.utc)
            delta = timedelta(minutes=sched.slot_duration_minutes)
            while cursor + delta <= block_end:
                slot_end = cursor + delta
                overlaps = any(cursor < b_end and slot_end > b_start for b_start, b_end in busy_ranges)
                slots.append(AvailableSlotResponse(start=cursor, end=slot_end, is_available=not overlaps))
                cursor = slot_end
        return slots

    def _assert_no_doctor_conflict(
        self,
        organization_id: str,
        doctor_id: str,
        start: datetime,
        end: datetime,
        *,
        exclude_appointment_id: str | None = None,
    ) -> None:
        appointments = self.session.scalars(
            select(Appointment).where(
                Appointment.organization_id == organization_id,
                Appointment.doctor_id == doctor_id,
                Appointment.is_deleted.is_(False),
                Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
            )
        ).all()
        for existing in appointments:
            if exclude_appointment_id and existing.id == exclude_appointment_id:
                continue
            ex_start = _as_utc(existing.scheduled_start)
            ex_end = _as_utc(existing.scheduled_end)
            if start < ex_end and end > ex_start:
                raise ValidationConflictError(
                    "Doctor already has a conflicting appointment in this time window.",
                    details={"conflicting_appointment_id": existing.id},
                )

    def book_appointment(
        self,
        principal: AuthenticatedPrincipal,
        payload: AppointmentCreate,
    ) -> Appointment:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        doctor = self.doctor_repo.get_by_id(payload.doctor_id, principal.organization_id)
        if not doctor.is_accepting_appointments:
            raise ValidationConflictError("Doctor is currently not accepting appointments.")

        start = _as_utc(payload.scheduled_start)
        end = start + timedelta(minutes=doctor.consultation_duration_minutes)

        if payload.appointment_type != "walk_in":
            weekday = start.weekday()
            schedules = self.session.scalars(
                select(DoctorSchedule).where(
                    DoctorSchedule.doctor_id == doctor.id,
                    DoctorSchedule.day_of_week == weekday,
                    DoctorSchedule.is_active.is_(True),
                )
            ).all()
            if schedules:
                within_window = any(
                    s.start_time <= start.time() and end.time() <= s.end_time
                    for s in schedules
                )
                if not within_window:
                    raise ValidationConflictError("Requested time falls outside the doctor's configured schedule.")

        self._assert_no_doctor_conflict(principal.organization_id, doctor.id, start, end)

        appt = Appointment(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            appointment_number=f"APT-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            doctor_id=doctor.id,
            department_id=doctor.department_id,
            branch_id=doctor.branch_id,
            scheduled_start=start,
            scheduled_end=end,
            appointment_type=payload.appointment_type,
            status="booked",
            reason=payload.reason,
            notes=payload.notes,
        )
        created = self.appointment_repo.create(appt)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="APPOINTMENT_BOOKED",
            resource_type="Appointment",
            resource_id=created.id,
            details={"doctor_id": doctor.id, "patient_id": patient.id},
        )
        return created

    def transition_status(
        self,
        principal: AuthenticatedPrincipal,
        appointment_id: str,
        *,
        new_status: str,
        cancel_reason: str | None = None,
    ) -> Appointment:
        appt = self.appointment_repo.get_by_id(appointment_id, principal.organization_id)
        appt.status = new_status
        if cancel_reason:
            appt.cancelled_reason = cancel_reason
        appt.updated_by = principal.user_id
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action=f"APPOINTMENT_{new_status.upper()}",
            resource_type="Appointment",
            resource_id=appt.id,
        )
        return appt

    def reschedule_appointment(
        self,
        principal: AuthenticatedPrincipal,
        appointment_id: str,
        payload: AppointmentRescheduleRequest,
    ) -> Appointment:
        old_appt = self.appointment_repo.get_by_id(appointment_id, principal.organization_id)
        doctor = self.doctor_repo.get_by_id(old_appt.doctor_id, principal.organization_id)

        new_start = _as_utc(payload.new_scheduled_start)
        new_end = new_start + timedelta(minutes=doctor.consultation_duration_minutes)
        self._assert_no_doctor_conflict(
            principal.organization_id,
            doctor.id,
            new_start,
            new_end,
            exclude_appointment_id=old_appt.id,
        )

        old_appt.status = "rescheduled"
        old_appt.cancelled_reason = payload.reason or "Rescheduled"
        old_appt.updated_by = principal.user_id

        new_appt = Appointment(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            appointment_number=f"APT-{uuid.uuid4().hex[:8].upper()}",
            patient_id=old_appt.patient_id,
            doctor_id=old_appt.doctor_id,
            department_id=old_appt.department_id,
            branch_id=old_appt.branch_id,
            scheduled_start=new_start,
            scheduled_end=new_end,
            appointment_type=old_appt.appointment_type,
            status="booked",
            reason=old_appt.reason,
            notes=old_appt.notes,
            rescheduled_from_id=old_appt.id,
        )
        created = self.appointment_repo.create(new_appt)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="APPOINTMENT_RESCHEDULED",
            resource_type="Appointment",
            resource_id=created.id,
            details={"previous_id": old_appt.id},
        )
        return created

    def calendar_view(
        self,
        organization_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        doctor_id: str | None = None,
        department_id: str | None = None,
        patient_id: str | None = None,
    ) -> list[Appointment]:
        stmt = select(Appointment).where(
            Appointment.organization_id == organization_id,
            Appointment.is_deleted.is_(False),
        )
        if start:
            stmt = stmt.where(Appointment.scheduled_start >= _as_utc(start))
        if end:
            stmt = stmt.where(Appointment.scheduled_start <= _as_utc(end))
        if doctor_id:
            stmt = stmt.where(Appointment.doctor_id == doctor_id)
        if department_id:
            stmt = stmt.where(Appointment.department_id == department_id)
        if patient_id:
            stmt = stmt.where(Appointment.patient_id == patient_id)
        return list(self.session.scalars(stmt.order_by(Appointment.scheduled_start)).all())

    def join_waitlist(
        self,
        principal: AuthenticatedPrincipal,
        payload: WaitlistCreate,
    ) -> WaitingListEntry:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        doctor = self.doctor_repo.get_by_id(payload.doctor_id, principal.organization_id)
        entry = WaitingListEntry(
            organization_id=principal.organization_id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            department_id=doctor.department_id,
            preferred_date=payload.preferred_date,
            priority=payload.priority,
            notes=payload.notes,
        )
        self.session.add(entry)
        self.session.flush()
        self.session.refresh(entry)
        return entry

    def list_waitlist(self, organization_id: str, *, doctor_id: str | None = None) -> list[WaitingListEntry]:
        stmt = select(WaitingListEntry).where(
            WaitingListEntry.organization_id == organization_id,
            WaitingListEntry.status == "waiting",
        )
        if doctor_id:
            stmt = stmt.where(WaitingListEntry.doctor_id == doctor_id)
        return list(self.session.scalars(stmt.order_by(WaitingListEntry.preferred_date)).all())

    def get_availability_matrix(
        self,
        organization_id: str,
        target_date: date,
        *,
        department_id: str | None = None,
    ) -> list[dict]:
        """Aggregate slot availability across all accepting doctors for a target date."""
        doctors = self.list_doctors(organization_id, department_id=department_id)
        matrix: list[dict] = []
        for doc in doctors:
            if not doc.is_accepting_appointments:
                continue
            slots = self.get_slots_for_date(organization_id, doc.id, target_date)
            avail = [s for s in slots if s.is_available]
            matrix.append(
                {
                    "doctor_id": doc.id,
                    "doctor_name": doc.full_name,
                    "specialization": doc.specialization,
                    "department_id": doc.department_id,
                    "total_slots": len(slots),
                    "available_slots": len(avail),
                    "first_available_start": avail[0].start if avail else None,
                }
            )
        return matrix

    def promote_waitlist_entry(
        self,
        principal: AuthenticatedPrincipal,
        waitlist_id: str,
        *,
        scheduled_start: datetime,
        reason: str | None = None,
    ) -> Appointment:
        """Promote a waiting list entry into a conflict-safe booked appointment."""
        waitlist_repo = TenantScopedRepository(WaitingListEntry, self.session)
        entry = waitlist_repo.get_by_id(waitlist_id, principal.organization_id)
        if entry.status != "waiting":
            raise ValidationConflictError("Only waiting list entries with status 'waiting' can be promoted.")

        appt = self.book_appointment(
            principal,
            AppointmentCreate(
                patient_id=entry.patient_id,
                doctor_id=entry.doctor_id,
                scheduled_start=scheduled_start,
                appointment_type="scheduled",
                reason=reason or "Promoted from waitlist",
                notes=entry.notes,
            ),
        )
        entry.status = "booked"
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="WAITLIST_ENTRY_PROMOTED",
            resource_type="WaitingListEntry",
            resource_id=entry.id,
            details={"appointment_id": appt.id},
        )
        return appt
