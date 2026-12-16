"""Billing, payments, refunds, financial reports, and insurance claims API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.billing import (
    ClaimCreate,
    ClaimResponse,
    ClaimStatusUpdate,
    ClaimsSummaryResponse,
    FinancialSummaryResponse,
    InsuranceProviderCreate,
    InsuranceProviderResponse,
    InvoiceBalanceResponse,
    InvoiceCreate,
    InvoiceResponse,
    PatientPolicyCreate,
    PatientPolicyResponse,
    PaymentCreate,
    PaymentResponse,
    RefundCreate,
    RefundResponse,
)
from backend.app.services.billing_service import BillingService

router = APIRouter(prefix="/billing", tags=["billing-insurance"])


@router.post("/invoices", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:write")),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    return InvoiceResponse.model_validate(BillingService(db).create_invoice(principal, payload))


@router.get("/invoices", response_model=list[InvoiceResponse])
def list_invoices(
    patient_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> list[InvoiceResponse]:
    rows = BillingService(db).list_invoices(
        principal.organization_id, patient_id=patient_id, status_filter=status_filter
    )
    return [InvoiceResponse.model_validate(r) for r in rows]


@router.get("/invoices/{invoice_id}/balance", response_model=InvoiceBalanceResponse)
def get_invoice_balance(
    invoice_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> InvoiceBalanceResponse:
    return InvoiceBalanceResponse.model_validate(
        BillingService(db).get_invoice_balance(principal.organization_id, invoice_id)
    )


@router.post("/invoices/{invoice_id}/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def record_payment(
    invoice_id: str,
    payload: PaymentCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:write")),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    return PaymentResponse.model_validate(BillingService(db).record_payment(principal, invoice_id, payload))


@router.post("/invoices/{invoice_id}/refunds", response_model=RefundResponse, status_code=status.HTTP_201_CREATED)
def issue_refund(
    invoice_id: str,
    payload: RefundCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:refund")),
    db: Session = Depends(get_db),
) -> RefundResponse:
    return RefundResponse.model_validate(BillingService(db).issue_refund(principal, invoice_id, payload))


@router.get("/summary", response_model=FinancialSummaryResponse)
def financial_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("billing:read")),
    db: Session = Depends(get_db),
) -> FinancialSummaryResponse:
    return BillingService(db).financial_summary(principal.organization_id)


@router.post("/insurance/providers", response_model=InsuranceProviderResponse, status_code=status.HTTP_201_CREATED)
def add_insurance_provider(
    payload: InsuranceProviderCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("insurance:write")),
    db: Session = Depends(get_db),
) -> InsuranceProviderResponse:
    return InsuranceProviderResponse.model_validate(BillingService(db).add_insurance_provider(principal, payload))


@router.post("/insurance/policies", response_model=PatientPolicyResponse, status_code=status.HTTP_201_CREATED)
def add_patient_policy(
    payload: PatientPolicyCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("insurance:write")),
    db: Session = Depends(get_db),
) -> PatientPolicyResponse:
    return PatientPolicyResponse.model_validate(BillingService(db).add_patient_policy(principal, payload))


@router.post("/insurance/claims", response_model=ClaimResponse, status_code=status.HTTP_201_CREATED)
def create_claim(
    payload: ClaimCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("insurance:write")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    return ClaimResponse.model_validate(BillingService(db).create_claim(principal, payload))


@router.patch("/insurance/claims/{claim_id}", response_model=ClaimResponse)
def update_claim_status(
    claim_id: str,
    payload: ClaimStatusUpdate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("insurance:write")),
    db: Session = Depends(get_db),
) -> ClaimResponse:
    return ClaimResponse.model_validate(BillingService(db).update_claim_status(principal, claim_id, payload))


@router.get("/insurance/claims/summary", response_model=ClaimsSummaryResponse)
def get_claims_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("insurance:read")),
    db: Session = Depends(get_db),
) -> ClaimsSummaryResponse:
    return ClaimsSummaryResponse.model_validate(BillingService(db).get_claims_summary(principal.organization_id))
