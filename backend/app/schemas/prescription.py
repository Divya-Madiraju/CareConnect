"""Pydantic schemas for digital prescriptions and clinical safety checks."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MedicationReferenceCreate(BaseModel):
    generic_name: str = Field(min_length=2, max_length=160)
    drug_class: str = Field(min_length=2, max_length=100)
    default_route: str = "oral"
    min_daily_dose_mg: float | None = Field(default=None, ge=0)
    max_daily_dose_mg: float | None = Field(default=None, gt=0)
    contraindication_notes: str | None = None
    is_controlled_substance: bool = False


class MedicationReferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    generic_name: str
    drug_class: str
    default_route: str
    min_daily_dose_mg: float | None
    max_daily_dose_mg: float | None
    is_controlled_substance: bool


class DrugInteractionCreate(BaseModel):
    drug_a_generic: str = Field(min_length=2, max_length=160)
    drug_b_generic: str = Field(min_length=2, max_length=160)
    severity: Literal["minor", "moderate", "major", "contraindicated"] = "moderate"
    clinical_effect: str = Field(min_length=3)
    management_guidance: str = Field(min_length=3)


class DrugInteractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    drug_a_generic: str
    drug_b_generic: str
    severity: str
    clinical_effect: str
    management_guidance: str


class PrescriptionItemCreate(BaseModel):
    medication_name: str = Field(min_length=2, max_length=160)
    generic_name: str = Field(min_length=2, max_length=160)
    dosage_mg: float | None = Field(default=None, gt=0)
    dosage_display: str = Field(min_length=1, max_length=80)
    route: str = "oral"
    frequency: str = Field(min_length=1, max_length=80)
    doses_per_day: int = Field(default=1, ge=1, le=12)
    duration_days: int = Field(default=5, ge=1, le=365)
    quantity: int = Field(default=10, ge=1, le=1000)
    refills_allowed: int = Field(default=0, ge=0, le=12)
    instructions: str | None = None


class PrescriptionCreate(BaseModel):
    patient_id: str
    encounter_id: str | None = None
    items: list[PrescriptionItemCreate] = Field(min_length=1)
    notes: str | None = None
    override_warnings: bool = False
    override_justification: str | None = None


class SafetyWarning(BaseModel):
    warning_type: Literal["allergy", "duplicate_therapy", "drug_interaction", "dose_range", "pediatric_caution"]
    severity: Literal["info", "warning", "high", "critical"]
    medication: str
    message: str


class PrescriptionSafetyPreviewResponse(BaseModel):
    patient_id: str
    patient_age_years: int | None
    is_pediatric: bool
    blocking_count: int
    requires_override: bool
    warnings: list[SafetyWarning]


class PrescriptionItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    medication_name: str
    generic_name: str
    dosage_mg: float | None
    dosage_display: str
    route: str
    frequency: str
    duration_days: int
    quantity: int
    refills_allowed: int
    instructions: str | None


class PrescriptionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor_user_id: str
    event_type: str
    summary: str
    created_at: datetime


class PrescriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    prescription_number: str
    patient_id: str
    encounter_id: str | None
    prescriber_user_id: str
    prescriber_name: str
    status: str
    pharmacy_transmitted_at: datetime | None
    verified_by_user_id: str | None
    cancelled_reason: str | None
    notes: str | None
    created_at: datetime
    items: list[PrescriptionItemResponse] = []
    warnings: list[SafetyWarning] = []
    history: list[PrescriptionHistoryResponse] = []


class PrescriptionCancelRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)
