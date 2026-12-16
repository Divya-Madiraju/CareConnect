"""Business logic for clinical protocols, external referrals, capacity planning, and DR drills."""

from __future__ import annotations

from datetime import date, datetime, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.continuity_protocols import (
    CapacityPlanSnapshot,
    ClinicalProtocol,
    ClinicalReferral,
    DisasterRecoveryDrill,
)
from backend.app.models.organization import Branch
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.services.audit_service import AuditService


class ContinuityProtocolsService:
    """Service orchestrating standardized protocols, referrals, surge planning, and DR verification."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.protocol_repo = TenantScopedRepository(ClinicalProtocol, session)
        self.referral_repo = TenantScopedRepository(ClinicalReferral, session)
        self.capacity_repo = TenantScopedRepository(CapacityPlanSnapshot, session)
        self.dr_repo = TenantScopedRepository(DisasterRecoveryDrill, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.branch_repo = TenantScopedRepository(Branch, session)
        self.audit = AuditService(session)

    def create_protocol(
        self,
        principal: AuthenticatedPrincipal,
        *,
        protocol_code: str,
        title: str,
        specialty: str,
        evidence_grade: str,
        steps: list[str],
    ) -> ClinicalProtocol:
        if not steps:
            raise ValidationConflictError("Clinical protocol must contain at least one clinical step.")
        protocol = ClinicalProtocol(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            protocol_code=protocol_code,
            title=title,
            specialty=specialty,
            evidence_grade=evidence_grade,
            steps=steps,
            approval_status="draft",
        )
        return self.protocol_repo.create(protocol)

    def approve_protocol(
        self,
        principal: AuthenticatedPrincipal,
        protocol_id: str,
        *,
        effective_date: date | None = None,
    ) -> ClinicalProtocol:
        protocol = self.protocol_repo.get_by_id(protocol_id, principal.organization_id)
        if protocol.approval_status == "retired":
            raise ValidationConflictError("Retired protocols cannot be re-approved.")
        protocol.approval_status = "approved"
        protocol.approved_by_id = principal.user_id
        protocol.approved_at = datetime.now(timezone.utc)
        protocol.effective_date = effective_date or date.today()
        self.session.flush()
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_PROTOCOL_APPROVED",
            resource_type="ClinicalProtocol",
            resource_id=protocol.id,
            details={"protocol_code": protocol.protocol_code, "version": protocol.version},
        )
        return protocol

    def list_protocols(self, organization_id: str) -> list[ClinicalProtocol]:
        return list(
            self.session.scalars(
                select(ClinicalProtocol)
                .where(ClinicalProtocol.organization_id == organization_id)
                .order_by(ClinicalProtocol.protocol_code)
            ).all()
        )

    def create_referral(
        self,
        principal: AuthenticatedPrincipal,
        *,
        patient_id: str,
        target_facility_name: str,
        target_specialty: str,
        urgency: str,
        clinical_summary: str,
    ) -> ClinicalReferral:
        patient = self.patient_repo.get_by_id(patient_id, principal.organization_id)
        referral = ClinicalReferral(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            referral_number=f"REF-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.id,
            referring_user_id=principal.user_id,
            target_facility_name=target_facility_name,
            target_specialty=target_specialty,
            urgency=urgency,
            clinical_summary=clinical_summary,
            status="pending",
        )
        created = self.referral_repo.create(referral)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="CLINICAL_REFERRAL_CREATED",
            resource_type="ClinicalReferral",
            resource_id=created.id,
            details={"urgency": urgency, "target_facility": target_facility_name},
        )
        return created

    def update_referral_status(
        self,
        principal: AuthenticatedPrincipal,
        referral_id: str,
        *,
        status: str,
        handoff_notes: str | None,
    ) -> ClinicalReferral:
        referral = self.referral_repo.get_by_id(referral_id, principal.organization_id)
        if referral.status == "completed" and status != "completed":
            raise ValidationConflictError("Completed referrals cannot transition backwards.")
        referral.status = status
        if handoff_notes:
            referral.handoff_notes = handoff_notes
        self.session.flush()
        return referral

    def create_capacity_snapshot(
        self,
        principal: AuthenticatedPrincipal,
        *,
        branch_id: str,
        window_label: str,
        licensed_beds: int,
        staffed_beds: int,
        surge_reserve_beds: int,
        projected_occupancy_pct: float,
        mitigation_plan: str | None,
    ) -> CapacityPlanSnapshot:
        branch = self.branch_repo.get_by_id(branch_id, principal.organization_id)
        if staffed_beds > licensed_beds + surge_reserve_beds:
            raise ValidationConflictError("Staffed beds cannot exceed licensed plus surge reserve capacity.")

        if projected_occupancy_pct >= 92.0:
            surge_alert_level = "critical_surge"
        elif projected_occupancy_pct >= 80.0:
            surge_alert_level = "elevated"
        else:
            surge_alert_level = "normal"

        snapshot = CapacityPlanSnapshot(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            branch_id=branch.id,
            window_label=window_label,
            licensed_beds=licensed_beds,
            staffed_beds=staffed_beds,
            surge_reserve_beds=surge_reserve_beds,
            projected_occupancy_pct=projected_occupancy_pct,
            surge_alert_level=surge_alert_level,
            mitigation_plan=mitigation_plan,
        )
        return self.capacity_repo.create(snapshot)

    def record_dr_drill(
        self,
        principal: AuthenticatedPrincipal,
        *,
        drill_code: str,
        scenario_type: str,
        rpo_target_minutes: int,
        rto_target_minutes: int,
        achieved_rpo_minutes: int,
        achieved_rto_minutes: int,
        findings_summary: str | None,
    ) -> DisasterRecoveryDrill:
        if achieved_rpo_minutes <= rpo_target_minutes and achieved_rto_minutes <= rto_target_minutes:
            outcome = "passed"
        elif achieved_rpo_minutes <= rpo_target_minutes * 1.5 and achieved_rto_minutes <= rto_target_minutes * 1.5:
            outcome = "partial"
        else:
            outcome = "failed"

        drill = DisasterRecoveryDrill(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            drill_code=drill_code,
            scenario_type=scenario_type,
            rpo_target_minutes=rpo_target_minutes,
            rto_target_minutes=rto_target_minutes,
            achieved_rpo_minutes=achieved_rpo_minutes,
            achieved_rto_minutes=achieved_rto_minutes,
            outcome=outcome,
            coordinator_id=principal.user_id,
            executed_at=datetime.now(timezone.utc),
            findings_summary=findings_summary,
        )
        created = self.dr_repo.create(drill)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="DISASTER_RECOVERY_DRILL_LOGGED",
            resource_type="DisasterRecoveryDrill",
            resource_id=created.id,
            details={"drill_code": drill_code, "outcome": outcome},
        )
        return created

    def list_referrals(self, organization_id: str, *, status_filter: str | None = None) -> list[ClinicalReferral]:
        stmt = select(ClinicalReferral).where(ClinicalReferral.organization_id == organization_id)
        if status_filter:
            stmt = stmt.where(ClinicalReferral.status == status_filter)
        return list(self.session.scalars(stmt.order_by(ClinicalReferral.created_at.desc())).all())

    def get_continuity_summary(self, organization_id: str) -> dict:
        protocols = self.list_protocols(organization_id)
        referrals = self.list_referrals(organization_id)
        capacities = list(
            self.session.scalars(
                select(CapacityPlanSnapshot).where(CapacityPlanSnapshot.organization_id == organization_id)
            ).all()
        )
        drills = list(
            self.session.scalars(
                select(DisasterRecoveryDrill).where(DisasterRecoveryDrill.organization_id == organization_id)
            ).all()
        )
        passed_drills = sum(1 for d in drills if d.outcome == "passed")
        return {
            "total_protocols": len(protocols),
            "approved_protocols": sum(1 for p in protocols if p.approval_status == "approved"),
            "total_referrals": len(referrals),
            "pending_referrals": sum(1 for r in referrals if r.status == "pending"),
            "critical_surge_snapshots": sum(1 for c in capacities if c.surge_alert_level == "critical_surge"),
            "total_dr_drills": len(drills),
            "dr_pass_rate_pct": round((passed_drills / len(drills)) * 100.0, 2) if drills else 0.0,
        }
