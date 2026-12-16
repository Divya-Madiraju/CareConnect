"""Billing, payment reconciliation, refunds, and sandbox insurance claims service."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.billing import (
    InsuranceClaim,
    InsuranceProvider,
    Invoice,
    InvoiceItem,
    PatientInsurancePolicy,
    Payment,
    Refund,
)
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.billing import (
    ClaimCreate,
    ClaimStatusUpdate,
    FinancialSummaryResponse,
    InsuranceProviderCreate,
    InvoiceCreate,
    PatientPolicyCreate,
    PaymentCreate,
    RefundCreate,
)
from backend.app.services.audit_service import AuditService


class BillingService:
    """Manages hospital invoices, payments, refunds, financial summaries, and insurance claims."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.invoice_repo = TenantScopedRepository(Invoice, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def create_invoice(self, principal: AuthenticatedPrincipal, payload: InvoiceCreate) -> Invoice:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        subtotal = 0.0
        tax_total = 0.0
        invoice_items: list[InvoiceItem] = []

        for item in payload.items:
            base = round(item.quantity * item.unit_price, 2)
            tax = round(base * (item.tax_rate_percent / 100.0), 2)
            line_total = round(base + tax, 2)
            subtotal += base
            tax_total += tax
            invoice_items.append(
                InvoiceItem(
                    organization_id=principal.organization_id,
                    service_category=item.service_category,
                    description=item.description,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    tax_rate_percent=item.tax_rate_percent,
                    line_total=line_total,
                )
            )

        gross = round(subtotal + tax_total, 2)
        if payload.discount_amount > gross:
            raise ValidationConflictError("Discount cannot exceed gross invoice amount.")

        total = round(gross - payload.discount_amount, 2)
        invoice = Invoice(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            invoice_number=f"INV-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            encounter_id=payload.encounter_id,
            admission_id=payload.admission_id,
            subtotal_amount=round(subtotal, 2),
            tax_amount=round(tax_total, 2),
            discount_amount=round(payload.discount_amount, 2),
            total_amount=total,
            paid_amount=0.0,
            refunded_amount=0.0,
            status="paid" if total == 0 else "issued",
            discount_approved_by=principal.user_id if payload.discount_amount > 0 else None,
            notes=payload.notes,
        )
        invoice.items.extend(invoice_items)
        created = self.invoice_repo.create(invoice)

        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="INVOICE_CREATED",
            resource_type="Invoice",
            resource_id=created.id,
            details={"total": total, "patient_id": patient.id},
        )
        return created

    def record_payment(
        self,
        principal: AuthenticatedPrincipal,
        invoice_id: str,
        payload: PaymentCreate,
    ) -> Payment:
        invoice = self.invoice_repo.get_by_id(invoice_id, principal.organization_id)
        remaining = round(float(invoice.total_amount) - float(invoice.paid_amount), 2)
        if payload.amount > remaining:
            raise ValidationConflictError(
                "Payment exceeds outstanding invoice balance.",
                details={"outstanding": remaining},
            )

        payment = Payment(
            organization_id=principal.organization_id,
            payment_reference=f"PAY-{uuid.uuid4().hex[:10].upper()}",
            invoice_id=invoice.id,
            amount=round(payload.amount, 2),
            payment_method=payload.payment_method,
            status="completed",
            paid_at=datetime.now(timezone.utc),
            recorded_by_user_id=principal.user_id,
        )
        invoice.paid_amount = round(float(invoice.paid_amount) + payload.amount, 2)
        invoice.status = "paid" if float(invoice.paid_amount) >= float(invoice.total_amount) else "partially_paid"
        self.session.add(payment)
        self.session.flush()
        self.session.refresh(payment)

        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PAYMENT_RECORDED",
            resource_type="Payment",
            resource_id=payment.id,
            details={"invoice_id": invoice.id, "amount": payload.amount},
        )
        return payment

    def issue_refund(
        self,
        principal: AuthenticatedPrincipal,
        invoice_id: str,
        payload: RefundCreate,
    ) -> Refund:
        invoice = self.invoice_repo.get_by_id(invoice_id, principal.organization_id)
        refundable = round(float(invoice.paid_amount) - float(invoice.refunded_amount), 2)
        if payload.amount > refundable:
            raise ValidationConflictError("Refund amount exceeds net collected amount.")

        refund = Refund(
            organization_id=principal.organization_id,
            invoice_id=invoice.id,
            amount=round(payload.amount, 2),
            reason=payload.reason,
            approved_by_user_id=principal.user_id,
            refunded_at=datetime.now(timezone.utc),
        )
        invoice.refunded_amount = round(float(invoice.refunded_amount) + payload.amount, 2)
        if float(invoice.refunded_amount) >= float(invoice.paid_amount):
            invoice.status = "refunded"
        self.session.add(refund)
        self.session.flush()
        self.session.refresh(refund)
        return refund

    def financial_summary(self, organization_id: str) -> FinancialSummaryResponse:
        invoices = self.session.scalars(
            select(Invoice).where(Invoice.organization_id == organization_id, Invoice.is_deleted.is_(False))
        ).all()
        total_billed = round(sum(float(i.total_amount) for i in invoices), 2)
        total_collected = round(sum(float(i.paid_amount) for i in invoices), 2)
        total_refunded = round(sum(float(i.refunded_amount) for i in invoices), 2)
        outstanding = round(max(0.0, total_billed - total_collected), 2)
        return FinancialSummaryResponse(
            total_invoices=len(invoices),
            total_billed=total_billed,
            total_collected=total_collected,
            total_refunded=total_refunded,
            total_outstanding=outstanding,
        )

    def add_insurance_provider(
        self,
        principal: AuthenticatedPrincipal,
        payload: InsuranceProviderCreate,
    ) -> InsuranceProvider:
        provider = InsuranceProvider(
            organization_id=principal.organization_id,
            integration_mode="sandbox_manual",
            **payload.model_dump(),
        )
        self.session.add(provider)
        self.session.flush()
        self.session.refresh(provider)
        return provider

    def add_patient_policy(
        self,
        principal: AuthenticatedPrincipal,
        payload: PatientPolicyCreate,
    ) -> PatientInsurancePolicy:
        self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        TenantScopedRepository(InsuranceProvider, self.session).get_by_id(
            payload.provider_id, principal.organization_id
        )
        eligibility = "verified_sandbox" if payload.valid_until >= date.today() else "expired"
        policy = PatientInsurancePolicy(
            organization_id=principal.organization_id,
            eligibility_status=eligibility,
            **payload.model_dump(),
        )
        self.session.add(policy)
        self.session.flush()
        self.session.refresh(policy)
        return policy

    def create_claim(self, principal: AuthenticatedPrincipal, payload: ClaimCreate) -> InsuranceClaim:
        invoice = self.invoice_repo.get_by_id(payload.invoice_id, principal.organization_id)
        policy = TenantScopedRepository(PatientInsurancePolicy, self.session).get_by_id(
            payload.policy_id, principal.organization_id
        )
        if policy.eligibility_status == "expired":
            raise ValidationConflictError("Cannot submit claim against an expired insurance policy.")

        claim = InsuranceClaim(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            claim_number=f"CLM-{uuid.uuid4().hex[:8].upper()}",
            invoice_id=invoice.id,
            policy_id=policy.id,
            claimed_amount=round(payload.claimed_amount, 2),
            status="submitted_sandbox",
            submission_mode="sandbox_manual",
            submitted_at=datetime.now(timezone.utc),
        )
        self.session.add(claim)
        self.session.flush()
        self.session.refresh(claim)
        return claim

    def update_claim_status(
        self,
        principal: AuthenticatedPrincipal,
        claim_id: str,
        payload: ClaimStatusUpdate,
    ) -> InsuranceClaim:
        claim = TenantScopedRepository(InsuranceClaim, self.session).get_by_id(
            claim_id, principal.organization_id
        )
        claim.status = payload.status
        claim.updated_by = principal.user_id
        if payload.approved_amount is not None:
            claim.approved_amount = round(payload.approved_amount, 2)
        if payload.rejection_reason:
            claim.rejection_reason = payload.rejection_reason
        if payload.status == "settled":
            claim.settled_at = datetime.now(timezone.utc)
        self.session.flush()
        return claim

    def list_invoices(
        self,
        organization_id: str,
        *,
        patient_id: str | None = None,
        status_filter: str | None = None,
    ) -> list[Invoice]:
        stmt = select(Invoice).where(
            Invoice.organization_id == organization_id,
            Invoice.is_deleted.is_(False),
        )
        if patient_id:
            stmt = stmt.where(Invoice.patient_id == patient_id)
        if status_filter:
            stmt = stmt.where(Invoice.status == status_filter)
        return list(self.session.scalars(stmt.order_by(Invoice.created_at.desc())).all())

    def get_invoice_balance(self, organization_id: str, invoice_id: str) -> dict:
        invoice = self.invoice_repo.get_by_id(invoice_id, organization_id)
        refunds = list(
            self.session.scalars(
                select(Refund).where(Refund.organization_id == organization_id, Refund.invoice_id == invoice.id)
            ).all()
        )
        claims = list(
            self.session.scalars(
                select(InsuranceClaim).where(
                    InsuranceClaim.organization_id == organization_id,
                    InsuranceClaim.invoice_id == invoice.id,
                    InsuranceClaim.status == "settled",
                )
            ).all()
        )
        refunded = round(sum(float(r.amount) for r in refunds), 2)
        settled_ins = round(sum(float(c.approved_amount or 0.0) for c in claims), 2)
        net_due = max(0.0, round(float(invoice.total_amount) - float(invoice.paid_amount) + refunded - settled_ins, 2))
        return {
            "invoice_id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "status": invoice.status,
            "total_amount": round(float(invoice.total_amount), 2),
            "paid_amount": round(float(invoice.paid_amount), 2),
            "refunded_amount": refunded,
            "settled_insurance_amount": settled_ins,
            "net_patient_due": net_due,
        }

    def get_claims_summary(self, organization_id: str) -> dict:
        claims = list(
            self.session.scalars(
                select(InsuranceClaim).where(InsuranceClaim.organization_id == organization_id)
            ).all()
        )
        by_status: dict[str, int] = {}
        for c in claims:
            by_status[c.status] = by_status.get(c.status, 0) + 1
        return {
            "total_claims": len(claims),
            "total_claimed_amount": round(sum(float(c.claimed_amount) for c in claims), 2),
            "total_approved_amount": round(sum(float(c.approved_amount or 0.0) for c in claims), 2),
            "by_status": by_status,
            "submission_mode_notice": "Insurance claims run in sandbox manual mode for local demonstration.",
        }
