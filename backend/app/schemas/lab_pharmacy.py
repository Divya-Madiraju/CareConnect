"""Pydantic schemas for Laboratory LIMS and Pharmacy Inventory/Dispensing."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LabTestCreate(BaseModel):
    test_code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    specimen_type: str = "blood"
    unit: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    critical_low: float | None = None
    critical_high: float | None = None
    price: float = Field(default=0.0, ge=0)


class LabTestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    test_code: str
    name: str
    category: str
    specimen_type: str
    unit: str | None
    ref_low: float | None
    ref_high: float | None
    price: float


class LabOrderCreate(BaseModel):
    patient_id: str
    test_id: str
    encounter_id: str | None = None
    priority: Literal["routine", "urgent", "stat"] = "routine"
    clinical_notes: str | None = None


class LabOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_number: str
    patient_id: str
    test_id: str
    priority: str
    status: str


class LabSampleCreate(BaseModel):
    specimen_type: str = "blood"
    sample_barcode: str | None = None


class LabSampleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    lab_order_id: str
    sample_barcode: str
    specimen_type: str
    collected_at: datetime
    processing_status: str
    rejection_status: str
    rejection_reason: str | None
    rejected_by_user_id: str | None
    rejected_at: datetime | None
    recollection_required: bool
    parent_specimen_id: str | None
    collection_attempt: int
    lifecycle_history: list[dict]


class LabSampleRejectRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    require_recollection: bool = True


class LabRecollectionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class LabResultEntryCreate(BaseModel):
    value_numeric: float | None = None
    value_text: str = Field(min_length=1, max_length=255)
    comments: str | None = None


class LabResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    lab_order_id: str
    value_numeric: float | None
    value_text: str
    unit: str | None
    is_abnormal: bool
    is_critical: bool
    critical_escalated: bool
    critical_classification: str
    criticality_reason: str | None
    acknowledgment_status: str
    acknowledged_by_user_id: str | None
    acknowledged_at: datetime | None
    escalation_status: str
    result_status: str
    verified_by_user_id: str | None
    released_at: datetime | None


class CriticalResultAcknowledgeRequest(BaseModel):
    acknowledgment_notes: str | None = Field(default=None, max_length=500)


class LabQCRunCreate(BaseModel):
    test_id: str
    analyzer_id: str = Field(min_length=2, max_length=64)
    control_material_id: str = Field(min_length=2, max_length=64)
    control_level: Literal["level_1", "level_2", "level_3", "normal", "abnormal"] = "level_1"
    target_mean: float
    target_sd: float = Field(gt=0)
    observed_value: float
    performed_at: datetime | None = None


class LabQCReviewRequest(BaseModel):
    resolution_status: Literal["resolved", "rejected"] = "resolved"
    review_notes: str = Field(min_length=3, max_length=500)


class LabQCRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    test_id: str
    analyzer_id: str
    control_material_id: str
    control_level: str
    target_mean: float
    target_sd: float
    expected_low: float
    expected_high: float
    observed_value: float
    z_score: float
    qc_status: str
    westgard_violations: list[str]
    performed_by_user_id: str
    performed_at: datetime
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None
    review_notes: str | None


class LabWorklistItemResponse(BaseModel):
    order_id: str
    order_number: str
    patient_id: str
    test_id: str
    test_code: str
    test_name: str
    priority: str
    order_status: str
    ordered_at: datetime
    latest_sample_id: str | None
    latest_sample_barcode: str | None
    sample_rejection_status: str | None
    recollection_required: bool
    collection_attempt: int | None
    latest_result_id: str | None
    latest_result_status: str | None
    is_critical: bool
    acknowledgment_status: str | None


class PaginatedLabWorklistResponse(BaseModel):
    items: list[LabWorklistItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedLabQCRunResponse(BaseModel):
    items: list[LabQCRunResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaginatedLabResultResponse(BaseModel):
    items: list[LabResultResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class MedicineCreate(BaseModel):
    sku: str = Field(min_length=2, max_length=40)
    brand_name: str = Field(min_length=2, max_length=160)
    generic_name: str = Field(min_length=2, max_length=160)
    form: str = "tablet"
    reorder_level: int = Field(default=20, ge=0)
    unit_price: float = Field(ge=0)


class MedicineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sku: str
    brand_name: str
    generic_name: str
    form: str
    reorder_level: int
    unit_price: float


class MedicineBatchCreate(BaseModel):
    medicine_id: str
    batch_number: str = Field(min_length=2, max_length=64)
    supplier_name: str = Field(min_length=2, max_length=160)
    expiry_date: date
    quantity_available: int = Field(gt=0)
    unit_cost: float = Field(default=0.0, ge=0)


class MedicineBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    medicine_id: str
    batch_number: str
    supplier_name: str
    expiry_date: date
    quantity_available: int


class PharmacyDispenseCreate(BaseModel):
    prescription_id: str
    medicine_id: str
    quantity: int = Field(gt=0)


class PharmacyDispenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dispense_number: str
    prescription_id: str
    patient_id: str
    medicine_id: str
    batch_id: str
    quantity_dispensed: int
    total_amount: float
    dispensed_at: datetime
    is_returned: bool = False


class PharmacyDispenseReturnRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class LowStockMedicineResponse(BaseModel):
    medicine_id: str
    sku: str
    brand_name: str
    generic_name: str
    reorder_level: int
    unexpired_quantity: int
    deficit: int


class PharmacyInventorySummaryResponse(BaseModel):
    total_skus: int
    total_unexpired_units: int
    expired_units_at_risk: int
    expiring_soon_batch_count: int
    low_stock_sku_count: int
    within_days: int

