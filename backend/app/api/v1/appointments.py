"""Appointment scheduling, doctor availability, calendar views, and waitlist API routes."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, get_current_principal, require_permissions
from backend.app.db.session import get_db
from backend.app.schemas.appointment import (
    AppointmentCancelRequest,
    AppointmentCreate,
    AppointmentRescheduleRequest,
    AppointmentResponse,
    AvailableSlotResponse,
    DoctorProfileCreate,
    DoctorProfileResponse,
    DoctorScheduleCreate,
    DoctorScheduleResponse,
    ProviderAvailabilitySummary,
    WaitlistCreate,
    WaitlistPromoteRequest,
    WaitlistResponse,
)
from backend.app.services.appointment_service import AppointmentService

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post("/doctors", response_model=DoctorProfileResponse, status_code=status.HTTP_201_CREATED)
def create_doctor_profile(
    payload: DoctorProfileCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> DoctorProfileResponse:
    doctor = AppointmentService(db).create_doctor_profile(principal, payload)
    return DoctorProfileResponse.model_validate(doctor)


@router.get("/doctors", response_model=list[DoctorProfileResponse])
def list_doctors(
    department_id: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[DoctorProfileResponse]:
    doctors = AppointmentService(db).list_doctors(principal.organization_id, department_id=department_id)
    return [DoctorProfileResponse.model_validate(d) for d in doctors]


@router.post("/doctors/{doctor_id}/schedules", response_model=DoctorScheduleResponse, status_code=status.HTTP_201_CREATED)
def add_doctor_schedule(
    doctor_id: str,
    payload: DoctorScheduleCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> DoctorScheduleResponse:
    sched = AppointmentService(db).add_schedule(principal, doctor_id, payload)
    return DoctorScheduleResponse.model_validate(sched)


@router.get("/doctors/{doctor_id}/slots", response_model=list[AvailableSlotResponse])
def get_available_slots(
    doctor_id: str,
    target_date: date = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[AvailableSlotResponse]:
    return AppointmentService(db).get_slots_for_date(principal.organization_id, doctor_id, target_date)


@router.post("", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
def book_appointment(
    payload: AppointmentCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).book_appointment(principal, payload)
    return AppointmentResponse.model_validate(appt)


@router.get("/calendar", response_model=list[AppointmentResponse])
def get_calendar(
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    doctor_id: str | None = Query(default=None),
    department_id: str | None = Query(default=None),
    patient_id: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[AppointmentResponse]:
    appts = AppointmentService(db).calendar_view(
        principal.organization_id,
        start=start,
        end=end,
        doctor_id=doctor_id,
        department_id=department_id,
        patient_id=patient_id,
    )
    return [AppointmentResponse.model_validate(a) for a in appts]


@router.post("/{appointment_id}/confirm", response_model=AppointmentResponse)
def confirm_appointment(
    appointment_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("appointment:write")),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).transition_status(principal, appointment_id, new_status="confirmed")
    return AppointmentResponse.model_validate(appt)


@router.post("/{appointment_id}/check-in", response_model=AppointmentResponse)
def check_in_appointment(
    appointment_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("appointment:read")),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).transition_status(principal, appointment_id, new_status="checked_in")
    return AppointmentResponse.model_validate(appt)


@router.post("/{appointment_id}/no-show", response_model=AppointmentResponse)
def mark_no_show(
    appointment_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("appointment:write")),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).transition_status(principal, appointment_id, new_status="no_show")
    return AppointmentResponse.model_validate(appt)


@router.post("/{appointment_id}/cancel", response_model=AppointmentResponse)
def cancel_appointment(
    appointment_id: str,
    payload: AppointmentCancelRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).transition_status(
        principal,
        appointment_id,
        new_status="cancelled",
        cancel_reason=payload.reason,
    )
    return AppointmentResponse.model_validate(appt)


@router.post("/{appointment_id}/reschedule", response_model=AppointmentResponse)
def reschedule_appointment(
    appointment_id: str,
    payload: AppointmentRescheduleRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).reschedule_appointment(principal, appointment_id, payload)
    return AppointmentResponse.model_validate(appt)


@router.post("/waitlist", response_model=WaitlistResponse, status_code=status.HTTP_201_CREATED)
def join_waitlist(
    payload: WaitlistCreate,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> WaitlistResponse:
    entry = AppointmentService(db).join_waitlist(principal, payload)
    return WaitlistResponse.model_validate(entry)


@router.get("/waitlist", response_model=list[WaitlistResponse])
def list_waitlist(
    doctor_id: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("appointment:read")),
    db: Session = Depends(get_db),
) -> list[WaitlistResponse]:
    entries = AppointmentService(db).list_waitlist(principal.organization_id, doctor_id=doctor_id)
    return [WaitlistResponse.model_validate(e) for e in entries]


@router.get("/availability-matrix", response_model=list[ProviderAvailabilitySummary])
def get_availability_matrix(
    target_date: date = Query(...),
    department_id: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ProviderAvailabilitySummary]:
    rows = AppointmentService(db).get_availability_matrix(
        principal.organization_id, target_date, department_id=department_id
    )
    return [ProviderAvailabilitySummary.model_validate(r) for r in rows]


@router.post("/waitlist/{waitlist_id}/promote", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
def promote_waitlist_entry(
    waitlist_id: str,
    payload: WaitlistPromoteRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("appointment:write")),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appt = AppointmentService(db).promote_waitlist_entry(
        principal,
        waitlist_id,
        scheduled_start=payload.scheduled_start,
        reason=payload.reason,
    )
    return AppointmentResponse.model_validate(appt)
