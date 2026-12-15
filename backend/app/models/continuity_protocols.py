"""Clinical protocols, external referrals, hospital capacity planning, and disaster recovery models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ClinicalProtocol(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "clinical_protocols"

    protocol_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    specialty: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    evidence_grade: Mapped[str] = mapped_column(String(24), default="A", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    steps: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False, index=True)
    approved_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class ClinicalReferral(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "clinical_referrals"

    referral_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    referring_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    target_facility_name: Mapped[str] = mapped_column(String(180), nullable=False)
    target_specialty: Mapped[str] = mapped_column(String(80), nullable=False)
    urgency: Mapped[str] = mapped_column(String(24), default="routine", nullable=False, index=True)
    clinical_summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    handoff_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class CapacityPlanSnapshot(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "capacity_plan_snapshots"

    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    window_label: Mapped[str] = mapped_column(String(60), nullable=False)
    licensed_beds: Mapped[int] = mapped_column(Integer, nullable=False)
    staffed_beds: Mapped[int] = mapped_column(Integer, nullable=False)
    surge_reserve_beds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    projected_occupancy_pct: Mapped[float] = mapped_column(Float, nullable=False)
    surge_alert_level: Mapped[str] = mapped_column(String(24), nullable=False)
    mitigation_plan: Mapped[str | None] = mapped_column(Text, nullable=True)


class DisasterRecoveryDrill(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "disaster_recovery_drills"

    drill_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    scenario_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    rpo_target_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rto_target_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    achieved_rpo_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    achieved_rto_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    coordinator_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    findings_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
