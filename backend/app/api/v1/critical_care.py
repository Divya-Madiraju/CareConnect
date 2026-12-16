"""ICU critical care and ambulance dispatch API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.models.critical_care import IcuStay
from backend.app.schemas.critical_care import (
    AmbulanceCreate,
    AmbulanceDispatchCreate,
    AmbulanceDispatchResponse,
    AmbulanceFleetTelemetryResponse,
    AmbulanceHandoverRequest,
    AmbulanceResponse,
    IcuFlowsheetCreate,
    IcuFlowsheetResponse,
    IcuStayClinicalSummaryResponse,
    IcuStayCreate,
    IcuStayResponse,
    VentilatorObservationCreate,
    VentilatorObservationResponse,
)
from backend.app.services.critical_care_service import CriticalCareService

router = APIRouter(prefix="/critical-care", tags=["icu-and-ambulance"])


@router.post("/icu/stays", response_model=IcuStayResponse, status_code=status.HTTP_201_CREATED)
def admit_to_icu(
    payload: IcuStayCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> IcuStayResponse:
    return IcuStayResponse.model_validate(CriticalCareService(db).admit_to_icu(principal, payload))


@router.get("/icu/stays", response_model=list[IcuStayResponse])
def list_active_icu_stays(
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> list[IcuStayResponse]:
    rows = db.scalars(
        select(IcuStay).where(
            IcuStay.organization_id == principal.organization_id,
            IcuStay.is_deleted.is_(False),
            IcuStay.status == "active",
        )
    ).all()
    return [IcuStayResponse.model_validate(r) for r in rows]


@router.post("/icu/stays/{icu_stay_id}/ventilator", response_model=VentilatorObservationResponse, status_code=status.HTTP_201_CREATED)
def record_ventilator(
    icu_stay_id: str,
    payload: VentilatorObservationCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("vitals:write")),
    db: Session = Depends(get_db),
) -> VentilatorObservationResponse:
    return VentilatorObservationResponse.model_validate(
        CriticalCareService(db).record_ventilator_obs(principal, icu_stay_id, payload)
    )


@router.post("/icu/stays/{icu_stay_id}/flowsheet", response_model=IcuFlowsheetResponse, status_code=status.HTTP_201_CREATED)
def add_flowsheet(
    icu_stay_id: str,
    payload: IcuFlowsheetCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("vitals:write")),
    db: Session = Depends(get_db),
) -> IcuFlowsheetResponse:
    return IcuFlowsheetResponse.model_validate(
        CriticalCareService(db).add_flowsheet_entry(principal, icu_stay_id, payload)
    )


@router.post("/icu/stays/{icu_stay_id}/stepdown", response_model=IcuStayResponse)
def stepdown_icu(
    icu_stay_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:write")),
    db: Session = Depends(get_db),
) -> IcuStayResponse:
    return IcuStayResponse.model_validate(CriticalCareService(db).stepdown_icu(principal, icu_stay_id))


@router.get("/icu/stays/{icu_stay_id}/summary", response_model=IcuStayClinicalSummaryResponse)
def get_icu_stay_summary(
    icu_stay_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> IcuStayClinicalSummaryResponse:
    return IcuStayClinicalSummaryResponse.model_validate(
        CriticalCareService(db).get_icu_stay_summary(principal.organization_id, icu_stay_id)
    )


@router.post("/ambulances", response_model=AmbulanceResponse, status_code=status.HTTP_201_CREATED)
def register_ambulance(
    payload: AmbulanceCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> AmbulanceResponse:
    return AmbulanceResponse.model_validate(CriticalCareService(db).register_ambulance(principal, payload))


@router.get("/ambulances/available", response_model=list[AmbulanceResponse])
def list_available_ambulances(
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> list[AmbulanceResponse]:
    rows = CriticalCareService(db).list_available_ambulances(principal.organization_id)
    return [AmbulanceResponse.model_validate(r) for r in rows]


@router.post("/ambulances/dispatch", response_model=AmbulanceDispatchResponse, status_code=status.HTTP_201_CREATED)
def dispatch_ambulance(
    payload: AmbulanceDispatchCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> AmbulanceDispatchResponse:
    return AmbulanceDispatchResponse.model_validate(CriticalCareService(db).dispatch_ambulance(principal, payload))


@router.post("/ambulances/dispatch/{dispatch_id}/handover", response_model=AmbulanceDispatchResponse)
def complete_handover(
    dispatch_id: str,
    payload: AmbulanceHandoverRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> AmbulanceDispatchResponse:
    return AmbulanceDispatchResponse.model_validate(
        CriticalCareService(db).complete_handover(principal, dispatch_id, payload)
    )


@router.get("/ambulances/telemetry", response_model=AmbulanceFleetTelemetryResponse)
def get_ambulance_fleet_telemetry(
    principal: AuthenticatedPrincipal = Depends(require_permissions("emergency:triage")),
    db: Session = Depends(get_db),
) -> AmbulanceFleetTelemetryResponse:
    return AmbulanceFleetTelemetryResponse.model_validate(
        CriticalCareService(db).get_ambulance_fleet_telemetry(principal.organization_id)
    )
