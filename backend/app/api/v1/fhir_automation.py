"""HL7 FHIR R4 interoperability, ABDM sandbox, and workflow automation API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal, get_current_principal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.ehr import Condition, Encounter, Immunization, VitalSign
from backend.app.models.lab_pharmacy import LabOrder, LabResult
from backend.app.models.patient import Patient
from backend.app.models.prescription import Prescription
from backend.app.repositories.base import TenantScopedRepository
from modules.automation_engine.engine import WorkflowAutomationEngine
from modules.healthcare_interoperability.fhir_r4 import (
    AbdmSandboxAdapter,
    build_fhir_bundle,
    map_condition_to_fhir,
    map_encounter_to_fhir,
    map_immunization_to_fhir,
    map_lab_result_to_fhir_diagnostic_report,
    map_patient_to_fhir,
    map_prescription_to_fhir,
    map_vital_to_fhir_observations,
    validate_fhir_bundle_payload,
    validate_fhir_patient_payload,
)

fhir_router = APIRouter(prefix="/fhir", tags=["interoperability-fhir"])
automation_router = APIRouter(prefix="/automation", tags=["workflow-automation"])

_automation_engine = WorkflowAutomationEngine()


class AbdmConsentPreviewRequest(BaseModel):
    abha_id: str = Field(min_length=14, max_length=20)
    purpose: str = Field(min_length=3, max_length=160)


class AbdmCareContextLinkRequest(BaseModel):
    patient_id: str
    abha_id: str = Field(min_length=14, max_length=20)
    care_contexts: list[str] = Field(min_length=1)


class WorkflowTriggerRequest(BaseModel):
    trigger_event: str = Field(min_length=3, max_length=100)
    recipient: str = Field(min_length=2, max_length=160)
    subject: str = Field(min_length=2, max_length=160)
    body: str = Field(min_length=2, max_length=2000)
    approved_by: str | None = None


@fhir_router.get("/Patient/{patient_id}/$everything")
def export_patient_fhir_bundle(
    patient_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> dict:
    patient = TenantScopedRepository(Patient, db).get_by_id(patient_id, principal.organization_id)
    resources: list[dict] = [map_patient_to_fhir(patient)]

    encounters = db.scalars(
        select(Encounter).where(Encounter.organization_id == principal.organization_id, Encounter.patient_id == patient.id)
    ).all()
    resources.extend(map_encounter_to_fhir(e) for e in encounters)

    conditions = db.scalars(
        select(Condition).where(Condition.organization_id == principal.organization_id, Condition.patient_id == patient.id)
    ).all()
    resources.extend(map_condition_to_fhir(c) for c in conditions)

    vitals = db.scalars(
        select(VitalSign).where(VitalSign.organization_id == principal.organization_id, VitalSign.patient_id == patient.id)
    ).all()
    for v in vitals:
        resources.extend(map_vital_to_fhir_observations(v))

    prescriptions = db.scalars(
        select(Prescription).where(Prescription.organization_id == principal.organization_id, Prescription.patient_id == patient.id)
    ).all()
    resources.extend(map_prescription_to_fhir(rx) for rx in prescriptions)

    immunizations = db.scalars(
        select(Immunization).where(Immunization.organization_id == principal.organization_id, Immunization.patient_id == patient.id)
    ).all()
    resources.extend(map_immunization_to_fhir(imm) for imm in immunizations)

    released_labs = db.scalars(
        select(LabResult)
        .join(LabOrder, LabResult.lab_order_id == LabOrder.id)
        .where(
            LabResult.organization_id == principal.organization_id,
            LabOrder.patient_id == patient.id,
            LabResult.result_status == "released",
        )
    ).all()
    resources.extend(map_lab_result_to_fhir_diagnostic_report(res, patient.id) for res in released_labs)

    return build_fhir_bundle(resources)


@fhir_router.post("/Bundle/$validate", status_code=status.HTTP_200_OK)
def validate_fhir_bundle(
    bundle: dict,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    errors = validate_fhir_bundle_payload(bundle)
    if errors:
        raise ValidationConflictError("FHIR Bundle validation failed.", details={"errors": errors})
    return {"valid": True, "resourceType": "Bundle", "entry_count": len(bundle.get("entry", []))}


@fhir_router.post("/Patient/$validate", status_code=status.HTTP_200_OK)
def validate_fhir_patient(
    resource: dict,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    errors = validate_fhir_patient_payload(resource)
    if errors:
        raise ValidationConflictError("FHIR Patient validation failed.", details={"errors": errors})
    return {"valid": True, "resourceType": "Patient"}


@fhir_router.post("/abdm/sandbox/consent-preview")
def abdm_sandbox_consent_preview(
    payload: AbdmConsentPreviewRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return AbdmSandboxAdapter.create_consent_artifact_preview(
        abha_id=payload.abha_id,
        purpose=payload.purpose,
    )


@fhir_router.post("/abdm/sandbox/care-context-link")
def abdm_sandbox_care_context_link(
    payload: AbdmCareContextLinkRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> dict:
    patient = TenantScopedRepository(Patient, db).get_by_id(payload.patient_id, principal.organization_id)
    return AbdmSandboxAdapter.link_care_context_preview(
        patient_mrn=patient.mrn,
        abha_id=payload.abha_id,
        care_contexts=payload.care_contexts,
    )


@automation_router.get("/rules")
def list_workflow_rules(
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict]:
    return [vars(r) for r in _automation_engine.rules.values()]


@automation_router.post("/trigger")
def trigger_workflow(
    payload: WorkflowTriggerRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict]:
    logs = _automation_engine.trigger(**payload.model_dump())
    return [vars(entry) for entry in logs]


@automation_router.post("/dry-run")
def dry_run_workflow(
    payload: WorkflowTriggerRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict]:
    return _automation_engine.dry_run(
        trigger_event=payload.trigger_event,
        approved_by=payload.approved_by,
    )


@automation_router.get("/executions/summary")
def get_automation_execution_summary(
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict:
    return _automation_engine.get_execution_summary()
