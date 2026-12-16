"""Advanced enterprise healthcare models: telemedicine, blood bank, radiology, surgery, equipment, and quality."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class TelemedicineSession(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "telemedicine_sessions"

    session_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False)
    appointment_id: Mapped[str | None] = mapped_column(ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    provider_mode: Mapped[str] = mapped_column(String(32), default="local_demo", nullable=False)
    join_room_token: Mapped[str] = mapped_column(String(120), nullable=False)
    patient_consent_captured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    identity_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BloodUnit(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "blood_bank_units"

    unit_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    blood_group: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    component_type: Mapped[str] = mapped_column(String(40), default="packed_rbc", nullable=False)
    collected_on: Mapped[date] = mapped_column(Date, nullable=False)
    expires_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    storage_location: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="available", nullable=False, index=True)  # available, reserved, issued, expired
    compatibility_verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    issued_to_patient_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ImagingOrder(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "radiology_orders"

    order_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    ordered_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    modality: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # XRAY, CT, MRI, US
    body_part: Mapped[str] = mapped_column(String(100), nullable=False)
    clinical_indication: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ordered", nullable=False, index=True)
    assigned_radiologist_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    assigned_technician_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acquired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    preliminary_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transition_history: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    examination_technique: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_findings: Mapped[str | None] = mapped_column(Text, nullable=True)
    impression: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendations: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class SurgerySchedule(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "surgery_schedules"

    surgery_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    lead_surgeon_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False)
    theatre_room: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    procedure_name: Mapped[str] = mapped_column(String(200), nullable=False)
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False)


class MedicalEquipment(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "medical_equipment"

    asset_tag: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="operational", nullable=False)  # operational, maintenance, out_of_service
    next_calibration_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class SafetyIncidentReport(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "quality_safety_incidents"

    incident_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(60), nullable=False)  # medication_near_miss, fall, infection_control, equipment_fault
    severity: Mapped[str] = mapped_column(String(24), default="moderate", nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reported_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    corrective_action: Mapped[str | None] = mapped_column(Text, nullable=True)
