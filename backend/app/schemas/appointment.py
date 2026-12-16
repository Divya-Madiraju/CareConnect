"""Pydantic schemas for doctor profiles, availability slots, appointments, and waitlists."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DoctorProfileCreate(BaseModel):
    user_id: str
    department_id: str
    branch_id: str
    full_name: str = Field(min_length=2, max_length=160)
    license_number: str = Field(min_length=3, max_length=80)
    specialization: str = Field(min_length=2, max_length=120)
    qualifications: str | None = None
    consultation_duration_minutes: int = Field(default=20, ge=5, le=120)
    consultation_fee: float = Field(default=0.0, ge=0)


class DoctorProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    user_id: str
    department_id: str
    branch_id: str
    full_name: str
    license_number: str
    specialization: str
    qualifications: str | None
    consultation_duration_minutes: int
    consultation_fee: float
    is_accepting_appointments: bool


class DoctorScheduleCreate(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    slot_duration_minutes: int = Field(default=20, ge=5, le=120)


class DoctorScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    doctor_id: str
    day_of_week: int
    start_time: time
    end_time: time
    slot_duration_minutes: int
    is_active: bool


class AvailableSlotResponse(BaseModel):
    start: datetime
    end: datetime
    is_available: bool


class AppointmentCreate(BaseModel):
    patient_id: str
    doctor_id: str
    scheduled_start: datetime
    appointment_type: Literal["scheduled", "walk_in", "telemedicine", "follow_up"] = "scheduled"
    reason: str | None = Field(default=None, max_length=255)
    notes: str | None = None


class AppointmentRescheduleRequest(BaseModel):
    new_scheduled_start: datetime
    reason: str | None = None


class AppointmentCancelRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    appointment_number: str
    patient_id: str
    doctor_id: str
    department_id: str
    branch_id: str
    scheduled_start: datetime
    scheduled_end: datetime
    appointment_type: str
    status: str
    reason: str | None
    cancelled_reason: str | None
    rescheduled_from_id: str | None


class WaitlistCreate(BaseModel):
    patient_id: str
    doctor_id: str
    preferred_date: date
    priority: Literal["routine", "urgent"] = "routine"
    notes: str | None = None


class WaitlistResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    doctor_id: str
    department_id: str
    preferred_date: date
    priority: str
    status: str
    notes: str | None


class WaitlistPromoteRequest(BaseModel):
    scheduled_start: datetime
    reason: str | None = "Promoted from priority waitlist"


class ProviderAvailabilitySummary(BaseModel):
    doctor_id: str
    doctor_name: str
    specialization: str
    department_id: str
    total_slots: int
    available_slots: int
    first_available_start: datetime | None
