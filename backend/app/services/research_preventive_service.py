"""Business service for Clinical Trials, Medical Research, Preventive Programs, and Immunization Campaigns."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.patient import Patient
from backend.app.models.research_preventive import (
    ClinicalTrialStudy,
    ImmunizationCampaignDose,
    PreventiveCareProgram,
    TrialEnrollment,
)
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService


class ResearchPreventiveService:
    """Enforces IRB consent, study status, program eligibility, and immunization recall governance."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.study_repo = TenantScopedRepository(ClinicalTrialStudy, session)
        self.enrollment_repo = TenantScopedRepository(TrialEnrollment, session)
        self.program_repo = TenantScopedRepository(PreventiveCareProgram, session)
        self.dose_repo = TenantScopedRepository(ImmunizationCampaignDose, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def create_study(
        self,
        principal: AuthenticatedPrincipal,
        *,
        study_code: str,
        title: str,
        phase: str,
        therapeutic_area: str,
        sponsor_name: str,
        irb_approval_number: str,
        status: str,
        target_enrollment: int,
        protocol_summary: str | None,
    ) -> ClinicalTrialStudy:
        existing = self.session.scalar(
            select(ClinicalTrialStudy).where(
                ClinicalTrialStudy.organization_id == principal.organization_id,
                ClinicalTrialStudy.study_code == study_code,
            )
        )
        if existing is not None:
            raise ValidationConflictError(f"Clinical trial study code '{study_code}' already exists.")

        study = ClinicalTrialStudy(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            study_code=study_code,
            title=title,
            phase=phase,
            therapeutic_area=therapeutic_area,
            sponsor_name=sponsor_name,
            irb_approval_number=irb_approval_number,
            principal_investigator_id=principal.user_id,
            status=status,
            target_enrollment=target_enrollment,
            protocol_summary=protocol_summary,
        )
        created = self.study_repo.create(study)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_TRIAL_REGISTERED",
            resource_type="ClinicalTrialStudy",
            resource_id=created.id,
            details={"study_code": study_code, "irb_approval_number": irb_approval_number},
        )
        return created

    def list_studies(self, organization_id: str) -> list[ClinicalTrialStudy]:
        return list(
            self.session.scalars(
                select(ClinicalTrialStudy)
                .where(ClinicalTrialStudy.organization_id == organization_id)
                .order_by(ClinicalTrialStudy.created_at.desc())
            ).all()
        )

    def enroll_patient(
        self,
        principal: AuthenticatedPrincipal,
        *,
        study_id: str,
        patient_id: str,
        consent_signed: bool,
        arm_assignment: str,
        eligibility_notes: str | None,
    ) -> TrialEnrollment:
        study = self.study_repo.get_by_id(study_id, principal.organization_id)
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)

        if study.status != "recruiting":
            raise ValidationConflictError(
                f"Cannot enroll patient while trial status is '{study.status}' (must be 'recruiting')."
            )
        if not consent_signed:
            raise ClinicalSafetyError(
                "Informed consent signature is mandatory before clinical trial enrollment."
            )

        duplicate = self.session.scalar(
            select(TrialEnrollment).where(
                TrialEnrollment.organization_id == principal.organization_id,
                TrialEnrollment.study_id == study.id,
                TrialEnrollment.patient_id == patient.id,
            )
        )
        if duplicate is not None:
            raise ValidationConflictError("Patient is already enrolled in this clinical trial.")

        enrollment = TrialEnrollment(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            study_id=study.id,
            patient_id=patient.id,
            consent_signed=True,
            consent_signed_at=datetime.now(timezone.utc),
            arm_assignment=arm_assignment,
            enrollment_status="enrolled",
            eligibility_notes=eligibility_notes,
        )
        created = self.enrollment_repo.create(enrollment)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="TRIAL_PATIENT_ENROLLED",
            resource_type="TrialEnrollment",
            resource_id=created.id,
            details={"study_id": study.id, "patient_id": patient.id, "arm_assignment": arm_assignment},
        )
        return created

    def create_preventive_program(
        self,
        principal: AuthenticatedPrincipal,
        *,
        program_code: str,
        name: str,
        screening_category: str,
        target_age_min: int,
        target_age_max: int,
        recommended_interval_days: int,
        clinical_guidance: str | None,
    ) -> PreventiveCareProgram:
        if target_age_min > target_age_max:
            raise ValidationConflictError("target_age_min cannot exceed target_age_max.")
        program = PreventiveCareProgram(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            program_code=program_code,
            name=name,
            screening_category=screening_category,
            target_age_min=target_age_min,
            target_age_max=target_age_max,
            recommended_interval_days=recommended_interval_days,
            clinical_guidance=clinical_guidance,
        )
        return self.program_repo.create(program)

    def list_preventive_programs(self, organization_id: str) -> list[PreventiveCareProgram]:
        return list(
            self.session.scalars(
                select(PreventiveCareProgram)
                .where(PreventiveCareProgram.organization_id == organization_id)
                .order_by(PreventiveCareProgram.program_code)
            ).all()
        )

    def administer_immunization_dose(
        self,
        principal: AuthenticatedPrincipal,
        *,
        program_id: str | None,
        patient_id: str,
        vaccine_name: str,
        cvx_code: str,
        dose_number: int,
        lot_number: str,
        administration_site: str,
        next_due_date: date | None,
        adverse_reaction_notes: str | None,
    ) -> ImmunizationCampaignDose:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        if program_id is not None:
            program = self.program_repo.get_by_id(program_id, principal.organization_id)
            if not program.is_active:
                raise ValidationConflictError("Cannot record dose against an inactive preventive program.")

        dose = ImmunizationCampaignDose(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            program_id=program_id,
            patient_id=patient.id,
            vaccine_name=vaccine_name,
            cvx_code=cvx_code,
            dose_number=dose_number,
            lot_number=lot_number,
            administration_site=administration_site,
            administered_at=datetime.now(timezone.utc),
            next_due_date=next_due_date,
            administered_by_id=principal.user_id,
            adverse_reaction_notes=adverse_reaction_notes,
        )
        created = self.dose_repo.create(dose)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="IMMUNIZATION_DOSE_RECORDED",
            resource_type="ImmunizationCampaignDose",
            resource_id=created.id,
            details={"patient_id": patient.id, "vaccine_name": vaccine_name, "dose_number": dose_number},
        )
        return created

    def list_due_immunization_recalls(
        self,
        organization_id: str,
        *,
        as_of: date | None = None,
    ) -> list[ImmunizationCampaignDose]:
        cutoff = as_of or date.today()
        return list(
            self.session.scalars(
                select(ImmunizationCampaignDose)
                .where(
                    ImmunizationCampaignDose.organization_id == organization_id,
                    ImmunizationCampaignDose.next_due_date.is_not(None),
                    ImmunizationCampaignDose.next_due_date <= cutoff,
                )
                .order_by(ImmunizationCampaignDose.next_due_date.asc())
            ).all()
        )

    def get_trial_progress(self, organization_id: str, study_id: str) -> dict:
        study = self.study_repo.get_by_id(study_id, organization_id)
        enrollments = list(
            self.session.scalars(
                select(TrialEnrollment).where(
                    TrialEnrollment.organization_id == organization_id,
                    TrialEnrollment.study_id == study.id,
                )
            ).all()
        )
        by_arm: dict[str, int] = {}
        for e in enrollments:
            by_arm[e.arm_assignment] = by_arm.get(e.arm_assignment, 0) + 1
        pct = round((len(enrollments) / study.target_enrollment) * 100.0, 2) if study.target_enrollment else 0.0
        return {
            "study_id": study.id,
            "study_code": study.study_code,
            "status": study.status,
            "target_enrollment": study.target_enrollment,
            "current_enrollment": len(enrollments),
            "enrollment_progress_pct": pct,
            "by_arm": by_arm,
        }

    def list_eligible_preventive_programs(self, organization_id: str, patient_id: str) -> list[PreventiveCareProgram]:
        patient = self.patient_repo.get_by_id(patient_id, organization_id)
        today = date.today()
        dob = patient.date_of_birth
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        programs = self.list_preventive_programs(organization_id)
        return [p for p in programs if p.is_active and p.target_age_min <= age <= p.target_age_max]
