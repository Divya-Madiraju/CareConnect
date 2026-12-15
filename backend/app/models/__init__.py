"""SQLAlchemy relational models for CareConnect."""

from backend.app.models.audit import AuditEvent
from backend.app.models.auth import BreakGlassAccessGrant, User, UserSession
from backend.app.models.organization import Branch, Department, Hospital, Organization
from backend.app.models.patient import (
    Patient,
    PatientConsent,
    PatientDocument,
    PatientEmergencyContact,
)

__all__ = [
    "AuditEvent",
    "Branch",
    "BreakGlassAccessGrant",
    "Department",
    "Hospital",
    "Organization",
    "Patient",
    "PatientConsent",
    "PatientDocument",
    "PatientEmergencyContact",
    "User",
    "UserSession",
]
