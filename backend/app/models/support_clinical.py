"""Infection prevention & control, nutrition/diet management, and bio-medical waste models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class InfectionSurveillanceCase(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "infection_surveillance_cases"

    case_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    ward_id: Mapped[str | None] = mapped_column(ForeignKey("wards.id", ondelete="SET NULL"), nullable=True)
    infection_category: Mapped[str] = mapped_column(String(40), nullable=False)  # CAUTI, CLABSI, VAP, SSI, MDRO
    pathogen: Mapped[str | None] = mapped_column(String(120), nullable=True)
    isolation_precaution: Mapped[str] = mapped_column(String(32), default="contact", nullable=False)
    is_hospital_acquired: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class HandHygieneAudit(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "infection_hand_hygiene_audits"

    ward_id: Mapped[str] = mapped_column(ForeignKey("wards.id", ondelete="CASCADE"), nullable=False, index=True)
    auditor_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    opportunities_observed: Mapped[int] = mapped_column(Integer, nullable=False)
    compliant_actions: Mapped[int] = mapped_column(Integer, nullable=False)
    compliance_percent: Mapped[float] = mapped_column(Float, nullable=False)
    audited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TherapeuticMealOrder(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "nutrition_meal_orders"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    admission_id: Mapped[str | None] = mapped_column(ForeignKey("admissions.id", ondelete="SET NULL"), nullable=True)
    diet_type: Mapped[str] = mapped_column(String(40), nullable=False)  # normal, diabetic, renal, cardiac_low_sodium, dysphagia_pureed, npo, enteral
    meal_slot: Mapped[str] = mapped_column(String(24), default="lunch", nullable=False)
    target_calories_kcal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ingredients_tags: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    texture_modification: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="ordered", nullable=False)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BioMedicalWasteBatch(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "biomedical_waste_batches"

    manifest_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    ward_id: Mapped[str | None] = mapped_column(ForeignKey("wards.id", ondelete="SET NULL"), nullable=True)
    waste_category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)  # yellow_infectious, red_plastic, white_sharps, blue_glass
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    treatment_method: Mapped[str] = mapped_column(String(40), default="autoclave", nullable=False)
    vendor_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="collected", nullable=False, index=True)  # collected, dispatched, treated_disposed
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    disposed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
