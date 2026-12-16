"""Radiology Information System (RIS) models: modalities, scheduling, reporting versions, PACS metadata, and critical findings."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class RadiologyModality(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    __tablename__ = "radiology_modalities"
    __table_args__ = (UniqueConstraint("organization_id", "modality_code", name="uq_rad_modality_org_code"),)

    modality_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    modality_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # XRAY, CT, MRI, US
    department_id: Mapped[str | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    operational_status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    maintenance_status: Mapped[str] = mapped_column(String(24), default="none", nullable=False, index=True)
    manufacturer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ae_title: Mapped[str | None] = mapped_column(String(64), nullable=True)
    equipment_metadata: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class RadiologySchedule(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "radiology_schedules"

    imaging_order_id: Mapped[str] = mapped_column(
        ForeignKey("radiology_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    modality_id: Mapped[str] = mapped_column(
        ForeignKey("radiology_modalities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    schedule_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    assigned_technician_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    assigned_radiologist_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    scheduling_status: Mapped[str] = mapped_column(String(24), default="scheduled", nullable=False, index=True)
    reschedule_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RadiologyReportVersion(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "radiology_report_versions"

    imaging_order_id: Mapped[str] = mapped_column(
        ForeignKey("radiology_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    report_stage: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # preliminary, verified, addendum
    clinical_indication: Mapped[str] = mapped_column(Text, nullable=False)
    examination_technique: Mapped[str | None] = mapped_column(Text, nullable=True)
    findings: Mapped[str] = mapped_column(Text, nullable=False)
    impression: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendations: Mapped[str | None] = mapped_column(Text, nullable=True)
    addendum_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    verified_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PacsStudyMetadata(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "pacs_studies"
    __table_args__ = (
        UniqueConstraint("organization_id", "study_instance_uid", name="uq_pacs_study_uid_org"),
        UniqueConstraint("organization_id", "accession_number", name="uq_pacs_accession_org"),
    )

    imaging_order_id: Mapped[str] = mapped_column(
        ForeignKey("radiology_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    study_instance_uid: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    accession_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    modality_type: Mapped[str] = mapped_column(String(24), nullable=False)
    study_description: Mapped[str] = mapped_column(String(240), nullable=False)
    study_datetime: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    referring_clinician_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    performing_department_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    pacs_ae_title: Mapped[str] = mapped_column(String(64), default="CARECONNECT_PACS_SANDBOX", nullable=False)
    pacs_endpoint_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    integration_status: Mapped[str] = mapped_column(String(32), default="sandbox_registered", nullable=False, index=True)
    external_study_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)


class PacsSeriesMetadata(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "pacs_series"
    __table_args__ = (UniqueConstraint("organization_id", "series_instance_uid", name="uq_pacs_series_uid_org"),)

    study_id: Mapped[str] = mapped_column(ForeignKey("pacs_studies.id", ondelete="CASCADE"), nullable=False, index=True)
    series_instance_uid: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    series_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    modality_type: Mapped[str] = mapped_column(String(24), nullable=False)
    series_description: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body_part_examined: Mapped[str | None] = mapped_column(String(80), nullable=True)


class PacsInstanceMetadata(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "pacs_instances"
    __table_args__ = (UniqueConstraint("organization_id", "sop_instance_uid", name="uq_pacs_sop_uid_org"),)

    series_id: Mapped[str] = mapped_column(ForeignKey("pacs_series.id", ondelete="CASCADE"), nullable=False, index=True)
    sop_instance_uid: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sop_class_uid: Mapped[str] = mapped_column(String(128), default="1.2.840.10008.5.1.4.1.1.2", nullable=False)
    instance_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    external_object_uri: Mapped[str | None] = mapped_column(String(255), nullable=True)


class CriticalImagingFinding(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "radiology_critical_findings"

    imaging_order_id: Mapped[str] = mapped_column(
        ForeignKey("radiology_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    finding_classification: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    criticality_reason: Mapped[str] = mapped_column(Text, nullable=False)
    reporting_radiologist_id: Mapped[str] = mapped_column(String(36), nullable=False)
    intended_clinician_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    notification_status: Mapped[str] = mapped_column(String(24), default="dispatched", nullable=False)
    escalation_status: Mapped[str] = mapped_column(String(24), default="escalated", nullable=False, index=True)
    acknowledgment_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    acknowledged_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledgment_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    escalated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    escalation_history: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
