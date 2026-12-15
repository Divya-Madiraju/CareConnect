"""ICU critical care, ventilator telemetry, flowsheets, and ambulance dispatch models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import (
    AuditAttributionMixin,
    Base,
    SoftDeleteMixin,
    TenantMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class IcuStay(
    Base,
    UUIDPrimaryKeyMixin,
    TimestampMixin,
    SoftDeleteMixin,
    TenantMixin,
    AuditAttributionMixin,
):
    __tablename__ = "icu_stays"

    icu_stay_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    admission_id: Mapped[str | None] = mapped_column(ForeignKey("admissions.id", ondelete="SET NULL"), nullable=True)
    attending_doctor_id: Mapped[str] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False)
    icu_unit_type: Mapped[str] = mapped_column(String(32), default="medical", nullable=False)
    acuity_level: Mapped[str] = mapped_column(String(24), default="high", nullable=False)
    ventilator_dependent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    isolation_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    admitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stepdown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VentilatorObservation(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "icu_ventilator_observations"

    icu_stay_id: Mapped[str] = mapped_column(ForeignKey("icu_stays.id", ondelete="CASCADE"), nullable=False, index=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    ventilation_mode: Mapped[str] = mapped_column(String(24), nullable=False)  # AC/VC, SIMV, PSV, CPAP, HFNC
    fio2_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    peep_cmh2o: Mapped[float] = mapped_column(Float, nullable=False)
    tidal_volume_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    respiratory_rate_set: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_pressure_cmh2o: Mapped[float | None] = mapped_column(Float, nullable=True)
    spo2_percent: Mapped[float] = mapped_column(Float, nullable=False)
    weaning_candidate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class IcuFlowsheetEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "icu_flowsheet_entries"

    icu_stay_id: Mapped[str] = mapped_column(ForeignKey("icu_stays.id", ondelete="CASCADE"), nullable=False, index=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_by_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    fluid_intake_ml: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    urine_output_ml: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    net_balance_ml: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gcs_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_mmhg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vasopressor_infusion: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AmbulanceVehicle(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, TenantMixin):
    __tablename__ = "ambulance_vehicles"
    __table_args__ = (UniqueConstraint("organization_id", "vehicle_number", name="uq_amb_org_veh"),)

    vehicle_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    unit_type: Mapped[str] = mapped_column(String(24), default="ALS", nullable=False)  # BLS, ALS, neonatal, air
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    crew_lead_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="available", nullable=False, index=True)


class AmbulanceDispatch(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "ambulance_dispatches"

    mission_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    ambulance_id: Mapped[str] = mapped_column(ForeignKey("ambulance_vehicles.id", ondelete="RESTRICT"), nullable=False, index=True)
    destination_branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    patient_id: Mapped[str | None] = mapped_column(ForeignKey("patients.id", ondelete="SET NULL"), nullable=True)
    caller_contact: Mapped[str] = mapped_column(String(40), nullable=False)
    pickup_location: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), default="code_1_emergent", nullable=False)
    eta_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chief_complaint: Mapped[str] = mapped_column(String(255), nullable=False)
    pre_hospital_vitals_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    handover_ed_encounter_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="dispatched", nullable=False, index=True)
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
