"""SQLAlchemy relational models for CareConnect."""

from backend.app.models.appointment import (
    Appointment,
    DoctorProfile,
    DoctorSchedule,
    WaitingListEntry,
)
from backend.app.models.audit import AuditEvent
from backend.app.models.auth import BreakGlassAccessGrant, User, UserSession
from backend.app.models.ehr import (
    Allergy,
    ClinicalNote,
    Condition,
    Encounter,
    Immunization,
    VitalSign,
)
from backend.app.models.organization import Branch, Department, Hospital, Organization
from backend.app.models.patient import (
    Patient,
    PatientConsent,
    PatientDocument,
    PatientEmergencyContact,
)
from backend.app.models.prescription import (
    DrugInteractionReference,
    MedicationReference,
    Prescription,
    PrescriptionHistory,
    PrescriptionItem,
)

__all__ = [
    "Allergy",
    "Appointment",
    "AuditEvent",
    "Branch",
    "BreakGlassAccessGrant",
    "ClinicalNote",
    "Condition",
    "Department",
    "DoctorProfile",
    "DoctorSchedule",
    "DrugInteractionReference",
    "Encounter",
    "Hospital",
    "Immunization",
    "MedicationReference",
    "Organization",
    "Patient",
    "PatientConsent",
    "PatientDocument",
    "PatientEmergencyContact",
    "Prescription",
    "PrescriptionHistory",
    "PrescriptionItem",
    "User",
    "UserSession",
    "VitalSign",
    "WaitingListEntry",
]
