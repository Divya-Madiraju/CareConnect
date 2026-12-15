"""Doctor profiles, availability schedules, appointments, and waiting list models."""

from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class DoctorProfile(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Clinical practitioner profile linked to a user and department."""

    __tablename__ = "doctor_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "license_number", name="uq_doctors_org_license"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    license_number: Mapped[str] = mapped_column(String(80), nullable=False)
    specialization: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    qualifications: Mapped[str | None] = mapped_column(String(255), nullable=True)
    consultation_duration_minutes: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    consultation_fee: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)
    is_accepting_appointments: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DoctorSchedule(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
):
    """Recurring weekly availability block for a doctor."""

    __tablename__ = "doctor_schedules"

    doctor_id: Mapped[str] = mapped_column(
        ForeignKey("doctor_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False, index=True)  # 0=Monday .. 6=Sunday
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Appointment(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Patient appointment linked to doctor, department, branch, and encounter lifecycle."""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("organization_id", "appointment_number", name="uq_appointments_org_num"),
    )

    appointment_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    appointment_type: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="booked", nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rescheduled_from_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class WaitingListEntry(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
):
    """Appointment waiting list entry when preferred slots are full."""

    __tablename__ = "appointment_waiting_list"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    preferred_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(24), default="routine", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="waiting", nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
