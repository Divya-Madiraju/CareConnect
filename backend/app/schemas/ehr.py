"""Pydantic schemas for EHR encounters, versioned clinical notes, allergies, conditions, vitals, and immunizations."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class EncounterCreate(BaseModel):
    patient_id: str
    doctor_id: str
    appointment_id: str | None = None
    encounter_class: Literal["outpatient", "inpatient", "emergency", "telemedicine"] = "outpatient"
    chief_complaint: str | None = Field(default=None, max_length=255)


class EncounterCompleteRequest(BaseModel):
    follow_up_instructions: str | None = None


class EncounterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    encounter_number: str
    patient_id: str
    doctor_id: str
    department_id: str
    appointment_id: str | None
    encounter_class: str
    status: str
    chief_complaint: str | None
    started_at: datetime
    ended_at: datetime | None
    follow_up_instructions: str | None


class ClinicalNoteCreate(BaseModel):
    encounter_id: str
    note_type: Literal["soap", "progress", "consultation", "discharge"] = "soap"
    subjective: str | None = None
    objective: str | None = None
    assessment: str | None = None
    plan: str | None = None
    content: str = Field(min_length=1)
    sign_immediately: bool = False


class ClinicalNoteRevisionCreate(BaseModel):
    subjective: str | None = None
    objective: str | None = None
    assessment: str | None = None
    plan: str | None = None
    content: str = Field(min_length=1)
    sign_immediately: bool = False


class ClinicalNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    note_group_id: str
    encounter_id: str
    patient_id: str
    author_user_id: str
    note_type: str
    subjective: str | None
    objective: str | None
    assessment: str | None
    plan: str | None
    content: str
    version_number: int
    is_current_version: bool
    previous_version_id: str | None
    is_signed: bool
    created_at: datetime


class AllergyCreate(BaseModel):
    substance: str = Field(min_length=1, max_length=160)
    category: Literal["medication", "food", "environment", "other"] = "medication"
    severity: Literal["mild", "moderate", "severe", "life_threatening"] = "moderate"
    reaction: str | None = None


class AllergyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    substance: str
    category: str
    severity: str
    reaction: str | None
    status: str


class ConditionCreate(BaseModel):
    encounter_id: str | None = None
    icd10_code: str | None = Field(default=None, max_length=24)
    description: str = Field(min_length=2, max_length=255)
    clinical_status: Literal["active", "resolved", "remission"] = "active"
    verification_status: Literal["provisional", "confirmed", "differential"] = "confirmed"
    onset_date: date | None = None


class ConditionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    encounter_id: str | None
    icd10_code: str | None
    description: str
    clinical_status: str
    verification_status: str
    onset_date: date | None


class VitalSignCreate(BaseModel):
    encounter_id: str | None = None
    temperature_c: float | None = Field(default=None, ge=30.0, le=45.0)
    heart_rate_bpm: int | None = Field(default=None, ge=20, le=280)
    systolic_bp: int | None = Field(default=None, ge=40, le=300)
    diastolic_bp: int | None = Field(default=None, ge=20, le=200)
    respiratory_rate: int | None = Field(default=None, ge=4, le=80)
    spo2_percent: float | None = Field(default=None, ge=40.0, le=100.0)
    weight_kg: float | None = Field(default=None, ge=0.5, le=500.0)
    height_cm: float | None = Field(default=None, ge=20.0, le=260.0)


class VitalSignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    encounter_id: str | None
    recorded_at: datetime
    temperature_c: float | None
    heart_rate_bpm: int | None
    systolic_bp: int | None
    diastolic_bp: int | None
    respiratory_rate: int | None
    spo2_percent: float | None
    weight_kg: float | None
    height_cm: float | None


class ImmunizationCreate(BaseModel):
    vaccine_name: str = Field(min_length=2, max_length=160)
    vaccine_code: str | None = None
    dose_number: int = Field(default=1, ge=1)
    administered_on: date
    lot_number: str | None = None
    notes: str | None = None


class ImmunizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    vaccine_name: str
    vaccine_code: str | None
    dose_number: int
    administered_on: date
    lot_number: str | None


class LongitudinalRecordResponse(BaseModel):
    patient_id: str
    encounters: list[EncounterResponse]
    current_notes: list[ClinicalNoteResponse]
    allergies: list[AllergyResponse]
    conditions: list[ConditionResponse]
    vitals: list[VitalSignResponse]
    immunizations: list[ImmunizationResponse]


class News2Response(BaseModel):
    patient_id: str
    vital_sign_id: str | None
    recorded_at: datetime | None
    total_score: int
    risk_band: Literal["low", "low_medium", "medium", "high"]
    parameter_scores: dict[str, int]
    advisory_note: str


class EncounterCompletenessResponse(BaseModel):
    encounter_id: str
    encounter_number: str
    completeness_score_pct: int
    has_vitals: bool
    has_signed_note: bool
    has_complete_soap_sections: bool
    has_coded_condition: bool
    missing_items: list[str]
