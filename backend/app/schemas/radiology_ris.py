"""Pydantic schemas for CareConnect Phase 13 Radiology Information System (RIS) Expansion."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ModalityCreate(BaseModel):
    modality_code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    modality_type: Literal["XRAY", "CT", "MRI", "US"]
    department_id: str | None = None
    location: str = Field(min_length=2, max_length=120)
    operational_status: Literal["active", "offline", "decommissioned"] = "active"
    is_available: bool = True
    maintenance_status: Literal["none", "scheduled", "in_maintenance", "calibration_due"] = "none"
    manufacturer: str | None = None
    model_name: str | None = None
    ae_title: str | None = Field(default=None, max_length=64)
    equipment_metadata: dict = Field(default_factory=dict)


class ModalityStatusUpdate(BaseModel):
    operational_status: Literal["active", "offline", "decommissioned"] | None = None
    is_available: bool | None = None
    maintenance_status: Literal["none", "scheduled", "in_maintenance", "calibration_due"] | None = None


class ModalityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    modality_code: str
    name: str
    modality_type: str
    department_id: str | None
    location: str
    operational_status: str
    is_available: bool
    maintenance_status: str
    manufacturer: str | None
    model_name: str | None
    ae_title: str | None


class RadiologyScheduleCreate(BaseModel):
    imaging_order_id: str
    modality_id: str
    start_time: datetime
    end_time: datetime
    assigned_technician_id: str | None = None
    assigned_radiologist_id: str | None = None


class RadiologyRescheduleRequest(BaseModel):
    modality_id: str | None = None
    start_time: datetime
    end_time: datetime
    assigned_technician_id: str | None = None
    assigned_radiologist_id: str | None = None


class RadiologyScheduleCancelRequest(BaseModel):
    cancellation_reason: str = Field(min_length=3, max_length=500)


class RadiologyScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    imaging_order_id: str
    modality_id: str
    schedule_date: date
    start_time: datetime
    end_time: datetime
    assigned_technician_id: str | None
    assigned_radiologist_id: str | None
    scheduling_status: str
    reschedule_count: int
    cancellation_reason: str | None
    cancelled_at: datetime | None


class RadiologyOrderTransitionRequest(BaseModel):
    target_status: Literal["scheduled", "acquired", "preliminary", "verified", "addendum", "cancelled"]
    assigned_radiologist_id: str | None = None
    assigned_technician_id: str | None = None
    examination_technique: str | None = None
    notes: str | None = None


class RadiologyOrderExtendedResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    order_number: str
    patient_id: str
    ordered_by_user_id: str
    modality: str
    body_part: str
    clinical_indication: str
    status: str
    assigned_radiologist_id: str | None
    assigned_technician_id: str | None
    scheduled_at: datetime | None
    acquired_at: datetime | None
    preliminary_at: datetime | None
    verified_at: datetime | None
    examination_technique: str | None
    report_findings: str | None
    impression: str | None
    recommendations: str | None
    report_verified_by: str | None
    transition_history: list[dict]
    created_at: datetime


class PaginatedRadiologyWorklistResponse(BaseModel):
    items: list[RadiologyOrderExtendedResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class RadiologyPreliminaryReportRequest(BaseModel):
    clinical_indication: str | None = None
    examination_technique: str | None = None
    findings: str = Field(min_length=3)
    impression: str | None = None
    recommendations: str | None = None


class RadiologyVerifyReportRequest(BaseModel):
    clinical_indication: str | None = None
    examination_technique: str | None = None
    findings: str = Field(min_length=3)
    impression: str = Field(min_length=2)
    recommendations: str | None = None


class RadiologyAddendumRequest(BaseModel):
    addendum_reason: str = Field(min_length=3, max_length=500)
    findings: str = Field(min_length=3)
    impression: str | None = None
    recommendations: str | None = None


class RadiologyReportVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    imaging_order_id: str
    version_number: int
    report_stage: str
    clinical_indication: str
    examination_technique: str | None
    findings: str
    impression: str | None
    recommendations: str | None
    addendum_reason: str | None
    author_user_id: str
    verified_by_user_id: str | None
    verified_at: datetime | None
    created_at: datetime


class PacsStudyCreate(BaseModel):
    imaging_order_id: str
    study_instance_uid: str = Field(min_length=5, max_length=64)
    accession_number: str = Field(min_length=3, max_length=64)
    study_description: str = Field(min_length=2, max_length=240)
    study_datetime: datetime | None = None
    performing_department_id: str | None = None
    pacs_ae_title: str = Field(default="CARECONNECT_PACS_SANDBOX", min_length=2, max_length=64)
    pacs_endpoint_url: str | None = None
    external_study_ref: str | None = None


class PacsSeriesCreate(BaseModel):
    series_instance_uid: str = Field(min_length=5, max_length=64)
    series_number: int = Field(default=1, ge=1)
    modality_type: Literal["XRAY", "CT", "MRI", "US"]
    series_description: str | None = None
    body_part_examined: str | None = None


class PacsInstanceCreate(BaseModel):
    sop_instance_uid: str = Field(min_length=5, max_length=64)
    sop_class_uid: str = Field(default="1.2.840.10008.5.1.4.1.1.2", min_length=5, max_length=64)
    instance_number: int = Field(default=1, ge=1)
    external_object_uri: str | None = None


class PacsStudyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    imaging_order_id: str
    study_instance_uid: str
    accession_number: str
    modality_type: str
    study_description: str
    study_datetime: datetime
    pacs_ae_title: str
    integration_status: str
    external_study_ref: str | None


class PacsSeriesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    study_id: str
    series_instance_uid: str
    series_number: int
    modality_type: str
    series_description: str | None
    body_part_examined: str | None


class PacsInstanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    series_id: str
    sop_instance_uid: str
    sop_class_uid: str
    instance_number: int
    external_object_uri: str | None


class CriticalFindingCreate(BaseModel):
    imaging_order_id: str
    finding_classification: Literal[
        "pneumothorax",
        "intracranial_hemorrhage",
        "pulmonary_embolism",
        "aortic_dissection",
        "bowel_perforation",
        "acute_stroke",
        "other_critical",
    ]
    criticality_reason: str = Field(min_length=5)
    intended_clinician_id: str


class CriticalFindingAcknowledgeRequest(BaseModel):
    acknowledgment_notes: str | None = Field(default=None, max_length=500)


class CriticalFindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    imaging_order_id: str
    finding_classification: str
    criticality_reason: str
    reporting_radiologist_id: str
    intended_clinician_id: str
    notification_status: str
    escalation_status: str
    acknowledgment_status: str
    acknowledged_by_user_id: str | None
    acknowledged_at: datetime | None
    acknowledgment_notes: str | None
    escalated_at: datetime
    escalation_history: list[dict]
