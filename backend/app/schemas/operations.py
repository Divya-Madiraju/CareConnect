"""Pydantic schemas for wards, beds, admissions, transfers, nursing, and emergency triage."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class WardCreate(BaseModel):
    branch_id: str
    department_id: str | None = None
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    ward_type: Literal["general", "icu", "nicu", "maternity", "surgical", "emergency"] = "general"
    floor_number: str | None = None


class WardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    branch_id: str
    code: str
    name: str
    ward_type: str


class RoomCreate(BaseModel):
    ward_id: str
    room_number: str = Field(min_length=1, max_length=40)
    room_type: str = "standard"


class RoomResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ward_id: str
    room_number: str
    room_type: str


class BedCreate(BaseModel):
    ward_id: str
    room_id: str
    bed_number: str = Field(min_length=1, max_length=32)


class BedResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ward_id: str
    room_id: str
    bed_number: str
    status: str
    current_admission_id: str | None


class AdmissionCreate(BaseModel):
    patient_id: str
    admitting_doctor_id: str
    ward_id: str
    bed_id: str
    admission_type: Literal["elective", "emergency", "maternity", "transfer"] = "elective"
    admission_reason: str = Field(min_length=3)


class AdmissionTransferRequest(BaseModel):
    to_bed_id: str
    reason: str = Field(min_length=3, max_length=255)


class DischargeRequest(BaseModel):
    discharge_summary: str = Field(min_length=5)


class AdmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    admission_number: str
    patient_id: str
    admitting_doctor_id: str
    ward_id: str
    bed_id: str | None
    admission_type: str
    status: str
    admitted_at: datetime | None
    discharged_at: datetime | None
    admission_reason: str
    discharge_summary: str | None
    length_of_stay_hours: float | None = None


class NursingAssignmentCreate(BaseModel):
    nurse_user_id: str
    patient_id: str
    ward_id: str
    shift_label: Literal["morning", "evening", "night"]
    shift_start: datetime
    shift_end: datetime


class NursingNoteCreate(BaseModel):
    patient_id: str
    admission_id: str | None = None
    shift_label: Literal["morning", "evening", "night"]
    note: str = Field(min_length=3)


class NursingNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    admission_id: str | None
    author_user_id: str
    shift_label: str
    note: str
    created_at: datetime


class EmergencyIntakeCreate(BaseModel):
    branch_id: str
    patient_id: str | None = None
    unregistered_patient_alias: str | None = None
    triage_level: int = Field(ge=1, le=5)
    chief_complaint: str = Field(min_length=2, max_length=255)
    assigned_clinician_id: str | None = None


class EmergencyDispositionRequest(BaseModel):
    disposition: Literal["discharged", "admitted", "transferred", "observation"]
    notes: str | None = None


class EmergencyEncounterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    triage_number: str
    patient_id: str | None
    unregistered_patient_alias: str | None
    branch_id: str
    triage_level: int
    chief_complaint: str
    assigned_clinician_id: str | None
    status: str
    arrived_at: datetime
    disposition: str | None


class WardOccupancyItem(BaseModel):
    ward_id: str
    ward_name: str
    ward_type: str
    total_beds: int
    occupied_beds: int
    available_beds: int
    occupancy_rate_pct: float


class BedOccupancySummaryResponse(BaseModel):
    total_beds: int
    occupied_beds: int
    available_beds: int
    overall_occupancy_rate_pct: float
    wards: list[WardOccupancyItem]


class EmergencySlaItem(BaseModel):
    encounter_id: str
    triage_number: str
    triage_level: int
    chief_complaint: str
    wait_minutes: float
    sla_target_minutes: int
    sla_breached: bool


class EmergencySlaStatusResponse(BaseModel):
    active_count: int
    breached_count: int
    items: list[EmergencySlaItem]
