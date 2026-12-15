"""Hospital asset register, maintenance work orders, vendors, medical procurement, and contracts models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class HospitalAsset(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "hospital_assets"

    asset_tag: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    asset_name: Mapped[str] = mapped_column(String(180), nullable=False)
    asset_category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)  # biomedical, facility, it_infra, surgical
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    serial_number: Mapped[str] = mapped_column(String(100), nullable=False)
    purchase_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    warranty_expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    condition_status: Mapped[str] = mapped_column(String(32), default="operational", nullable=False, index=True)


class MaintenanceWorkOrder(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "maintenance_work_orders"

    work_order_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("hospital_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    work_type: Mapped[str] = mapped_column(String(32), default="preventive", nullable=False)  # preventive, corrective, calibration
    priority: Mapped[str] = mapped_column(String(24), default="routine", nullable=False)
    technician_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    downtime_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    calibration_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HealthcareVendor(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "healthcare_vendors"

    vendor_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    legal_name: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)  # pharma, biomedical, consumables, facilities
    tax_registration: Mapped[str] = mapped_column(String(64), nullable=False)
    is_approved_vendor: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    quality_rating: Mapped[int] = mapped_column(Integer, default=4, nullable=False)  # 1..5


class ProcurementOrder(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "procurement_orders"

    po_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("healthcare_vendors.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    item_summary: Mapped[str] = mapped_column(Text, nullable=False)
    total_amount: Mapped[float] = mapped_column(Float, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(24), default="submitted", nullable=False, index=True)
    approved_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HospitalContract(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "hospital_contracts"

    contract_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("healthcare_vendors.id", ondelete="RESTRICT"), nullable=False, index=True)
    contract_type: Mapped[str] = mapped_column(String(32), default="amc", nullable=False)  # amc, supply, payer, outsourcing
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    annual_value: Mapped[float] = mapped_column(Float, nullable=False)
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
