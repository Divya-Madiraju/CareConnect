"""Laboratory LIMS and Pharmacy inventory/dispensing relational models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class LabTestCatalog(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "lab_test_catalog"
    __table_args__ = (UniqueConstraint("organization_id", "test_code", name="uq_lab_cat_org_code"),)

    test_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    specimen_type: Mapped[str] = mapped_column(String(60), default="blood", nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ref_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    ref_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    critical_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    critical_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    price: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)


class LabOrder(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "lab_orders"

    order_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    test_id: Mapped[str] = mapped_column(ForeignKey("lab_test_catalog.id", ondelete="RESTRICT"), nullable=False)
    ordered_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="SET NULL"), nullable=True)
    priority: Mapped[str] = mapped_column(String(24), default="routine", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ordered", nullable=False, index=True)
    clinical_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class LabSample(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "lab_samples"

    lab_order_id: Mapped[str] = mapped_column(ForeignKey("lab_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    sample_barcode: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    specimen_type: Mapped[str] = mapped_column(String(60), nullable=False)
    collected_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="collected", nullable=False, index=True)
    rejection_status: Mapped[str] = mapped_column(String(24), default="none", nullable=False, index=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejected_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recollection_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    parent_specimen_id: Mapped[str | None] = mapped_column(
        ForeignKey("lab_samples.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    collection_attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    lifecycle_history: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)


class LabResult(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "lab_results"

    lab_order_id: Mapped[str] = mapped_column(ForeignKey("lab_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_abnormal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_critical: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    critical_escalated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    critical_classification: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    criticality_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    acknowledgment_status: Mapped[str] = mapped_column(String(24), default="not_required", nullable=False, index=True)
    acknowledged_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_status: Mapped[str] = mapped_column(String(24), default="none", nullable=False, index=True)
    result_status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False, index=True)  # draft | verified | released
    entered_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    verified_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)


class LabQualityControlRun(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "lab_qc_runs"

    test_id: Mapped[str] = mapped_column(ForeignKey("lab_test_catalog.id", ondelete="RESTRICT"), nullable=False, index=True)
    analyzer_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    control_material_id: Mapped[str] = mapped_column(String(64), nullable=False)
    control_level: Mapped[str] = mapped_column(String(24), default="level_1", nullable=False)
    target_mean: Mapped[float] = mapped_column(Float, nullable=False)
    target_sd: Mapped[float] = mapped_column(Float, nullable=False)
    expected_low: Mapped[float] = mapped_column(Float, nullable=False)
    expected_high: Mapped[float] = mapped_column(Float, nullable=False)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    z_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    qc_status: Mapped[str] = mapped_column(String(24), default="accepted", nullable=False, index=True)
    westgard_violations: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    performed_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class MedicineInventoryItem(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "pharmacy_medicines"
    __table_args__ = (UniqueConstraint("organization_id", "sku", name="uq_pharma_sku"),)

    sku: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    brand_name: Mapped[str] = mapped_column(String(160), nullable=False)
    generic_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    form: Mapped[str] = mapped_column(String(40), default="tablet", nullable=False)
    reorder_level: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)


class MedicineBatch(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "pharmacy_batches"

    medicine_id: Mapped[str] = mapped_column(ForeignKey("pharmacy_medicines.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(160), nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    quantity_available: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)


class PharmacyDispenseRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "pharmacy_dispenses"

    dispense_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    prescription_id: Mapped[str] = mapped_column(ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    medicine_id: Mapped[str] = mapped_column(ForeignKey("pharmacy_medicines.id", ondelete="RESTRICT"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("pharmacy_batches.id", ondelete="RESTRICT"), nullable=False)
    quantity_dispensed: Mapped[int] = mapped_column(Integer, nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    dispensed_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    dispensed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_returned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
