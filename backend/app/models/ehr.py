"""Electronic Health Record (EHR) models with non-destructive clinical note versioning."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    VersionedRecordMixin,
)


class Encounter(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Clinical encounter (outpatient consultation, emergency, inpatient, or telemedicine)."""

    __tablename__ = "ehr_encounters"

    encounter_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False)
    appointment_id: Mapped[str | None] = mapped_column(ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True, index=True)
    encounter_class: Mapped[str] = mapped_column(String(32), default="outpatient", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="in_progress", nullable=False, index=True)
    chief_complaint: Mapped[str | None] = mapped_column(String(255), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    follow_up_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)


class ClinicalNote(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
    AuditAttributionMixin,
    VersionedRecordMixin,
):
    """Immutable-history clinical note; revisions append new versions rather than overwriting."""

    __tablename__ = "ehr_clinical_notes"

    note_group_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    author_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    note_type: Mapped[str] = mapped_column(String(40), default="soap", nullable=False)
    subjective: Mapped[str | None] = mapped_column(Text, nullable=True)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessment: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_signed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Allergy(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Recorded patient medication, food, or environmental allergy."""

    __tablename__ = "ehr_allergies"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    substance: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), default="medication", nullable=False)
    severity: Mapped[str] = mapped_column(String(24), default="moderate", nullable=False)
    reaction: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)


class Condition(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Patient diagnosis and active problem list item."""

    __tablename__ = "ehr_conditions"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="SET NULL"), nullable=True)
    icd10_code: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    clinical_status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="confirmed", nullable=False)
    onset_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class VitalSign(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Structured clinical vital sign observation."""

    __tablename__ = "ehr_vital_signs"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="SET NULL"), nullable=True, index=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    heart_rate_bpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    systolic_bp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    diastolic_bp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    respiratory_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spo2_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)


class Immunization(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Patient immunization record."""

    __tablename__ = "ehr_immunizations"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    vaccine_name: Mapped[str] = mapped_column(String(160), nullable=False)
    vaccine_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    dose_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    administered_on: Mapped[date] = mapped_column(Date, nullable=False)
    lot_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
