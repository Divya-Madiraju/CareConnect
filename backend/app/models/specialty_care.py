"""Specialty clinical models: rehab, physiotherapy, maternal/neonatal, dialysis, oncology, dental, mental health."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class RehabCarePlan(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "rehab_care_plans"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    diagnosis_summary: Mapped[str] = mapped_column(String(255), nullable=False)
    baseline_mobility_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..100 Barthel/FIM scale
    target_mobility_score: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_sessions: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)


class PhysiotherapySession(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "physiotherapy_sessions"

    rehab_plan_id: Mapped[str] = mapped_column(ForeignKey("rehab_care_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    therapist_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    modality_used: Mapped[str] = mapped_column(String(120), nullable=False)
    achieved_mobility_score: Mapped[int] = mapped_column(Integer, nullable=False)
    rom_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    session_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ObstetricRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "maternal_obstetric_records"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    gravida: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    para: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gestational_weeks: Mapped[int] = mapped_column(Integer, nullable=False)
    expected_delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(24), default="routine", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="antenatal", nullable=False)


class NeonatalDeliveryOutcome(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "neonatal_deliveries"

    obstetric_record_id: Mapped[str] = mapped_column(ForeignKey("maternal_obstetric_records.id", ondelete="CASCADE"), nullable=False, index=True)
    mother_patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False)
    delivery_mode: Mapped[str] = mapped_column(String(32), nullable=False)  # vaginal, cesarean, assisted
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    birth_weight_grams: Mapped[int] = mapped_column(Integer, nullable=False)
    apgar_1min: Mapped[int] = mapped_column(Integer, nullable=False)
    apgar_5min: Mapped[int] = mapped_column(Integer, nullable=False)
    nicu_admission_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DialysisSession(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "dialysis_sessions"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    modality: Mapped[str] = mapped_column(String(32), default="hemodialysis", nullable=False)
    dry_weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    pre_weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    post_weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    ultrafiltration_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    kt_v_achieved: Mapped[float] = mapped_column(Float, nullable=False)
    session_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OncologyCase(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "oncology_cases"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    primary_site: Mapped[str] = mapped_column(String(120), nullable=False)
    tnm_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    regimen_name: Mapped[str] = mapped_column(String(120), nullable=False)
    body_surface_area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)


class ChemotherapyCycle(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "oncology_chemo_cycles"

    oncology_case_id: Mapped[str] = mapped_column(ForeignKey("oncology_cases.id", ondelete="CASCADE"), nullable=False, index=True)
    cycle_number: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_dose_mg: Mapped[float] = mapped_column(Float, nullable=False)
    administered_dose_mg: Mapped[float] = mapped_column(Float, nullable=False)
    toxicity_grade: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # CTCAE 0..5
    administered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DentalProcedure(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "dental_procedures"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    fdi_tooth_number: Mapped[int] = mapped_column(Integer, nullable=False)
    procedure_name: Mapped[str] = mapped_column(String(160), nullable=False)
    tooth_surface: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BehavioralHealthAssessment(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "mental_health_assessments"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    phq9_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..27
    gad7_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..21
    depression_severity: Mapped[str] = mapped_column(String(32), nullable=False)
    safety_plan_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidentiality_restricted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
