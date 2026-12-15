"""Clinical trials administration, medical research, preventive care, and immunization campaign models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ClinicalTrialStudy(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "clinical_trial_studies"

    study_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    phase: Mapped[str] = mapped_column(String(24), nullable=False)
    therapeutic_area: Mapped[str] = mapped_column(String(120), nullable=False)
    sponsor_name: Mapped[str] = mapped_column(String(160), nullable=False)
    irb_approval_number: Mapped[str] = mapped_column(String(80), nullable=False)
    principal_investigator_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False, index=True)
    target_enrollment: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    protocol_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class TrialEnrollment(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "clinical_trial_enrollments"

    study_id: Mapped[str] = mapped_column(
        ForeignKey("clinical_trial_studies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[str] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    consent_signed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    arm_assignment: Mapped[str] = mapped_column(String(60), default="screening", nullable=False)
    enrollment_status: Mapped[str] = mapped_column(String(24), default="enrolled", nullable=False, index=True)
    adverse_event_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    eligibility_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PreventiveCareProgram(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "preventive_care_programs"

    program_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    screening_category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    target_age_min: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    target_age_max: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    recommended_interval_days: Mapped[int] = mapped_column(Integer, default=365, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    clinical_guidance: Mapped[str | None] = mapped_column(Text, nullable=True)


class ImmunizationCampaignDose(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "immunization_campaign_doses"

    program_id: Mapped[str | None] = mapped_column(
        ForeignKey("preventive_care_programs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    patient_id: Mapped[str] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vaccine_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    cvx_code: Mapped[str] = mapped_column(String(24), nullable=False)
    dose_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    lot_number: Mapped[str] = mapped_column(String(60), nullable=False)
    administration_site: Mapped[str] = mapped_column(String(60), default="left_deltoid", nullable=False)
    administered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_due_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    administered_by_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    adverse_reaction_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
