"""Medical records archiving, healthcare workforce credentials, and hospital accreditation models."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import AuditAttributionMixin, Base, TenantMixin, TimestampMixin, UUIDPrimaryKeyMixin


class MedicalRecordArchive(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "medical_records_archive"

    archive_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True)
    record_category: Mapped[str] = mapped_column(String(60), nullable=False)
    retention_until: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_uri: Mapped[str] = mapped_column(String(255), nullable=False)
    archived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StaffCredential(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "workforce_credentials"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    credential_type: Mapped[str] = mapped_column(String(60), nullable=False)  # medical_license, nursing_reg, bls_acls
    license_number: Mapped[str] = mapped_column(String(80), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(160), nullable=False)
    expires_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)


class WorkforceShiftLog(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin):
    __tablename__ = "workforce_shift_logs"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    week_start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    scheduled_hours: Mapped[float] = mapped_column(Float, nullable=False)
    overtime_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fatigue_alert: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AccreditationChecklistItem(Base, UUIDPrimaryKeyMixin, TimestampMixin, TenantMixin, AuditAttributionMixin):
    __tablename__ = "quality_accreditation_items"

    framework: Mapped[str] = mapped_column(String(32), default="NABH", nullable=False, index=True)  # NABH, JCI, ISO9001
    standard_code: Mapped[str] = mapped_column(String(40), nullable=False)
    chapter_title: Mapped[str] = mapped_column(String(160), nullable=False)
    compliance_status: Mapped[str] = mapped_column(String(24), default="partial", nullable=False)  # compliant, partial, non_compliant
    score_points: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    evidence_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
