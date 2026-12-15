"""Department healthcare budgets and operational expense ledger models."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class DepartmentBudget(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "department_budgets"

    fiscal_period: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # e.g., 2026-Q4
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True)
    allocated_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    alert_threshold_pct: Mapped[float] = mapped_column(Float, default=85.0, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class HospitalExpense(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "hospital_expenses"

    expense_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)  # staffing, pharmacy, maintenance, utilities, consumables, equipment
    department_id: Mapped[str] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    incurred_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    vendor_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_by_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
