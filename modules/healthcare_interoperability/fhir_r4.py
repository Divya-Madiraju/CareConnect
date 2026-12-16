"""HL7 FHIR R4 resource mapping, bundle export/import, and ABDM sandbox adapter."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.app.models.appointment import Appointment, DoctorProfile
from backend.app.models.audit import AuditEvent
from backend.app.models.ehr import Condition, Encounter, Immunization, VitalSign
from backend.app.models.lab_pharmacy import LabResult
from backend.app.models.organization import Organization
from backend.app.models.patient import Patient, PatientDocument
from backend.app.models.prescription import Prescription


def map_patient_to_fhir(patient: Patient) -> dict[str, Any]:
    identifiers = [
        {"system": "urn:careconnect:mrn", "value": patient.mrn},
    ]
    if patient.national_health_id:
        identifiers.append({"system": "https://healthid.ndhm.gov.in", "value": patient.national_health_id})
    return {
        "resourceType": "Patient",
        "id": patient.id,
        "identifier": identifiers,
        "active": patient.status == "active",
        "name": [{"family": patient.last_name, "given": [patient.first_name]}],
        "gender": patient.gender,
        "birthDate": patient.date_of_birth.isoformat(),
        "telecom": [
            {"system": "phone", "value": patient.phone},
            *([{"system": "email", "value": patient.email}] if patient.email else []),
        ],
    }


def map_practitioner_to_fhir(doctor: DoctorProfile) -> dict[str, Any]:
    return {
        "resourceType": "Practitioner",
        "id": doctor.id,
        "identifier": [{"system": "urn:careconnect:medical-license", "value": doctor.license_number}],
        "name": [{"text": doctor.full_name}],
        "qualification": [{"code": {"text": doctor.qualifications or doctor.specialization}}],
    }


def map_organization_to_fhir(org: Organization) -> dict[str, Any]:
    return {
        "resourceType": "Organization",
        "id": org.id,
        "identifier": [{"system": "urn:careconnect:org-code", "value": org.code}],
        "active": org.is_active,
        "name": org.name,
        "type": [{"text": org.org_type}],
    }


def map_encounter_to_fhir(enc: Encounter) -> dict[str, Any]:
    return {
        "resourceType": "Encounter",
        "id": enc.id,
        "status": "finished" if enc.status == "completed" else "in-progress",
        "class": {"code": enc.encounter_class},
        "subject": {"reference": f"Patient/{enc.patient_id}"},
        "period": {
            "start": enc.started_at.isoformat(),
            **({"end": enc.ended_at.isoformat()} if enc.ended_at else {}),
        },
    }


def map_appointment_to_fhir(appt: Appointment) -> dict[str, Any]:
    return {
        "resourceType": "Appointment",
        "id": appt.id,
        "status": "booked" if appt.status in {"booked", "confirmed"} else appt.status,
        "start": appt.scheduled_start.isoformat(),
        "end": appt.scheduled_end.isoformat(),
        "participant": [
            {"actor": {"reference": f"Patient/{appt.patient_id}"}, "status": "accepted"},
            {"actor": {"reference": f"Practitioner/{appt.doctor_id}"}, "status": "accepted"},
        ],
    }


def map_vital_to_fhir_observations(vital: VitalSign) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    metrics = [
        ("8310-5", "Body temperature", vital.temperature_c, "Cel"),
        ("8867-4", "Heart rate", vital.heart_rate_bpm, "/min"),
        ("2708-6", "Oxygen saturation", vital.spo2_percent, "%"),
    ]
    for loinc, display, val, unit in metrics:
        if val is not None:
            observations.append(
                {
                    "resourceType": "Observation",
                    "id": f"{vital.id}-{loinc}",
                    "status": "final",
                    "code": {"coding": [{"system": "http://loinc.org", "code": loinc, "display": display}]},
                    "subject": {"reference": f"Patient/{vital.patient_id}"},
                    "effectiveDateTime": vital.recorded_at.isoformat(),
                    "valueQuantity": {"value": val, "unit": unit},
                }
            )
    return observations


def map_condition_to_fhir(cond: Condition) -> dict[str, Any]:
    return {
        "resourceType": "Condition",
        "id": cond.id,
        "clinicalStatus": {"coding": [{"code": cond.clinical_status}]},
        "verificationStatus": {"coding": [{"code": cond.verification_status}]},
        "code": {
            "coding": [
                *([{"system": "http://hl7.org/fhir/sid/icd-10", "code": cond.icd10_code}] if cond.icd10_code else [])
            ],
            "text": cond.description,
        },
        "subject": {"reference": f"Patient/{cond.patient_id}"},
    }


def map_prescription_to_fhir(rx: Prescription) -> dict[str, Any]:
    return {
        "resourceType": "MedicationRequest",
        "id": rx.id,
        "status": "active" if rx.status in {"issued", "transmitted", "verified"} else rx.status,
        "intent": "order",
        "subject": {"reference": f"Patient/{rx.patient_id}"},
        "requester": {"display": rx.prescriber_name},
        "medicationCodeableConcept": {
            "text": ", ".join(f"{i.medication_name} ({i.dosage_display})" for i in rx.items),
        },
    }


def map_lab_result_to_fhir_diagnostic_report(result: LabResult, patient_id: str) -> dict[str, Any]:
    return {
        "resourceType": "DiagnosticReport",
        "id": result.id,
        "status": "final" if result.result_status == "released" else "preliminary",
        "subject": {"reference": f"Patient/{patient_id}"},
        "conclusion": result.value_text,
    }


def map_immunization_to_fhir(imm: Immunization) -> dict[str, Any]:
    return {
        "resourceType": "Immunization",
        "id": imm.id,
        "status": "completed",
        "vaccineCode": {
            "coding": [{"code": imm.vaccine_code}] if imm.vaccine_code else [],
            "text": imm.vaccine_name,
        },
        "patient": {"reference": f"Patient/{imm.patient_id}"},
        "occurrenceDateTime": imm.administered_on.isoformat(),
        "lotNumber": imm.lot_number,
    }


def map_document_to_fhir(doc: PatientDocument) -> dict[str, Any]:
    return {
        "resourceType": "DocumentReference",
        "id": doc.id,
        "status": "current",
        "type": {"text": doc.document_type},
        "subject": {"reference": f"Patient/{doc.patient_id}"},
        "content": [{"attachment": {"contentType": doc.mime_type, "title": doc.title}}],
    }


def map_audit_to_fhir(event: AuditEvent) -> dict[str, Any]:
    return {
        "resourceType": "AuditEvent",
        "id": event.id,
        "action": event.action,
        "recorded": event.occurred_at.isoformat(),
        "outcome": "0" if event.outcome == "success" else "4",
        "agent": [{"who": {"identifier": {"value": event.actor_id or "system"}}}],
    }


def build_fhir_bundle(resources: list[dict[str, Any]], *, bundle_type: str = "collection") -> dict[str, Any]:
    return {
        "resourceType": "Bundle",
        "type": bundle_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total": len(resources),
        "entry": [{"resource": res} for res in resources],
    }


def validate_fhir_patient_payload(resource: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if resource.get("resourceType") != "Patient":
        errors.append("resourceType must be 'Patient'.")
    if not resource.get("name"):
        errors.append("Patient.name is required.")
    if not resource.get("birthDate"):
        errors.append("Patient.birthDate is required.")
    return errors


def validate_fhir_bundle_payload(bundle: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if bundle.get("resourceType") != "Bundle":
        errors.append("resourceType must be 'Bundle'.")
    if bundle.get("type") not in {"collection", "document", "transaction", "batch", "searchset"}:
        errors.append("Bundle.type must be a valid FHIR R4 bundle type.")
    entries = bundle.get("entry")
    if not isinstance(entries, list):
        errors.append("Bundle.entry must be a list.")
    else:
        for idx, entry in enumerate(entries):
            res = entry.get("resource") if isinstance(entry, dict) else None
            if not isinstance(res, dict) or not res.get("resourceType"):
                errors.append(f"Bundle.entry[{idx}].resource.resourceType is required.")
    return errors


class AbdmSandboxAdapter:
    """Optional ABDM/ABHA sandbox adapter; does not claim live ABDM certification."""

    mode = "sandbox_simulated"

    @staticmethod
    def validate_abha_format(abha_id: str) -> bool:
        cleaned = abha_id.replace("-", "").strip()
        return cleaned.isdigit() and len(cleaned) == 14

    @classmethod
    def create_consent_artifact_preview(cls, *, abha_id: str, purpose: str) -> dict[str, Any]:
        return {
            "mode": cls.mode,
            "certified": False,
            "abha_id": abha_id,
            "abha_format_valid": cls.validate_abha_format(abha_id),
            "purpose": purpose,
            "status": "sandbox_consent_requested",
        }

    @classmethod
    def link_care_context_preview(
        cls,
        *,
        patient_mrn: str,
        abha_id: str,
        care_contexts: list[str],
    ) -> dict[str, Any]:
        """Simulate ABDM HIP care-context linking payload with explicit sandbox boundary notice."""
        valid = cls.validate_abha_format(abha_id)
        return {
            "mode": cls.mode,
            "certified": False,
            "patient_mrn": patient_mrn,
            "abha_id": abha_id,
            "abha_format_valid": valid,
            "care_contexts": care_contexts,
            "status": "linked_sandbox" if valid and len(care_contexts) > 0 else "validation_failed",
        }
