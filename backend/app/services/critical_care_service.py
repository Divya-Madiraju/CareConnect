"""ICU critical care and ambulance emergency dispatch services."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import AuthenticatedPrincipal
from backend.app.models.critical_care import (
    AmbulanceDispatch,
    AmbulanceVehicle,
    IcuFlowsheetEntry,
    IcuStay,
    VentilatorObservation,
)
from backend.app.models.operations import EmergencyEncounter
from backend.app.models.patient import Patient
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.critical_care import (
    AmbulanceCreate,
    AmbulanceDispatchCreate,
    AmbulanceHandoverRequest,
    IcuFlowsheetCreate,
    IcuStayCreate,
    VentilatorObservationCreate,
)
from backend.app.services.audit_service import AuditService


class CriticalCareService:
    """Handles ICU admissions, ventilator tracking, fluid balance flowsheets, and ambulance dispatch."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.icu_repo = TenantScopedRepository(IcuStay, session)
        self.amb_repo = TenantScopedRepository(AmbulanceVehicle, session)
        self.dispatch_repo = TenantScopedRepository(AmbulanceDispatch, session)
        self.patient_repo = TenantScopedRepository(Patient, session)
        self.audit = AuditService(session)

    def admit_to_icu(self, principal: AuthenticatedPrincipal, payload: IcuStayCreate) -> IcuStay:
        self.patient_repo.get_by_id(payload.patient_id, principal.organization_id)
        stay = IcuStay(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            icu_stay_number=f"ICU-{uuid.uuid4().hex[:8].upper()}",
            admitted_at=datetime.now(timezone.utc),
            **payload.model_dump(),
        )
        created = self.icu_repo.create(stay)
        self.audit.record(
            organization_id=principal.organization_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="ICU_ADMISSION_CREATED",
            resource_type="IcuStay",
            resource_id=created.id,
        )
        return created

    def record_ventilator_obs(
        self,
        principal: AuthenticatedPrincipal,
        icu_stay_id: str,
        payload: VentilatorObservationCreate,
    ) -> VentilatorObservation:
        stay = self.icu_repo.get_by_id(icu_stay_id, principal.organization_id)
        # Advisory weaning readiness heuristic: FiO2 <= 40%, PEEP <= 5, SpO2 >= 94%
        weaning_ready = payload.fio2_percent <= 40 and payload.peep_cmh2o <= 5.0 and payload.spo2_percent >= 94.0
        obs = VentilatorObservation(
            organization_id=principal.organization_id,
            icu_stay_id=stay.id,
            recorded_at=datetime.now(timezone.utc),
            recorded_by_user_id=principal.user_id,
            weaning_candidate=weaning_ready,
            **payload.model_dump(),
        )
        stay.ventilator_dependent = True
        self.session.add(obs)
        self.session.flush()
        self.session.refresh(obs)
        return obs

    def add_flowsheet_entry(
        self,
        principal: AuthenticatedPrincipal,
        icu_stay_id: str,
        payload: IcuFlowsheetCreate,
    ) -> IcuFlowsheetEntry:
        stay = self.icu_repo.get_by_id(icu_stay_id, principal.organization_id)
        net_balance = round(payload.fluid_intake_ml - payload.urine_output_ml, 2)
        entry = IcuFlowsheetEntry(
            organization_id=principal.organization_id,
            icu_stay_id=stay.id,
            recorded_at=datetime.now(timezone.utc),
            recorded_by_user_id=principal.user_id,
            net_balance_ml=net_balance,
            **payload.model_dump(),
        )
        self.session.add(entry)
        self.session.flush()
        self.session.refresh(entry)
        return entry

    def stepdown_icu(self, principal: AuthenticatedPrincipal, icu_stay_id: str) -> IcuStay:
        stay = self.icu_repo.get_by_id(icu_stay_id, principal.organization_id)
        stay.status = "stepped_down"
        stay.stepdown_at = datetime.now(timezone.utc)
        stay.updated_by = principal.user_id
        self.session.flush()
        return stay

    def register_ambulance(self, principal: AuthenticatedPrincipal, payload: AmbulanceCreate) -> AmbulanceVehicle:
        return self.amb_repo.create(AmbulanceVehicle(organization_id=principal.organization_id, **payload.model_dump()))

    def list_available_ambulances(self, organization_id: str) -> list[AmbulanceVehicle]:
        return list(
            self.session.scalars(
                select(AmbulanceVehicle).where(
                    AmbulanceVehicle.organization_id == organization_id,
                    AmbulanceVehicle.is_deleted.is_(False),
                    AmbulanceVehicle.status == "available",
                )
            ).all()
        )

    def dispatch_ambulance(
        self,
        principal: AuthenticatedPrincipal,
        payload: AmbulanceDispatchCreate,
    ) -> AmbulanceDispatch:
        vehicle = self.amb_repo.get_by_id(payload.ambulance_id, principal.organization_id)
        if vehicle.status != "available":
            raise ValidationConflictError("Selected ambulance unit is not available.")

        now = datetime.now(timezone.utc)
        mission = AmbulanceDispatch(
            organization_id=principal.organization_id,
            created_by=principal.user_id,
            mission_number=f"AMB-{uuid.uuid4().hex[:8].upper()}",
            dispatched_at=now,
            status="dispatched",
            **payload.model_dump(),
        )
        vehicle.status = "dispatched"
        self.session.add(mission)
        self.session.flush()
        self.session.refresh(mission)
        return mission

    def complete_handover(
        self,
        principal: AuthenticatedPrincipal,
        dispatch_id: str,
        payload: AmbulanceHandoverRequest,
    ) -> AmbulanceDispatch:
        mission = self.dispatch_repo.get_by_id(dispatch_id, principal.organization_id)
        if mission.status == "completed":
            raise ValidationConflictError("Ambulance handover has already been completed.")

        now = datetime.now(timezone.utc)
        mission.pre_hospital_vitals_json = json.dumps(payload.pre_hospital_vitals)
        mission.status = "completed"
        mission.completed_at = now

        if payload.create_ed_encounter:
            ed = EmergencyEncounter(
                organization_id=principal.organization_id,
                created_by=principal.user_id,
                triage_number=f"ED-{uuid.uuid4().hex[:8].upper()}",
                patient_id=mission.patient_id,
                unregistered_patient_alias=None if mission.patient_id else f"EMS Arrival ({mission.mission_number})",
                branch_id=mission.destination_branch_id,
                triage_level=payload.triage_level,
                chief_complaint=mission.chief_complaint,
                status="triaged",
                arrived_at=now,
                timeline_json=json.dumps([{"event": "EMS_HANDOVER", "mission": mission.mission_number, "at": now.isoformat()}]),
            )
            self.session.add(ed)
            self.session.flush()
            mission.handover_ed_encounter_id = ed.id

        vehicle = self.amb_repo.get_by_id(mission.ambulance_id, principal.organization_id)
        vehicle.status = "available"
        self.session.flush()
        return mission
