"""SQLAlchemy relational models for CareConnect."""

from backend.app.models.appointment import (
    Appointment,
    DoctorProfile,
    DoctorSchedule,
    WaitingListEntry,
)
from backend.app.models.audit import AuditEvent
from backend.app.models.auth import BreakGlassAccessGrant, User, UserSession
from backend.app.models.billing import (
    InsuranceClaim,
    InsuranceProvider,
    Invoice,
    InvoiceItem,
    PatientInsurancePolicy,
    Payment,
    Refund,
)
from backend.app.models.ehr import (
    Allergy,
    ClinicalNote,
    Condition,
    Encounter,
    Immunization,
    VitalSign,
)
from backend.app.models.lab_pharmacy import (
    LabOrder,
    LabResult,
    LabSample,
    LabTestCatalog,
    MedicineBatch,
    MedicineInventoryItem,
    PharmacyDispenseRecord,
)
from backend.app.models.operations import (
    Admission,
    Bed,
    EmergencyEncounter,
    NursingAssignment,
    NursingNote,
    PatientTransfer,
    Room,
    Ward,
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
    "Admission",
    "Allergy",
    "Appointment",
    "AuditEvent",
    "Bed",
    "Branch",
    "BreakGlassAccessGrant",
    "ClinicalNote",
    "Condition",
    "Department",
    "DoctorProfile",
    "DoctorSchedule",
    "DrugInteractionReference",
    "EmergencyEncounter",
    "Encounter",
    "Hospital",
    "Immunization",
    "InsuranceClaim",
    "InsuranceProvider",
    "Invoice",
    "InvoiceItem",
    "LabOrder",
    "LabResult",
    "LabSample",
    "LabTestCatalog",
    "MedicationReference",
    "MedicineBatch",
    "MedicineInventoryItem",
    "NursingAssignment",
    "NursingNote",
    "Organization",
    "Patient",
    "PatientConsent",
    "PatientDocument",
    "PatientEmergencyContact",
    "PatientInsurancePolicy",
    "PatientTransfer",
    "Payment",
    "PharmacyDispenseRecord",
    "Prescription",
    "PrescriptionHistory",
    "PrescriptionItem",
    "Refund",
    "Room",
    "User",
    "UserSession",
    "VitalSign",
    "WaitingListEntry",
    "Ward",
]
