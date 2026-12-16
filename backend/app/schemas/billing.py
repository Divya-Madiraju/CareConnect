"""Pydantic schemas for hospital billing, payments, refunds, and insurance claims."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InvoiceItemCreate(BaseModel):
    service_category: Literal["consultation", "lab", "pharmacy", "admission", "procedure"]
    description: str = Field(min_length=2, max_length=200)
    quantity: int = Field(default=1, ge=1)
    unit_price: float = Field(ge=0)
    tax_rate_percent: float = Field(default=0.0, ge=0, le=50)


class InvoiceCreate(BaseModel):
    patient_id: str
    encounter_id: str | None = None
    admission_id: str | None = None
    items: list[InvoiceItemCreate] = Field(min_length=1)
    discount_amount: float = Field(default=0.0, ge=0)
    notes: str | None = None


class InvoiceItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    service_category: str
    description: str
    quantity: int
    unit_price: float
    tax_rate_percent: float
    line_total: float


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    invoice_number: str
    patient_id: str
    subtotal_amount: float
    tax_amount: float
    discount_amount: float
    total_amount: float
    paid_amount: float
    refunded_amount: float
    status: str
    items: list[InvoiceItemResponse] = []


class PaymentCreate(BaseModel):
    amount: float = Field(gt=0)
    payment_method: Literal["card", "upi", "cash", "bank_transfer", "insurance", "sandbox"] = "sandbox"


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    payment_reference: str
    invoice_id: str
    amount: float
    payment_method: str
    status: str
    paid_at: datetime


class RefundCreate(BaseModel):
    amount: float = Field(gt=0)
    reason: str = Field(min_length=3, max_length=255)


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    invoice_id: str
    amount: float
    reason: str
    refunded_at: datetime


class FinancialSummaryResponse(BaseModel):
    total_invoices: int
    total_billed: float
    total_collected: float
    total_refunded: float
    total_outstanding: float


class InsuranceProviderCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    payer_type: Literal["private", "government", "corporate"] = "private"


class InsuranceProviderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    payer_type: str
    integration_mode: str


class PatientPolicyCreate(BaseModel):
    patient_id: str
    provider_id: str
    policy_number: str = Field(min_length=3, max_length=80)
    coverage_limit: float = Field(gt=0)
    valid_until: date


class PatientPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    provider_id: str
    policy_number: str
    coverage_limit: float
    valid_until: date
    eligibility_status: str


class ClaimCreate(BaseModel):
    invoice_id: str
    policy_id: str
    claimed_amount: float = Field(gt=0)


class ClaimStatusUpdate(BaseModel):
    status: Literal["submitted_sandbox", "preauthorized", "rejected", "resubmitted", "settled"]
    approved_amount: float | None = Field(default=None, ge=0)
    rejection_reason: str | None = None


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    claim_number: str
    invoice_id: str
    policy_id: str
    claimed_amount: float
    approved_amount: float
    status: str
    submission_mode: str
    rejection_reason: str | None


class InvoiceBalanceResponse(BaseModel):
    invoice_id: str
    invoice_number: str
    status: str
    total_amount: float
    paid_amount: float
    refunded_amount: float
    settled_insurance_amount: float
    net_patient_due: float


class ClaimsSummaryResponse(BaseModel):
    total_claims: int
    total_claimed_amount: float
    total_approved_amount: float
    by_status: dict[str, int]
    submission_mode_notice: str
