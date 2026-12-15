"""Hospital operations models: wards, rooms, beds, admissions, transfers, nursing, and emergency triage."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class Ward(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "wards"
    __table_args__ = (UniqueConstraint("branch_id", "code", name="uq_wards_branch_code"),)

    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id: Mapped[str | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    ward_type: Mapped[str] = mapped_column(String(40), default="general", nullable=False)
    floor_number: Mapped[str | None] = mapped_column(String(24), nullable=True)


class Room(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "rooms"

    ward_id: Mapped[str] = mapped_column(ForeignKey("wards.id", ondelete="CASCADE"), nullable=False, index=True)
    room_number: Mapped[str] = mapped_column(String(40), nullable=False)
    room_type: Mapped[str] = mapped_column(String(40), default="standard", nullable=False)


class Bed(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "beds"
    __table_args__ = (UniqueConstraint("room_id", "bed_number", name="uq_beds_room_num"),)

    ward_id: Mapped[str] = mapped_column(ForeignKey("wards.id", ondelete="CASCADE"), nullable=False, index=True)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True)
    bed_number: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="available", nullable=False, index=True)
    current_admission_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class Admission(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    __tablename__ = "admissions"

    admission_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    admitting_doctor_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False)
    ward_id: Mapped[str] = mapped_column(ForeignKey("wards.id", ondelete="RESTRICT"), nullable=False)
    bed_id: Mapped[str | None] = mapped_column(ForeignKey("beds.id", ondelete="SET NULL"), nullable=True, index=True)
    admission_type: Mapped[str] = mapped_column(String(32), default="elective", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="requested", nullable=False, index=True)
    admitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    admission_reason: Mapped[str] = mapped_column(Text, nullable=False)
    discharge_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    discharge_approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class PatientTransfer(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "patient_transfers"

    admission_id: Mapped[str] = mapped_column(ForeignKey("admissions.id", ondelete="CASCADE"), nullable=False, index=True)
    from_bed_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    to_bed_id: Mapped[str] = mapped_column(String(36), nullable=False)
    transferred_by: Mapped[str] = mapped_column(String(36), nullable=False)
    transferred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)


class NursingAssignment(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "nursing_assignments"

    nurse_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    ward_id: Mapped[str] = mapped_column(ForeignKey("wards.id", ondelete="CASCADE"), nullable=False)
    shift_label: Mapped[str] = mapped_column(String(32), nullable=False)  # morning, evening, night
    shift_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    shift_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class NursingNote(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "nursing_notes"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    admission_id: Mapped[str | None] = mapped_column(ForeignKey("admissions.id", ondelete="SET NULL"), nullable=True)
    author_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    shift_label: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)


class EmergencyEncounter(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Emergency intake & triage; never blocked by missing registration or billing."""

    __tablename__ = "emergency_encounters"

    triage_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str | None] = mapped_column(ForeignKey("patients.id", ondelete="SET NULL"), nullable=True, index=True)
    unregistered_patient_alias: Mapped[str | None] = mapped_column(String(160), nullable=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    triage_level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)  # 1=Resuscitation .. 5=Non-urgent
    chief_complaint: Mapped[str] = mapped_column(String(255), nullable=False)
    assigned_clinician_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="triaged", nullable=False, index=True)
    arrived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    disposition: Mapped[str | None] = mapped_column(String(40), nullable=True)
    timeline_json: Mapped[str | None] = mapped_column(Text, nullable=True)
