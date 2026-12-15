"""Clinical workflow automation, SBAR clinical handover, and structured discharge planning models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ClinicalWorkflowTask(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "clinical_workflow_tasks"

    task_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    task_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="SET NULL"), nullable=True)
    assigned_to_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_role: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(24), default="routine", nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    sla_minutes: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    requires_clinician_signoff: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_assisted_draft: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    clinician_reviewed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ClinicalHandover(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "clinical_handovers"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    admission_id: Mapped[str | None] = mapped_column(ForeignKey("admissions.id", ondelete="SET NULL"), nullable=True)
    from_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    to_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    shift_label: Mapped[str] = mapped_column(String(48), nullable=False)
    sbar_situation: Mapped[str] = mapped_column(Text, nullable=False)
    sbar_background: Mapped[str] = mapped_column(Text, nullable=False)
    sbar_assessment: Mapped[str] = mapped_column(Text, nullable=False)
    sbar_recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    acknowledged_by_recipient: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DischargePlan(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "discharge_plans"

    admission_id: Mapped[str] = mapped_column(ForeignKey("admissions.id", ondelete="RESTRICT"), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    planned_discharge_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    medications_reconciled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    follow_up_scheduled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    patient_education_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    discharge_destination: Mapped[str] = mapped_column(String(80), default="home", nullable=False)
    pending_clearances: Mapped[str | None] = mapped_column(Text, nullable=True)
    readiness_status: Mapped[str] = mapped_column(String(32), default="planning", nullable=False, index=True)
    approved_by_doctor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
