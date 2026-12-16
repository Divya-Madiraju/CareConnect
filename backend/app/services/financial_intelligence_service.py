"""Financial intelligence, AR aging, service profitability, claims rejection analysis, budgets, and CSV export."""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import io
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.billing import InsuranceClaim, Invoice, InvoiceItem
from backend.app.models.financial_intelligence import DepartmentBudget, HospitalExpense
from backend.app.models.organization import Branch, Department
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService


class FinancialIntelligenceService:
    """Computes live SQL revenue cycle metrics, budget variance, claims analytics, and financial forecasts."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.budget_repo = TenantScopedRepository(DepartmentBudget, session)
        self.expense_repo = TenantScopedRepository(HospitalExpense, session)
        self.dept_repo = TenantScopedRepository(Department, session)
        self.branch_repo = TenantScopedRepository(Branch, session)
        self.audit = AuditService(session)

    def create_budget(
        self,
        principal: AuthenticatedPrincipal,
        *,
        fiscal_period: str,
        department_id: str,
        allocated_amount: float,
        alert_threshold_pct: float,
        notes: str | None,
    ) -> DepartmentBudget:
        dept = self.dept_repo.get_by_id(department_id, principal.organization_id)
        budget = DepartmentBudget(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            fiscal_period=fiscal_period,
            department_id=dept.id,
            allocated_amount=allocated_amount,
            alert_threshold_pct=alert_threshold_pct,
            notes=notes,
        )
        return self.budget_repo.create(budget)

    def record_expense(
        self,
        principal: AuthenticatedPrincipal,
        *,
        category: str,
        department_id: str,
        branch_id: str,
        amount: float,
        incurred_on: date,
        vendor_reference: str | None,
        description: str | None,
    ) -> HospitalExpense:
        dept = self.dept_repo.get_by_id(department_id, principal.organization_id)
        branch = self.branch_repo.get_by_id(branch_id, principal.organization_id)
        expense = HospitalExpense(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            expense_number=f"EXP-{uuid.uuid4().hex[:8].upper()}",
            category=category,
            department_id=dept.id,
            branch_id=branch.id,
            amount=amount,
            incurred_on=incurred_on,
            vendor_reference=vendor_reference,
            approved_by_id=principal.user_id,
            description=description,
        )
        created = self.expense_repo.create(expense)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="HOSPITAL_EXPENSE_RECORDED",
            resource_type="HospitalExpense",
            resource_id=created.id,
            details={"category": category, "amount": amount},
        )
        return created

    def get_budget_variance(self, organization_id: str) -> list[dict]:
        budgets = list(
            self.session.scalars(
                select(DepartmentBudget).where(DepartmentBudget.organization_id == organization_id)
            ).all()
        )
        results: list[dict] = []
        for b in budgets:
            spent = float(
                self.session.scalar(
                    select(func.coalesce(func.sum(HospitalExpense.amount), 0.0)).where(
                        HospitalExpense.organization_id == organization_id,
                        HospitalExpense.department_id == b.department_id,
                    )
                )
                or 0.0
            )
            allocated = float(b.allocated_amount)
            utilization = round((spent / allocated) * 100.0, 2) if allocated > 0 else 0.0
            results.append(
                {
                    "budget_id": b.id,
                    "fiscal_period": b.fiscal_period,
                    "department_id": b.department_id,
                    "allocated_amount": round(allocated, 2),
                    "actual_spend": round(spent, 2),
                    "remaining_amount": round(allocated - spent, 2),
                    "utilization_pct": utilization,
                    "over_threshold": utilization >= b.alert_threshold_pct,
                }
            )
        return results

    def get_revenue_cycle_summary(self, organization_id: str) -> dict:
        invoices = list(
            self.session.scalars(
                select(Invoice).where(Invoice.organization_id == organization_id, Invoice.is_deleted.is_(False))
            ).all()
        )
        now = datetime.now(timezone.utc)
        total_billed = 0.0
        total_collected = 0.0
        total_refunded = 0.0
        aging = {"0_30_days": 0.0, "31_60_days": 0.0, "61_plus_days": 0.0}

        for inv in invoices:
            billed = float(inv.total_amount)
            paid = float(inv.paid_amount)
            refunded = float(inv.refunded_amount)
            total_billed += billed
            total_collected += paid
            total_refunded += refunded
            outstanding = max(0.0, billed - paid)
            if outstanding > 0:
                created_at = inv.created_at
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)
                age_days = (now - created_at).days
                if age_days <= 30:
                    aging["0_30_days"] = round(aging["0_30_days"] + outstanding, 2)
                elif age_days <= 60:
                    aging["31_60_days"] = round(aging["31_60_days"] + outstanding, 2)
                else:
                    aging["61_plus_days"] = round(aging["61_plus_days"] + outstanding, 2)

        total_expenses = float(
            self.session.scalar(
                select(func.coalesce(func.sum(HospitalExpense.amount), 0.0)).where(
                    HospitalExpense.organization_id == organization_id
                )
            )
            or 0.0
        )

        # Service category breakdown
        items = list(
            self.session.scalars(
                select(InvoiceItem).where(InvoiceItem.organization_id == organization_id)
            ).all()
        )
        category_revenue: dict[str, float] = {}
        for item in items:
            category_revenue[item.service_category] = round(
                category_revenue.get(item.service_category, 0.0) + float(item.line_total), 2
            )

        # Claims rejection & mode analysis
        claims = list(
            self.session.scalars(
                select(InsuranceClaim).where(InsuranceClaim.organization_id == organization_id)
            ).all()
        )
        claims_by_status: dict[str, int] = {}
        rejection_reasons: list[str] = []
        claimed_total = 0.0
        approved_total = 0.0
        sandbox_claims_count = 0
        for claim in claims:
            claims_by_status[claim.status] = claims_by_status.get(claim.status, 0) + 1
            claimed_total += float(claim.claimed_amount)
            approved_total += float(claim.approved_amount)
            if claim.submission_mode != "production_edi":
                sandbox_claims_count += 1
            if claim.rejection_reason:
                rejection_reasons.append(claim.rejection_reason)

        net_collected = round(total_collected - total_refunded, 2)
        operating_margin = round(net_collected - total_expenses, 2)
        baseline_monthly_rev = max(net_collected, total_billed)
        forecast_months = [
            {
                "month_offset": m,
                "projected_revenue": round(baseline_monthly_rev * (1.0 + 0.03 * m), 2),
                "projected_expense": round(total_expenses * (1.0 + 0.015 * m), 2),
            }
            for m in (1, 2, 3)
        ]

        return {
            "total_billed": round(total_billed, 2),
            "total_collected": round(total_collected, 2),
            "total_refunded": round(total_refunded, 2),
            "net_collected": net_collected,
            "total_outstanding_ar": round(sum(aging.values()), 2),
            "ar_aging_buckets": aging,
            "total_expenses": round(total_expenses, 2),
            "net_operating_margin": operating_margin,
            "service_category_revenue": category_revenue,
            "claims_summary": {
                "total_claims": len(claims),
                "claimed_amount": round(claimed_total, 2),
                "approved_amount": round(approved_total, 2),
                "by_status": claims_by_status,
                "rejection_reasons": rejection_reasons,
                "sandbox_claims_count": sandbox_claims_count,
                "sandbox_notice": "Sandbox insurance workflows are clearly separated from live external payer gateways.",
            },
            "three_month_forecast": forecast_months,
        }

    def export_financial_ledger_csv(self, organization_id: str) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["record_type", "reference_number", "category_or_status", "gross_amount", "paid_amount", "date"])

        invoices = self.session.scalars(
            select(Invoice).where(Invoice.organization_id == organization_id, Invoice.is_deleted.is_(False))
        ).all()
        for inv in invoices:
            writer.writerow(
                [
                    "INVOICE",
                    inv.invoice_number,
                    inv.status,
                    f"{float(inv.total_amount):.2f}",
                    f"{float(inv.paid_amount):.2f}",
                    inv.created_at.date().isoformat(),
                ]
            )

        expenses = self.session.scalars(
            select(HospitalExpense).where(HospitalExpense.organization_id == organization_id)
        ).all()
        for exp in expenses:
            writer.writerow(
                [
                    "EXPENSE",
                    exp.expense_number,
                    exp.category,
                    f"{float(exp.amount):.2f}",
                    "0.00",
                    exp.incurred_on.isoformat(),
                ]
            )
        return buf.getvalue()

    def get_expense_and_budget_alerts(self, organization_id: str) -> dict:
        """Aggregate hospital expenses by category and surface over-threshold department budgets."""
        expenses = list(
            self.session.scalars(
                select(HospitalExpense).where(HospitalExpense.organization_id == organization_id)
            ).all()
        )
        by_category: dict[str, float] = {}
        for exp in expenses:
            by_category[exp.category] = round(by_category.get(exp.category, 0.0) + float(exp.amount), 2)

        variances = self.get_budget_variance(organization_id)
        over_threshold = [v for v in variances if v["over_threshold"]]
        return {
            "total_expenses": round(sum(by_category.values()), 2),
            "expenses_by_category": by_category,
            "total_budgets": len(variances),
            "over_threshold_count": len(over_threshold),
            "over_threshold_budgets": over_threshold,
        }
