"""Hospital billing, invoicing, payments, refunds, and insurance claims models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class Invoice(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    __tablename__ = "billing_invoices"
    __table_args__ = (UniqueConstraint("organization_id", "invoice_number", name="uq_invoices_org_num"),)

    invoice_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("ehr_encounters.id", ondelete="SET NULL"), nullable=True)
    admission_id: Mapped[str | None] = mapped_column(ForeignKey("admissions.id", ondelete="SET NULL"), nullable=True)
    subtotal_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    tax_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    discount_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    paid_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    refunded_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="issued", nullable=False, index=True)  # issued, partially_paid, paid, refunded, void
    discount_approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    items: Mapped[list["InvoiceItem"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")
    payments: Mapped[list["Payment"]] = relationship(back_populates="invoice", cascade="all, delete-orphan")


class InvoiceItem(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "billing_invoice_items"

    invoice_id: Mapped[str] = mapped_column(ForeignKey("billing_invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    service_category: Mapped[str] = mapped_column(String(40), nullable=False)  # consultation, lab, pharmacy, admission, procedure
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    tax_rate_percent: Mapped[float] = mapped_column(Numeric(5, 2), default=0, nullable=False)
    line_total: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="items")


class Payment(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "billing_payments"

    payment_reference: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("billing_invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False)  # card, upi, cash, bank_transfer, insurance, sandbox
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="payments")


class Refund(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "billing_refunds"

    invoice_id: Mapped[str] = mapped_column(ForeignKey("billing_invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    approved_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    refunded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InsuranceProvider(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "insurance_providers"

    code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    payer_type: Mapped[str] = mapped_column(String(40), default="private", nullable=False)
    integration_mode: Mapped[str] = mapped_column(String(24), default="sandbox_manual", nullable=False)


class PatientInsurancePolicy(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "patient_insurance_policies"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey("insurance_providers.id", ondelete="RESTRICT"), nullable=False)
    policy_number: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    coverage_limit: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    eligibility_status: Mapped[str] = mapped_column(String(32), default="pending_verification", nullable=False)


class InsuranceClaim(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "insurance_claims"

    claim_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("billing_invoices.id", ondelete="RESTRICT"), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("patient_insurance_policies.id", ondelete="RESTRICT"), nullable=False)
    claimed_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    approved_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False, index=True)  # draft, submitted_sandbox, preauthorized, rejected, resubmitted, settled
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    submission_mode: Mapped[str] = mapped_column(String(32), default="sandbox_manual", nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
