"""Pydantic schemas for patient registration, contacts, consents, deduplication, and export."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class PatientCreate(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    date_of_birth: date
    gender: Literal["female", "male", "other", "unknown"]
    blood_group: str | None = Field(default=None, max_length=8)
    phone: str = Field(min_length=6, max_length=32)
    email: EmailStr | None = None
    address_line1: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    national_health_id: str | None = Field(default=None, max_length=64)
    communication_preference: Literal["in_app", "email", "sms"] = "in_app"
    preferred_language: str = "en"
    user_id: str | None = None
    allow_duplicate_override: bool = False


class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    blood_group: str | None = Field(default=None, max_length=8)
    phone: str | None = Field(default=None, min_length=6, max_length=32)
    email: EmailStr | None = None
    address_line1: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    status: Literal["active", "inactive", "deceased"] | None = None
    communication_preference: Literal["in_app", "email", "sms"] | None = None
    preferred_language: str | None = None


class EmergencyContactCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    relationship_type: str = Field(min_length=2, max_length=60)
    phone: str = Field(min_length=6, max_length=32)
    email: EmailStr | None = None
    is_primary: bool = True


class EmergencyContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    full_name: str
    relationship_type: str
    phone: str
    email: str | None
    is_primary: bool


class PatientConsentCreate(BaseModel):
    consent_type: Literal["treatment", "data_exchange", "telemedicine", "research", "notifications"]
    scope: str = Field(min_length=2, max_length=120)
    granted: bool = True
    expires_at: datetime | None = None
    notes: str | None = None


class PatientConsentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    consent_type: str
    scope: str
    granted: bool
    granted_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


class DuplicateCheckRequest(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: date
    phone: str | None = None
    email: EmailStr | None = None


class DuplicateCandidate(BaseModel):
    patient_id: str
    mrn: str
    full_name: str
    date_of_birth: date
    phone: str
    match_reason: str


class ScoredDuplicateCandidate(DuplicateCandidate):
    confidence_score: float
    risk_level: Literal["low", "moderate", "high"]


class PatientConsentSummaryResponse(BaseModel):
    patient_id: str
    total_records: int
    active_count: int
    revoked_count: int
    expired_count: int
    expiring_soon_count: int
    active_consent_types: list[str]


class PatientResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    mrn: str
    user_id: str | None
    first_name: str
    last_name: str
    date_of_birth: date
    gender: str
    blood_group: str | None
    phone: str
    email: str | None
    city: str | None
    state: str | None
    national_health_id: str | None
    status: str
    communication_preference: str
    preferred_language: str
    created_at: datetime


class PatientDetailResponse(PatientResponse):
    contacts: list[EmergencyContactResponse] = []
    consents: list[PatientConsentResponse] = []


class PatientExportBundle(BaseModel):
    exported_at: datetime
    organization_id: str
    exported_by: str
    patient: PatientDetailResponse
