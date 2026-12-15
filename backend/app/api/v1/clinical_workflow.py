"""API routes for clinical workflow automation, escalations, SBAR handovers, and discharge planning."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.security import AuthenticatedPrincipal, require_permissions
from backend.app.db.session import get_db
from backend.app.services.clinical_workflow_service import ClinicalWorkflowService

router = APIRouter(prefix="/workflows", tags=["clinical-workflows-handover-discharge"])


class WorkflowTaskCreate(BaseModel):
    task_type: Literal[
        "consultation_prep",
        "nursing_task",
        "follow_up",
        "discharge_step",
        "critical_result_ack",
        "care_coordination",
        "clinical_approval",
    ]
    title: str = Field(min_length=3, max_length=200)
    patient_id: str
    encounter_id: str | None = None
    assigned_to_id: str | None = None
    assigned_role: str = Field(default="nurse", min_length=2, max_length=40)
    priority: Literal["routine", "urgent", "stat", "critical"] = "routine"
    sla_minutes: int = Field(default=120, ge=5, le=10080)
    requires_clinician_signoff: bool = False
    ai_assisted_draft: bool = False
    notes: str | None = None


class WorkflowTaskCompleteRequest(BaseModel):
    approve_signoff: bool = False
    notes: str | None = None


class WorkflowTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    task_code: str
    task_type: str
    title: str
    patient_id: str
    assigned_role: str
    priority: str
    status: str
    escalation_level: int
    requires_clinician_signoff: bool
    ai_assisted_draft: bool
    clinician_reviewed: bool
    approved_by_id: str | None
    due_at: datetime


class HandoverCreate(BaseModel):
    patient_id: str
    admission_id: str | None = None
    to_user_id: str
    shift_label: str = Field(min_length=2, max_length=48)
    sbar_situation: str = Field(min_length=3)
    sbar_background: str = Field(min_length=3)
    sbar_assessment: str = Field(min_length=3)
    sbar_recommendation: str = Field(min_length=3)


class HandoverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    patient_id: str
    from_user_id: str
    to_user_id: str
    shift_label: str
    acknowledged_by_recipient: bool
    acknowledged_at: datetime | None


class DischargePlanCreate(BaseModel):
    admission_id: str
    planned_discharge_date: date
    medications_reconciled: bool = False
    follow_up_scheduled: bool = False
    patient_education_completed: bool = False
    discharge_destination: str = Field(default="home", min_length=2, max_length=80)
    pending_clearances: str | None = None


class DischargePlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    admission_id: str
    patient_id: str
    planned_discharge_date: date
    medications_reconciled: bool
    follow_up_scheduled: bool
    patient_education_completed: bool
    readiness_status: str
    approved_by_doctor_id: str | None


@router.post("/tasks", response_model=WorkflowTaskResponse, status_code=status.HTTP_201_CREATED)
def create_workflow_task(
    payload: WorkflowTaskCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> WorkflowTaskResponse:
    created = ClinicalWorkflowService(db).create_task(principal, **payload.model_dump())
    return WorkflowTaskResponse.model_validate(created)


@router.get("/tasks", response_model=list[WorkflowTaskResponse])
def list_workflow_tasks(
    status_filter: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> list[WorkflowTaskResponse]:
    tasks = ClinicalWorkflowService(db).list_tasks(principal.organization_id, status_filter=status_filter)
    return [WorkflowTaskResponse.model_validate(t) for t in tasks]


@router.post("/tasks/{task_id}/complete", response_model=WorkflowTaskResponse)
def complete_workflow_task(
    task_id: str,
    payload: WorkflowTaskCompleteRequest,
    principal: AuthenticatedPrincipal = Depends(require_permissions("patient:read")),
    db: Session = Depends(get_db),
) -> WorkflowTaskResponse:
    updated = ClinicalWorkflowService(db).complete_or_approve_task(
        principal,
        task_id,
        approve_signoff=payload.approve_signoff,
        notes=payload.notes,
    )
    return WorkflowTaskResponse.model_validate(updated)


@router.post("/tasks/escalate-overdue", response_model=list[WorkflowTaskResponse])
def escalate_overdue_workflow_tasks(
    reference_time: datetime | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> list[WorkflowTaskResponse]:
    escalated = ClinicalWorkflowService(db).escalate_overdue_tasks(principal, reference_time=reference_time)
    return [WorkflowTaskResponse.model_validate(t) for t in escalated]


@router.post("/handovers", response_model=HandoverResponse, status_code=status.HTTP_201_CREATED)
def create_sbar_handover(
    payload: HandoverCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> HandoverResponse:
    handover = ClinicalWorkflowService(db).create_handover(principal, **payload.model_dump())
    return HandoverResponse.model_validate(handover)


@router.post("/handovers/{handover_id}/acknowledge", response_model=HandoverResponse)
def acknowledge_sbar_handover(
    handover_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> HandoverResponse:
    ack = ClinicalWorkflowService(db).acknowledge_handover(principal, handover_id)
    return HandoverResponse.model_validate(ack)


@router.post("/discharge-plans", response_model=DischargePlanResponse, status_code=status.HTTP_201_CREATED)
def create_discharge_plan(
    payload: DischargePlanCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("ehr:read")),
    db: Session = Depends(get_db),
) -> DischargePlanResponse:
    plan = ClinicalWorkflowService(db).create_discharge_plan(principal, **payload.model_dump())
    return DischargePlanResponse.model_validate(plan)


@router.post("/discharge-plans/{plan_id}/approve", response_model=DischargePlanResponse)
def approve_discharge_plan(
    plan_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("discharge:approve")),
    db: Session = Depends(get_db),
) -> DischargePlanResponse:
    plan = ClinicalWorkflowService(db).approve_discharge_plan(principal, plan_id)
    return DischargePlanResponse.model_validate(plan)
