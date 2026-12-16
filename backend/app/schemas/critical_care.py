"""Pydantic schemas for ICU management and ambulance dispatch."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class IcuStayCreate(BaseModel):
    patient_id: str
    admission_id: str | None = None
    attending_doctor_id: str
    icu_unit_type: Literal["medical", "surgical", "cardiac", "neuro", "nicu"] = "medical"
    acuity_level: Literal["moderate", "high", "critical"] = "high"
    ventilator_dependent: bool = False
    isolation_required: bool = False


class IcuStayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    icu_stay_number: str
    patient_id: str
    icu_unit_type: str
    acuity_level: str
    ventilator_dependent: bool
    status: str
    admitted_at: datetime


class VentilatorObservationCreate(BaseModel):
    ventilation_mode: Literal["AC/VC", "SIMV", "PSV", "CPAP", "HFNC"]
    fio2_percent: int = Field(ge=21, le=100)
    peep_cmh2o: float = Field(ge=0.0, le=30.0)
    tidal_volume_ml: int = Field(ge=50, le=1200)
    respiratory_rate_set: int = Field(ge=4, le=60)
    peak_pressure_cmh2o: float | None = Field(default=None, ge=0.0, le=80.0)
    spo2_percent: float = Field(ge=40.0, le=100.0)


class VentilatorObservationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    icu_stay_id: str
    ventilation_mode: str
    fio2_percent: int
    peep_cmh2o: float
    spo2_percent: float
    weaning_candidate: bool
    recorded_at: datetime


class IcuFlowsheetCreate(BaseModel):
    fluid_intake_ml: float = Field(ge=0.0)
    urine_output_ml: float = Field(ge=0.0)
    gcs_score: int | None = Field(default=None, ge=3, le=15)
    map_mmhg: int | None = Field(default=None, ge=20, le=200)
    vasopressor_infusion: str | None = None
    notes: str | None = None


class IcuFlowsheetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    icu_stay_id: str
    fluid_intake_ml: float
    urine_output_ml: float
    net_balance_ml: float
    gcs_score: int | None
    map_mmhg: int | None
    recorded_at: datetime


class AmbulanceCreate(BaseModel):
    vehicle_number: str = Field(min_length=2, max_length=40)
    unit_type: Literal["BLS", "ALS", "neonatal", "air"] = "ALS"
    branch_id: str
    crew_lead_name: str = Field(min_length=2, max_length=120)


class AmbulanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    vehicle_number: str
    unit_type: str
    branch_id: str
    crew_lead_name: str
    status: str


class AmbulanceDispatchCreate(BaseModel):
    ambulance_id: str
    destination_branch_id: str
    patient_id: str | None = None
    caller_contact: str = Field(min_length=2, max_length=40)
    pickup_location: str = Field(min_length=3, max_length=255)
    priority: Literal["code_1_emergent", "code_2_urgent", "interfacility"] = "code_1_emergent"
    eta_minutes: int | None = Field(default=15, ge=1, le=240)
    chief_complaint: str = Field(min_length=2, max_length=255)


class AmbulanceHandoverRequest(BaseModel):
    pre_hospital_vitals: dict[str, float | int | str] = Field(default_factory=dict)
    triage_level: int = Field(default=2, ge=1, le=5)
    create_ed_encounter: bool = True


class AmbulanceDispatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    mission_number: str
    ambulance_id: str
    destination_branch_id: str
    priority: str
    eta_minutes: int | None
    chief_complaint: str
    handover_ed_encounter_id: str | None
    status: str


class IcuStayClinicalSummaryResponse(BaseModel):
    icu_stay_id: str
    icu_stay_number: str
    acuity_level: str
    ventilator_dependent: bool
    latest_weaning_candidate: bool | None
    latest_fio2_percent: float | None
    latest_net_balance_ml: float | None
    cumulative_net_balance_ml: float
    flowsheet_entry_count: int


class AmbulanceFleetTelemetryResponse(BaseModel):
    total_units: int
    available_units: int
    dispatched_units: int
    active_missions: int
    completed_missions: int
    average_eta_minutes: float | None
