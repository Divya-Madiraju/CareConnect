"""Hospital command center alerts, patient transport, housekeeping turnover, incident RCA, and satisfaction models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class HospitalCommandAlert(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "hospital_command_alerts"

    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    alert_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    surge_tier: Mapped[str] = mapped_column(String(24), default="green", nullable=False)  # green, amber, red, black
    diversion_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PatientTransportRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "patient_transport_requests"

    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    origin_location: Mapped[str] = mapped_column(String(120), nullable=False)
    destination_location: Mapped[str] = mapped_column(String(120), nullable=False)
    transport_mode: Mapped[str] = mapped_column(String(32), default="wheelchair", nullable=False)  # wheelchair, stretcher, icu_bed
    oxygen_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    priority: Mapped[str] = mapped_column(String(24), default="routine", nullable=False)
    porter_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="requested", nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HousekeepingTask(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "housekeeping_tasks"

    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    bed_id: Mapped[str | None] = mapped_column(ForeignKey("beds.id", ondelete="SET NULL"), nullable=True, index=True)
    location_label: Mapped[str] = mapped_column(String(120), nullable=False)
    cleaning_type: Mapped[str] = mapped_column(String(32), default="discharge_turnover", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    verified_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IncidentInvestigation(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "incident_investigations"

    incident_report_id: Mapped[str] = mapped_column(
        ForeignKey("quality_safety_incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    investigator_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    severity_tier: Mapped[str] = mapped_column(String(24), default="moderate", nullable=False)
    root_cause_summary: Mapped[str] = mapped_column(Text, nullable=False)
    corrective_actions: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="investigating", nullable=False, index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PatientSatisfactionSurvey(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "patient_satisfaction_surveys"

    patient_id: Mapped[str | None] = mapped_column(ForeignKey("patients.id", ondelete="SET NULL"), nullable=True, index=True)
    department_id: Mapped[str | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    overall_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    communication_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    cleanliness_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    nps_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..10
    service_category: Mapped[str] = mapped_column(String(48), default="outpatient", nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
