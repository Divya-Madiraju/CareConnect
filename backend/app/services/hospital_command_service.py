"""Service layer for Hospital Command Center telemetry, transport, housekeeping, RCA, and surveys."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.clinical_workflow import ClinicalWorkflowTask
from backend.app.models.enterprise import SafetyIncidentReport
from backend.app.models.hospital_ops_ext import (
    HospitalCommandAlert,
    HousekeepingTask,
    IncidentInvestigation,
    PatientSatisfactionSurvey,
    PatientTransportRequest,
)
from backend.app.models.operations import Bed, EmergencyEncounter
from backend.app.models.organization import Branch, Department
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService


class HospitalCommandService:
    """Real-time command center telemetry and hospital ancillary support workflows."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.alert_repo = TenantScopedRepository(HospitalCommandAlert, session)
        self.transport_repo = TenantScopedRepository(PatientTransportRequest, session)
        self.housekeeping_repo = TenantScopedRepository(HousekeepingTask, session)
        self.rca_repo = TenantScopedRepository(IncidentInvestigation, session)
        self.survey_repo = TenantScopedRepository(PatientSatisfactionSurvey, session)
        self.branch_repo = TenantScopedRepository(Branch, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.incident_repo = TenantScopedRepository(SafetyIncidentReport, session)
        self.audit = AuditService(session)

    def create_command_alert(
        self,
        principal: AuthenticatedPrincipal,
        *,
        branch_id: str,
        surge_tier: str,
        diversion_active: bool,
        category: str,
        summary: str,
    ) -> HospitalCommandAlert:
        branch = self.branch_repo.get_by_id(branch_id, principal.organization_id)
        alert = HospitalCommandAlert(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            branch_id=branch.id,
            alert_code=f"CMD-{uuid.uuid4().hex[:6].upper()}",
            surge_tier=surge_tier,
            diversion_active=diversion_active,
            category=category,
            summary=summary,
        )
        created = self.alert_repo.create(alert)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="COMMAND_CENTER_ALERT_RAISED",
            resource_type="HospitalCommandAlert",
            resource_id=created.id,
            details={"surge_tier": surge_tier, "diversion_active": diversion_active},
        )
        return created

    def get_command_summary(self, organization_id: str) -> dict:
        total_beds = (
            self.session.scalar(
                select(func.count()).select_from(Bed).where(Bed.organization_id == organization_id, Bed.is_deleted.is_(False))
            )
            or 0
        )
        available_beds = (
            self.session.scalar(
                select(func.count()).select_from(Bed).where(
                    Bed.organization_id == organization_id, Bed.is_deleted.is_(False), Bed.status == "available"
                )
            )
            or 0
        )
        active_ed_cases = (
            self.session.scalar(
                select(func.count()).select_from(EmergencyEncounter).where(
                    EmergencyEncounter.organization_id == organization_id,
                    EmergencyEncounter.status.in_(["waiting", "in_treatment"]),
                )
            )
            or 0
        )
        active_alerts = (
            self.session.scalar(
                select(func.count()).select_from(HospitalCommandAlert).where(
                    HospitalCommandAlert.organization_id == organization_id,
                    HospitalCommandAlert.status == "active",
                )
            )
            or 0
        )
        pending_transport = (
            self.session.scalar(
                select(func.count()).select_from(PatientTransportRequest).where(
                    PatientTransportRequest.organization_id == organization_id,
                    PatientTransportRequest.status.in_(["requested", "in_transit"]),
                )
            )
            or 0
        )
        pending_housekeeping = (
            self.session.scalar(
                select(func.count()).select_from(HousekeepingTask).where(
                    HousekeepingTask.organization_id == organization_id,
                    HousekeepingTask.status.in_(["pending", "in_progress"]),
                )
            )
            or 0
        )
        escalated_tasks = (
            self.session.scalar(
                select(func.count()).select_from(ClinicalWorkflowTask).where(
                    ClinicalWorkflowTask.organization_id == organization_id,
                    ClinicalWorkflowTask.status == "escalated",
                )
            )
            or 0
        )
        avg_satisfaction = self.session.scalar(
            select(func.avg(PatientSatisfactionSurvey.overall_score)).where(
                PatientSatisfactionSurvey.organization_id == organization_id
            )
        )
        return {
            "total_beds": total_beds,
            "available_beds": available_beds,
            "occupied_beds": max(0, total_beds - available_beds),
            "active_ed_cases": active_ed_cases,
            "active_command_alerts": active_alerts,
            "pending_transport_requests": pending_transport,
            "pending_housekeeping_tasks": pending_housekeeping,
            "escalated_workflow_tasks": escalated_tasks,
            "avg_satisfaction_score": round(float(avg_satisfaction), 2) if avg_satisfaction is not None else None,
        }

    def request_transport(
        self,
        principal: AuthenticatedPrincipal,
        *,
        patient_id: str,
        origin_location: str,
        destination_location: str,
        transport_mode: str,
        oxygen_required: bool,
        priority: str,
    ) -> PatientTransportRequest:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        req = PatientTransportRequest(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            patient_id=patient.id,
            origin_location=origin_location,
            destination_location=destination_location,
            transport_mode=transport_mode,
            oxygen_required=oxygen_required,
            priority=priority,
        )
        return self.transport_repo.create(req)

    def complete_transport(
        self,
        principal: AuthenticatedPrincipal,
        transport_id: str,
        *,
        porter_name: str,
    ) -> PatientTransportRequest:
        req = self.transport_repo.get_by_id(transport_id, principal.organization_id)
        req.porter_name = porter_name
        req.status = "completed"
        req.completed_at = datetime.now(timezone.utc)
        self.session.flush()
        return req

    def create_housekeeping_task(
        self,
        principal: AuthenticatedPrincipal,
        *,
        branch_id: str,
        bed_id: str | None,
        location_label: str,
        cleaning_type: str,
    ) -> HousekeepingTask:
        branch = self.branch_repo.get_by_id(branch_id, principal.organization_id)
        if bed_id:
            TenantScopedRepository(Bed, self.session).get_by_id(bed_id, principal.organization_id)
        task = HousekeepingTask(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            branch_id=branch.id,
            bed_id=bed_id,
            location_label=location_label,
            cleaning_type=cleaning_type,
        )
        return self.housekeeping_repo.create(task)

    def verify_housekeeping_task(self, principal: AuthenticatedPrincipal, task_id: str) -> HousekeepingTask:
        task = self.housekeeping_repo.get_by_id(task_id, principal.organization_id)
        task.status = "verified"
        task.verified_by_id = principal.user_id
        task.verified_at = datetime.now(timezone.utc)
        self.session.flush()
        return task

    def create_incident_investigation(
        self,
        principal: AuthenticatedPrincipal,
        *,
        incident_report_id: str,
        severity_tier: str,
        root_cause_summary: str,
        corrective_actions: str,
        close_investigation: bool = False,
    ) -> IncidentInvestigation:
        report = self.incident_repo.get_by_id(incident_report_id, principal.organization_id)
        if severity_tier == "sentinel" and not corrective_actions.strip():
            raise ValidationConflictError("Sentinel incidents require documented corrective actions.")
        rca = IncidentInvestigation(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            incident_report_id=report.id,
            investigator_id=principal.user_id,
            severity_tier=severity_tier,
            root_cause_summary=root_cause_summary,
            corrective_actions=corrective_actions,
            status="closed" if close_investigation else "investigating",
            closed_at=datetime.now(timezone.utc) if close_investigation else None,
        )
        created = self.rca_repo.create(rca)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="INCIDENT_RCA_RECORDED",
            resource_type="IncidentInvestigation",
            resource_id=created.id,
            details={"severity_tier": severity_tier, "status": created.status},
        )
        return created

    def submit_satisfaction_survey(
        self,
        principal: AuthenticatedPrincipal,
        *,
        patient_id: str | None,
        department_id: str | None,
        overall_score: int,
        communication_score: int,
        cleanliness_score: int,
        nps_score: int,
        service_category: str,
        comments: str | None,
    ) -> PatientSatisfactionSurvey:
        if patient_id:
            self.patient_repo.get_by_id(patient_id, principal.organization_id)
        if department_id:
            TenantScopedRepository(Department, self.session).get_by_id(department_id, principal.organization_id)
        survey = PatientSatisfactionSurvey(
            organization_id=principal.organization_id,
            patient_id=patient_id,
            department_id=department_id,
            overall_score=overall_score,
            communication_score=communication_score,
            cleanliness_score=cleanliness_score,
            nps_score=nps_score,
            service_category=service_category,
            comments=comments,
        )
        return self.survey_repo.create(survey)

    def list_command_alerts(self, organization_id: str, *, status_filter: str | None = None) -> list[HospitalCommandAlert]:
        stmt = select(HospitalCommandAlert).where(HospitalCommandAlert.organization_id == organization_id)
        if status_filter:
            stmt = stmt.where(HospitalCommandAlert.status == status_filter)
        return list(self.session.scalars(stmt.order_by(HospitalCommandAlert.created_at.desc())).all())

    def get_experience_and_ancillary_metrics(self, organization_id: str) -> dict:
        surveys = list(
            self.session.scalars(
                select(PatientSatisfactionSurvey).where(PatientSatisfactionSurvey.organization_id == organization_id)
            ).all()
        )
        promoters = sum(1 for s in surveys if s.nps_score >= 9)
        detractors = sum(1 for s in surveys if s.nps_score <= 6)
        nps = round(((promoters - detractors) / len(surveys)) * 100.0, 2) if surveys else 0.0

        transports = list(
            self.session.scalars(
                select(PatientTransportRequest).where(PatientTransportRequest.organization_id == organization_id)
            ).all()
        )
        housekeeping = list(
            self.session.scalars(
                select(HousekeepingTask).where(HousekeepingTask.organization_id == organization_id)
            ).all()
        )
        return {
            "survey_count": len(surveys),
            "net_promoter_score": nps,
            "transport_completed": sum(1 for t in transports if t.status == "completed"),
            "transport_total": len(transports),
            "housekeeping_verified": sum(1 for h in housekeeping if h.status == "verified"),
            "housekeeping_total": len(housekeeping),
        }
