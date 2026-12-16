"""SQLAlchemy relational models for CareConnect."""

from backend.app.models.appointment import (
    Appointment,
    DoctorProfile,
    DoctorSchedule,
    WaitingListEntry,
)
from backend.app.models.audit import AuditEvent
from backend.app.models.auth import BreakGlassAccessGrant, User, UserSession
from backend.app.models.clinical_workflow import (
    ClinicalHandover,
    ClinicalWorkflowTask,
    DischargePlan,
)
from backend.app.models.continuity_protocols import (
    CapacityPlanSnapshot,
    ClinicalProtocol,
    ClinicalReferral,
    DisasterRecoveryDrill,
)
from backend.app.models.critical_care import (
    AmbulanceDispatch,
    AmbulanceVehicle,
    IcuFlowsheetEntry,
    IcuStay,
    VentilatorObservation,
)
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
from backend.app.models.enterprise import (
    BloodUnit,
    ImagingOrder,
    MedicalEquipment,
    SafetyIncidentReport,
    SurgerySchedule,
    TelemedicineSession,
)
from backend.app.models.financial_intelligence import DepartmentBudget, HospitalExpense
from backend.app.models.governance import (
    AccreditationChecklistItem,
    MedicalRecordArchive,
    StaffCredential,
    WorkforceShiftLog,
)
from backend.app.models.hospital_ops_ext import (
    HospitalCommandAlert,
    HousekeepingTask,
    IncidentInvestigation,
    PatientSatisfactionSurvey,
    PatientTransportRequest,
)
from backend.app.models.lab_pharmacy import (
    LabOrder,
    LabQualityControlRun,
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
from backend.app.models.radiology_ris import (
    CriticalImagingFinding,
    PacsInstanceMetadata,
    PacsSeriesMetadata,
    PacsStudyMetadata,
    RadiologyModality,
    RadiologyReportVersion,
    RadiologySchedule,
)
from backend.app.models.research_preventive import (
    ClinicalTrialStudy,
    ImmunizationCampaignDose,
    PreventiveCareProgram,
    TrialEnrollment,
)
from backend.app.models.specialty_care import (
    BehavioralHealthAssessment,
    ChemotherapyCycle,
    DentalProcedure,
    DialysisSession,
    NeonatalDeliveryOutcome,
    ObstetricRecord,
    OncologyCase,
    PhysiotherapySession,
    RehabCarePlan,
)
from backend.app.models.support_clinical import (
    BioMedicalWasteBatch,
    HandHygieneAudit,
    InfectionSurveillanceCase,
    TherapeuticMealOrder,
)
from backend.app.models.supply_assets import (
    HealthcareVendor,
    HospitalAsset,
    HospitalContract,
    MaintenanceWorkOrder,
    ProcurementOrder,
)

__all__ = [
    "Admission",
    "Allergy",
    "Appointment",
    "AuditEvent",
    "Bed",
    "BloodUnit",
    "Branch",
    "BreakGlassAccessGrant",
    "CapacityPlanSnapshot",
    "ClinicalHandover",
    "ClinicalNote",
    "ClinicalProtocol",
    "ClinicalReferral",
    "ClinicalTrialStudy",
    "ClinicalWorkflowTask",
    "Condition",
    "CriticalImagingFinding",
    "Department",
    "DepartmentBudget",
    "DisasterRecoveryDrill",
    "DischargePlan",
    "DoctorProfile",
    "DoctorSchedule",
    "DrugInteractionReference",
    "EmergencyEncounter",
    "Encounter",
    "HealthcareVendor",
    "Hospital",
    "HospitalAsset",
    "HospitalCommandAlert",
    "HospitalContract",
    "HospitalExpense",
    "HousekeepingTask",
    "ImagingOrder",
    "Immunization",
    "ImmunizationCampaignDose",
    "IncidentInvestigation",
    "InsuranceClaim",
    "InsuranceProvider",
    "Invoice",
    "InvoiceItem",
    "LabOrder",
    "LabQualityControlRun",
    "LabResult",
    "LabSample",
    "LabTestCatalog",
    "MaintenanceWorkOrder",
    "MedicalEquipment",
    "MedicationReference",
    "MedicineBatch",
    "MedicineInventoryItem",
    "NursingAssignment",
    "NursingNote",
    "Organization",
    "PacsInstanceMetadata",
    "PacsSeriesMetadata",
    "PacsStudyMetadata",
    "Patient",
    "PatientConsent",
    "PatientDocument",
    "PatientEmergencyContact",
    "PatientInsurancePolicy",
    "PatientSatisfactionSurvey",
    "PatientTransfer",
    "PatientTransportRequest",
    "Payment",
    "PharmacyDispenseRecord",
    "Prescription",
    "PrescriptionHistory",
    "PrescriptionItem",
    "PreventiveCareProgram",
    "ProcurementOrder",
    "RadiologyModality",
    "RadiologyReportVersion",
    "RadiologySchedule",
    "Refund",
    "Room",
    "SafetyIncidentReport",
    "SurgerySchedule",
    "TelemedicineSession",
    "TrialEnrollment",
    "User",
    "UserSession",
    "VitalSign",
    "WaitingListEntry",
    "Ward",
]
