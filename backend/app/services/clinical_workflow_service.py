"""Business service for clinical task automation, escalation, SBAR handovers, and discharge planning."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import AuthorizationError, ClinicalSafetyError, ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.auth import User
from backend.app.models.clinical_workflow import ClinicalHandover, ClinicalWorkflowTask, DischargePlan
from backend.app.models.operations import Admission
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService


class ClinicalWorkflowService:
    """Coordinates multidisciplinary clinical workflows, SLA escalations, handovers, and discharge gates."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.task_repo = TenantScopedRepository(ClinicalWorkflowTask, session)
        self.handover_repo = TenantScopedRepository(ClinicalHandover, session)
        self.discharge_repo = TenantScopedRepository(DischargePlan, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.admission_repo = TenantScopedRepository(Admission, session)
        self.user_repo = TenantScopedRepository(User, session)
        self.audit = AuditService(session)

    def create_task(
        self,
        principal: AuthenticatedPrincipal,
        *,
        task_type: str,
        title: str,
        patient_id: str,
        encounter_id: str | None,
        assigned_to_id: str | None,
        assigned_role: str,
        priority: str,
        sla_minutes: int,
        requires_clinician_signoff: bool,
        ai_assisted_draft: bool,
        notes: str | None,
    ) -> ClinicalWorkflowTask:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        if assigned_to_id:
            self.user_repo.get_by_id(assigned_to_id, principal.organization_id)

        task = ClinicalWorkflowTask(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            task_code=f"WFK-{uuid.uuid4().hex[:8].upper()}",
            task_type=task_type,
            title=title,
            patient_id=patient.id,
            encounter_id=encounter_id,
            assigned_to_id=assigned_to_id,
            assigned_role=assigned_role,
            priority=priority,
            status="awaiting_approval" if (requires_clinician_signoff or ai_assisted_draft) else "pending",
            sla_minutes=sla_minutes,
            due_at=datetime.now(timezone.utc) + timedelta(minutes=sla_minutes),
            requires_clinician_signoff=requires_clinician_signoff or ai_assisted_draft,
            ai_assisted_draft=ai_assisted_draft,
            clinician_reviewed=not ai_assisted_draft,
            notes=notes,
        )
        created = self.task_repo.create(task)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_WORKFLOW_TASK_CREATED",
            resource_type="ClinicalWorkflowTask",
            resource_id=created.id,
            details={"task_type": task_type, "priority": priority, "ai_assisted_draft": ai_assisted_draft},
        )
        return created

    def complete_or_approve_task(
        self,
        principal: AuthenticatedPrincipal,
        task_id: str,
        *,
        approve_signoff: bool = False,
        notes: str | None = None,
    ) -> ClinicalWorkflowTask:
        task = self.task_repo.get_by_id(task_id, principal.organization_id)
        if task.requires_clinician_signoff and task.approved_by_id is None:
            if not approve_signoff:
                raise ClinicalSafetyError(
                    "Task requires clinician review and explicit sign-off before completion."
                )
            if principal.role not in {"doctor", "emergency_clinician", "super_admin"}:
                raise AuthorizationError("Only an authorized clinician may sign off clinical workflow tasks.")
            task.clinician_reviewed = True
            task.approved_by_id = principal.user_id
            task.approved_at = datetime.now(timezone.utc)

        task.status = "completed"
        if notes:
            task.notes = notes
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_WORKFLOW_TASK_COMPLETED",
            resource_type="ClinicalWorkflowTask",
            resource_id=task.id,
            details={"approved_signoff": approve_signoff, "ai_assisted_draft": task.ai_assisted_draft},
        )
        return task

    def escalate_overdue_tasks(
        self,
        principal: AuthenticatedPrincipal,
        *,
        reference_time: datetime | None = None,
    ) -> list[ClinicalWorkflowTask]:
        now = reference_time or datetime.now(timezone.utc)
        open_tasks = self.session.scalars(
            select(ClinicalWorkflowTask).where(
                ClinicalWorkflowTask.organization_id == principal.organization_id,
                ClinicalWorkflowTask.status.in_(["pending", "in_progress", "awaiting_approval"]),
            )
        ).all()
        escalated: list[ClinicalWorkflowTask] = []
        for task in open_tasks:
            due = task.due_at
            if due.tzinfo is None:
                due = due.replace(tzinfo=timezone.utc)
            if due <= now:
                task.escalation_level += 1
                task.status = "escalated"
                escalated.append(task)
        if escalated:
            self.session.flush()
            self.audit.record(
                organization_id=principal.organization_id,
                actor_id=principal.user_id,
                actor_role=principal.role,
                action="CLINICAL_WORKFLOW_SLA_ESCALATED",
                resource_type="ClinicalWorkflowTask",
                resource_id=escalated[0].id,
                details={"escalated_count": len(escalated)},
            )
        return escalated

    def list_tasks(self, organization_id: str, *, status_filter: str | None = None) -> list[ClinicalWorkflowTask]:
        stmt = select(ClinicalWorkflowTask).where(ClinicalWorkflowTask.organization_id == organization_id)
        if status_filter:
            stmt = stmt.where(ClinicalWorkflowTask.status == status_filter)
        return list(self.session.scalars(stmt.order_by(ClinicalWorkflowTask.due_at.asc())).all())

    def create_handover(
        self,
        principal: AuthenticatedPrincipal,
        *,
        patient_id: str,
        admission_id: str | None,
        to_user_id: str,
        shift_label: str,
        sbar_situation: str,
        sbar_background: str,
        sbar_assessment: str,
        sbar_recommendation: str,
    ) -> ClinicalHandover:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        recipient = self.user_repo.get_by_id(to_user_id, principal.organization_id)
        if admission_id:
            self.admission_repo.get_by_id(admission_id, principal.organization_id)

        handover = ClinicalHandover(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            patient_id=patient.id,
            admission_id=admission_id,
            from_user_id=principal.user_id,
            to_user_id=recipient.id,
            shift_label=shift_label,
            sbar_situation=sbar_situation,
            sbar_background=sbar_background,
            sbar_assessment=sbar_assessment,
            sbar_recommendation=sbar_recommendation,
        )
        created = self.handover_repo.create(handover)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="SBAR_HANDOVER_CREATED",
            resource_type="ClinicalHandover",
            resource_id=created.id,
            details={"patient_id": patient.id, "to_user_id": recipient.id, "shift_label": shift_label},
        )
        return created

    def acknowledge_handover(
        self,
        principal: AuthenticatedPrincipal,
        handover_id: str,
    ) -> ClinicalHandover:
        handover = self.handover_repo.get_by_id(handover_id, principal.organization_id)
        if handover.to_user_id != principal.user_id and principal.role != "super_admin":
            raise AuthorizationError("Only the designated incoming clinician or super_admin can acknowledge handover.")
        handover.acknowledged_by_recipient = True
        handover.acknowledged_at = datetime.now(timezone.utc)
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="SBAR_HANDOVER_ACKNOWLEDGED",
            resource_type="ClinicalHandover",
            resource_id=handover.id,
        )
        return handover

    def create_discharge_plan(
        self,
        principal: AuthenticatedPrincipal,
        *,
        admission_id: str,
        planned_discharge_date: date,
        medications_reconciled: bool,
        follow_up_scheduled: bool,
        patient_education_completed: bool,
        discharge_destination: str,
        pending_clearances: str | None,
    ) -> DischargePlan:
        admission = self.admission_repo.get_by_id(admission_id, principal.organization_id)
        if medications_reconciled and patient_education_completed and not pending_clearances:
            readiness_status = "ready_for_signoff"
        elif pending_clearances:
            readiness_status = "blocked"
        else:
            readiness_status = "planning"

        plan = DischargePlan(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            admission_id=admission.id,
            patient_id=admission.patient_id,
            planned_discharge_date=planned_discharge_date,
            medications_reconciled=medications_reconciled,
            follow_up_scheduled=follow_up_scheduled,
            patient_education_completed=patient_education_completed,
            discharge_destination=discharge_destination,
            pending_clearances=pending_clearances,
            readiness_status=readiness_status,
        )
        return self.discharge_repo.create(plan)

    def approve_discharge_plan(
        self,
        principal: AuthenticatedPrincipal,
        plan_id: str,
    ) -> DischargePlan:
        plan = self.discharge_repo.get_by_id(plan_id, principal.organization_id)
        if not (plan.medications_reconciled and plan.patient_education_completed):
            raise ClinicalSafetyError(
                "Discharge sign-off requires medication reconciliation and patient education completion."
            )
        if plan.pending_clearances:
            raise ValidationConflictError(f"Clear pending requirements first: {plan.pending_clearances}")
        plan.readiness_status = "approved"
        plan.approved_by_doctor_id = principal.user_id
        plan.approved_at = datetime.now(timezone.utc)
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="DISCHARGE_PLAN_APPROVED",
            resource_type="DischargePlan",
            resource_id=plan.id,
            details={"admission_id": plan.admission_id, "patient_id": plan.patient_id},
        )
        return plan
