"""Digital prescription service with allergy, duplicate, interaction, dose safety checks, and PDF export."""

from __future__ import annotations

import io
import json
import uuid
from datetime import date, datetime, timezone

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.ehr import Allergy
from backend.app.models.patient import Patient
from backend.app.models.prescription import (
    DrugInteractionReference,
    MedicationReference,
    Prescription,
    PrescriptionHistory,
    PrescriptionItem,
)
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.prescription import (
    DrugInteractionCreate,
    MedicationReferenceCreate,
    PrescriptionCancelRequest,
    PrescriptionCreate,
    PrescriptionResponse,
    SafetyWarning,
)
from backend.app.services.audit_service import AuditService


class PrescriptionService:
    """Manages prescriber-authored orders, validated clinical safety checks, pharmacy verification, and PDFs."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.rx_repo = TenantScopedRepository(Prescription, session)
        self.audit = AuditService(session)

    def add_medication_reference(
        self,
        principal: AuthenticatedPrincipal,
        payload: MedicationReferenceCreate,
    ) -> MedicationReference:
        ref = MedicationReference(
            organization_id=principal.organization_id,
            **payload.model_dump(),
        )
        self.session.add(ref)
        self.session.flush()
        self.session.refresh(ref)
        return ref

    def add_drug_interaction(
        self,
        principal: AuthenticatedPrincipal,
        payload: DrugInteractionCreate,
    ) -> DrugInteractionReference:
        ref = DrugInteractionReference(
            organization_id=principal.organization_id,
            drug_a_generic=payload.drug_a_generic.strip().lower(),
            drug_b_generic=payload.drug_b_generic.strip().lower(),
            severity=payload.severity,
            clinical_effect=payload.clinical_effect,
            management_guidance=payload.management_guidance,
        )
        self.session.add(ref)
        self.session.flush()
        self.session.refresh(ref)
        return ref

    def evaluate_safety(
        self,
        organization_id: str,
        patient_id: str,
        payload: PrescriptionCreate,
    ) -> list[SafetyWarning]:
        warnings: list[SafetyWarning] = []

        # 1. Allergy check against patient's active allergies
        allergies = self.session.scalars(
            select(Allergy).where(
                Allergy.organization_id == organization_id,
                Allergy.patient_id == patient_id,
                Allergy.is_deleted.is_(False),
                Allergy.status == "active",
            )
        ).all()
        allergy_terms = [(a.substance.lower(), a.severity) for a in allergies]

        # 2. Active prescriptions for duplicate therapy and drug interaction checks
        active_rx = self.session.scalars(
            select(Prescription).where(
                Prescription.organization_id == organization_id,
                Prescription.patient_id == patient_id,
                Prescription.is_deleted.is_(False),
                Prescription.status.in_(["issued", "transmitted", "verified", "dispensed"]),
            )
        ).all()
        active_generics = {
            item.generic_name.strip().lower()
            for rx in active_rx
            for item in rx.items
        }

        new_generics = [item.generic_name.strip().lower() for item in payload.items]
        seen_in_order: set[str] = set()

        # Patient age lookup for pediatric safety advisories
        patient = self.patient_repo.get_by_id(patient_id, organization_id)
        patient_age_years: int | None = None
        if patient.date_of_birth is not None:
            today = date.today()
            dob = patient.date_of_birth
            patient_age_years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

        for item in payload.items:
            gen = item.generic_name.strip().lower()

            if patient_age_years is not None and patient_age_years < 16 and gen in {"aspirin", "acetylsalicylic acid"}:
                warnings.append(
                    SafetyWarning(
                        warning_type="pediatric_caution",
                        severity="critical",
                        medication=item.medication_name,
                        message="Salicylates (aspirin) carry Reye syndrome risk in patients under 16 years.",
                    )
                )

            # Allergy cross-check
            for substance, severity in allergy_terms:
                if substance in gen or gen in substance or substance in item.medication_name.lower():
                    warnings.append(
                        SafetyWarning(
                            warning_type="allergy",
                            severity="critical" if severity in {"severe", "life_threatening"} else "high",
                            medication=item.medication_name,
                            message=f"Patient has recorded {severity} allergy to '{substance}'.",
                        )
                    )

            # Duplicate medication check (within order or against active prescriptions)
            if gen in seen_in_order or gen in active_generics:
                warnings.append(
                    SafetyWarning(
                        warning_type="duplicate_therapy",
                        severity="warning",
                        medication=item.medication_name,
                        message=f"Duplicate active therapy detected for generic '{item.generic_name}'.",
                    )
                )
            seen_in_order.add(gen)

            # Dose range validation against reference table
            med_ref = self.session.scalar(
                select(MedicationReference).where(
                    MedicationReference.organization_id == organization_id,
                    MedicationReference.generic_name.ilike(gen),
                )
            )
            if med_ref is not None and item.dosage_mg is not None:
                daily_dose = item.dosage_mg * item.doses_per_day
                if med_ref.max_daily_dose_mg is not None and daily_dose > med_ref.max_daily_dose_mg:
                    warnings.append(
                        SafetyWarning(
                            warning_type="dose_range",
                            severity="high",
                            medication=item.medication_name,
                            message=(
                                f"Calculated daily dose ({daily_dose} mg/day) exceeds reference maximum "
                                f"({med_ref.max_daily_dose_mg} mg/day)."
                            ),
                        )
                    )
                elif med_ref.min_daily_dose_mg is not None and daily_dose < med_ref.min_daily_dose_mg:
                    warnings.append(
                        SafetyWarning(
                            warning_type="dose_range",
                            severity="warning",
                            medication=item.medication_name,
                            message=(
                                f"Calculated daily dose ({daily_dose} mg/day) is below reference minimum "
                                f"({med_ref.min_daily_dose_mg} mg/day)."
                            ),
                        )
                    )

        # 3. Drug-drug interaction checks across new + active generics using curated reference table
        combined_generics = sorted(active_generics.union(new_generics))
        if len(combined_generics) >= 2:
            interactions = self.session.scalars(
                select(DrugInteractionReference).where(
                    DrugInteractionReference.organization_id == organization_id,
                    or_(
                        DrugInteractionReference.drug_a_generic.in_(combined_generics),
                        DrugInteractionReference.drug_b_generic.in_(combined_generics),
                    ),
                )
            ).all()
            combined_set = set(combined_generics)
            new_set = set(new_generics)
            for ix in interactions:
                a = ix.drug_a_generic.lower()
                b = ix.drug_b_generic.lower()
                if a in combined_set and b in combined_set and (a in new_set or b in new_set):
                    sev = "critical" if ix.severity == "contraindicated" else ("high" if ix.severity == "major" else "warning")
                    warnings.append(
                        SafetyWarning(
                            warning_type="drug_interaction",
                            severity=sev,
                            medication=f"{a} + {b}",
                            message=f"{ix.severity.upper()} interaction: {ix.clinical_effect}. Guidance: {ix.management_guidance}",
                        )
                    )

        return warnings

    def preview_safety(
        self,
        organization_id: str,
        payload: PrescriptionCreate,
    ) -> dict:
        """Run non-persisting prescription safety check for pre-sign-off clinical review."""
        patient = self.patient_repo.get_by_id(payload.patient_id, organization_id)
        warnings = self.evaluate_safety(organization_id, patient.id, payload)
        age_years: int | None = None
        if patient.date_of_birth is not None:
            today = date.today()
            dob = patient.date_of_birth
            age_years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        blocking = [w for w in warnings if w.severity in {"high", "critical"}]
        return {
            "patient_id": patient.id,
            "patient_age_years": age_years,
            "is_pediatric": age_years is not None and age_years < 18,
            "blocking_count": len(blocking),
            "requires_override": len(blocking) > 0,
            "warnings": warnings,
        }

    def list_medication_references(self, organization_id: str) -> list[MedicationReference]:
        return list(
            self.session.scalars(
                select(MedicationReference)
                .where(MedicationReference.organization_id == organization_id)
                .order_by(MedicationReference.generic_name)
            ).all()
        )

    def list_drug_interactions(self, organization_id: str) -> list[DrugInteractionReference]:
        return list(
            self.session.scalars(
                select(DrugInteractionReference)
                .where(DrugInteractionReference.organization_id == organization_id)
                .order_by(DrugInteractionReference.drug_a_generic)
            ).all()
        )

    def create_prescription(
        self,
        principal: AuthenticatedPrincipal,
        payload: PrescriptionCreate,
    ) -> tuple[Prescription, list[SafetyWarning]]:
        patient = self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        warnings = self.evaluate_safety(principal.organization_id, patient.id, payload)

        blocking = [w for w in warnings if w.severity in {"high", "critical"}]
        if blocking and not (payload.override_warnings and payload.override_justification):
            raise ClinicalSafetyError(
                "Clinical safety alerts require explicit prescriber override justification.",
                details={"warnings": [w.model_dump() for w in warnings]},
            )

        rx = Prescription(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            prescription_number=f"RX-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            encounter_id=payload.encounter_id,
            prescriber_user_id=principal.user_id,
            prescriber_name=principal.full_name,
            status="issued",
            safety_warnings_json=json.dumps([w.model_dump() for w in warnings]),
            notes=payload.notes,
        )
        for item in payload.items:
            rx.items.append(
                PrescriptionItem(
                    organization_id=principal.organization_id,
                    medication_name=item.medication_name,
                    generic_name=item.generic_name.lower(),
                    dosage_mg=item.dosage_mg,
                    dosage_display=item.dosage_display,
                    route=item.route,
                    frequency=item.frequency,
                    duration_days=item.duration_days,
                    quantity=item.quantity,
                    refills_allowed=item.refills_allowed,
                    instructions=item.instructions,
                )
            )
        summary = f"Issued by {principal.full_name} with {len(payload.items)} item(s)."
        if payload.override_warnings and payload.override_justification:
            summary += f" Safety override justification: {payload.override_justification}"
        rx.history.append(
            PrescriptionHistory(
                organization_id=principal.organization_id,
                actor_user_id=principal.user_id,
                event_type="ISSUED",
                summary=summary,
            )
        )

        created = self.rx_repo.create(rx)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="PRESCRIPTION_ISSUED",
            resource_type="Prescription",
            resource_id=created.id,
            details={"patient_id": patient.id, "warning_count": len(warnings)},
        )
        return created, warnings

    def transmit_to_pharmacy(self, principal: AuthenticatedPrincipal, prescription_id: str) -> Prescription:
        rx = self.rx_repo.get_by_id(prescription_id, principal.organization_id)
        if rx.status == "cancelled":
            raise ValidationConflictError("Cancelled prescriptions cannot be transmitted.")
        rx.status = "transmitted"
        rx.pharmacy_transmitted_at = datetime.now(timezone.utc)
        rx.history.append(
            PrescriptionHistory(
                organization_id=principal.organization_id,
                actor_user_id=principal.user_id,
                event_type="TRANSMITTED_TO_PHARMACY",
                summary="Transmitted electronically to pharmacy queue.",
            )
        )
        self.session.flush()
        return rx

    def verify_prescription(self, principal: AuthenticatedPrincipal, prescription_id: str) -> Prescription:
        rx = self.rx_repo.get_by_id(prescription_id, principal.organization_id)
        if rx.status == "cancelled":
            raise ValidationConflictError("Cancelled prescriptions cannot be verified.")
        rx.status = "verified"
        rx.verified_by_user_id = principal.user_id
        rx.verified_at = datetime.now(timezone.utc)
        rx.history.append(
            PrescriptionHistory(
                organization_id=principal.organization_id,
                actor_user_id=principal.user_id,
                event_type="PHARMACY_VERIFIED",
                summary=f"Verified by pharmacist {principal.full_name}.",
            )
        )
        self.session.flush()
        return rx

    def cancel_prescription(
        self,
        principal: AuthenticatedPrincipal,
        prescription_id: str,
        payload: PrescriptionCancelRequest,
    ) -> Prescription:
        rx = self.rx_repo.get_by_id(prescription_id, principal.organization_id)
        if rx.status == "dispensed":
            raise ValidationConflictError("Dispensed prescriptions cannot be cancelled.")
        rx.status = "cancelled"
        rx.cancelled_reason = payload.reason
        rx.history.append(
            PrescriptionHistory(
                organization_id=principal.organization_id,
                actor_user_id=principal.user_id,
                event_type="CANCELLED",
                summary=f"Cancelled: {payload.reason}",
            )
        )
        self.session.flush()
        return rx

    def generate_pdf_bytes(self, principal: AuthenticatedPrincipal, prescription_id: str) -> bytes:
        rx = self.rx_repo.get_by_id(prescription_id, principal.organization_id)
        patient = self.patient_repo.get_by_id(rx.patient_id, principal.organization_id)

        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=letter)
        y = 750
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(50, y, f"CareConnect Digital Prescription - {rx.prescription_number}")
        y -= 24
        pdf.setFont("Helvetica", 10)
        pdf.drawString(50, y, f"Patient: {patient.first_name} {patient.last_name} (MRN: {patient.mrn})")
        y -= 16
        pdf.drawString(50, y, f"Prescriber: {rx.prescriber_name} | Status: {rx.status.upper()}")
        y -= 24
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(50, y, "Medications")
        y -= 18
        pdf.setFont("Helvetica", 10)
        for idx, item in enumerate(rx.items, start=1):
            pdf.drawString(
                60,
                y,
                f"{idx}. {item.medication_name} ({item.generic_name}) - {item.dosage_display}, {item.route}, {item.frequency} x {item.duration_days}d (Qty: {item.quantity})",
            )
            y -= 16
        pdf.showPage()
        pdf.save()
        return buffer.getvalue()

    def to_response(self, rx: Prescription) -> PrescriptionResponse:
        raw_warnings = json.loads(rx.safety_warnings_json) if rx.safety_warnings_json else []
        resp = PrescriptionResponse.model_validate(rx)
        resp.warnings = [SafetyWarning(**w) for w in raw_warnings]
        return resp
