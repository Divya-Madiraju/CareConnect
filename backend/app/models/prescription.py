"""Digital prescription, medication reference, drug interaction, and modification history models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class MedicationReference(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
):
    """Validated medication reference catalog with standard dose boundaries."""

    __tablename__ = "medication_references"
    __table_args__ = (
        UniqueConstraint("organization_id", "generic_name", name="uq_med_ref_org_generic"),
    )

    generic_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    drug_class: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    default_route: Mapped[str] = mapped_column(String(40), default="oral", nullable=False)
    min_daily_dose_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_daily_dose_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    contraindication_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_controlled_substance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DrugInteractionReference(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
):
    """Clinically curated drug-drug interaction reference pair."""

    __tablename__ = "drug_interaction_references"

    drug_a_generic: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    drug_b_generic: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(24), default="moderate", nullable=False)  # minor, moderate, major, contraindicated
    clinical_effect: Mapped[str] = mapped_column(Text, nullable=False)
    management_guidance: Mapped[str] = mapped_column(Text, nullable=False)


class Prescription(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    """Authorized electronic prescription issued by a credentialed prescriber."""

    __tablename__ = "prescriptions"
    __table_args__ = (
        UniqueConstraint("organization_id", "prescription_number", name="uq_prescriptions_org_num"),
    )

    prescription_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="SET NULL"), nullable=True, index=True)
    prescriber_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    prescriber_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="issued", nullable=False, index=True)
    safety_warnings_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    pharmacy_transmitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    items: Mapped[list["PrescriptionItem"]] = relationship(
        back_populates="prescription",
        cascade="all, delete-orphan",
    )
    history: Mapped[list["PrescriptionHistory"]] = relationship(
        back_populates="prescription",
        cascade="all, delete-orphan",
    )


class PrescriptionItem(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
):
    """Individual medication order line item within a prescription."""

    __tablename__ = "prescription_items"

    prescription_id: Mapped[str] = mapped_column(
        ForeignKey("prescriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    medication_name: Mapped[str] = mapped_column(String(160), nullable=False)
    generic_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    dosage_mg: Mapped[float | None] = mapped_column(Float, nullable=True)
    dosage_display: Mapped[str] = mapped_column(String(80), nullable=False)
    route: Mapped[str] = mapped_column(String(40), default="oral", nullable=False)
    frequency: Mapped[str] = mapped_column(String(80), nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    refills_allowed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)

    prescription: Mapped["Prescription"] = relationship(back_populates="items")


class PrescriptionHistory(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    TenantMixin,
):
    """Immutable modification and workflow history for a prescription."""

    __tablename__ = "prescription_history"

    prescription_id: Mapped[str] = mapped_column(
        ForeignKey("prescriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)

    prescription: Mapped["Prescription"] = relationship(back_populates="history")
