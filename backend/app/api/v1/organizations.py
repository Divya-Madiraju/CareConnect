"""Multi-tenant organization, hospital, branch, department, and audit API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.exceptions import ValidationConflictError
from backend.app.core.security import (
    AuthenticatedPrincipal,
    assert_same_tenant,
    require_permissions,
)
from backend.app.db.session import get_db
from backend.app.models.organization import Branch, Department, Hospital, Organization
from backend.app.repositories.base import TenantScopedRepository
from backend.app.schemas.organization import (
    AuditEventResponse,
    BranchCreate,
    BranchResponse,
    DepartmentCreate,
    DepartmentResponse,
    HospitalCreate,
    HospitalResponse,
    OrganizationCreate,
    OrganizationResponse,
)
from backend.app.services.audit_service import AuditService

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    db: Session = Depends(get_db),
) -> Organization:
    existing = db.scalar(select(Organization).where(Organization.code == payload.code))
    if existing is not None:
        raise ValidationConflictError("Organization code already exists.")
    org = Organization(**payload.model_dump())
    db.add(org)
    db.flush()
    db.refresh(org)
    return org


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization(
    organization_id: str,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> Organization:
    assert_same_tenant(principal, organization_id)
    org = db.get(Organization, organization_id)
    if org is None or org.is_deleted:
        from backend.app.core.exceptions import ResourceNotFoundError

        raise ResourceNotFoundError("Organization not found.")
    return org


@router.post("/hospitals", response_model=HospitalResponse, status_code=status.HTTP_201_CREATED)
def create_hospital(
    payload: HospitalCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> Hospital:
    repo = TenantScopedRepository(Hospital, db)
    hospital = Hospital(
        organization_id=principal.organization_id,
        organization_ref_id=principal.organization_id,
        created_by=principal.user_id,
        **payload.model_dump(),
    )
    created = repo.create(hospital)
    AuditService(db).record(
        organization_id=principal.organization_id,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action="HOSPITAL_CREATED",
        resource_type="Hospital",
        resource_id=created.id,
    )
    return created


@router.get("/hospitals/list", response_model=list[HospitalResponse])
def list_hospitals(
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:read")),
    db: Session = Depends(get_db),
) -> list[Hospital]:
    items, _ = TenantScopedRepository(Hospital, db).list(principal.organization_id, limit=100)
    return items


@router.post("/branches", response_model=BranchResponse, status_code=status.HTTP_201_CREATED)
def create_branch(
    payload: BranchCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> Branch:
    TenantScopedRepository(Hospital, db).get_by_id(payload.hospital_id, principal.organization_id)
    branch = Branch(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        **payload.model_dump(),
    )
    return TenantScopedRepository(Branch, db).create(branch)


@router.post("/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    principal: AuthenticatedPrincipal = Depends(require_permissions("org:write")),
    db: Session = Depends(get_db),
) -> Department:
    TenantScopedRepository(Branch, db).get_by_id(payload.branch_id, principal.organization_id)
    dept = Department(
        organization_id=principal.organization_id,
        created_by=principal.user_id,
        **payload.model_dump(),
    )
    return TenantScopedRepository(Department, db).create(dept)


@router.get("/audit-events/list", response_model=list[AuditEventResponse])
def list_audit_events(
    break_glass_only: bool = False,
    principal: AuthenticatedPrincipal = Depends(require_permissions("audit:read")),
    db: Session = Depends(get_db),
) -> list[AuditEventResponse]:
    events = AuditService(db).list_for_organization(
        principal.organization_id,
        break_glass_only=break_glass_only,
        limit=100,
    )
    return [AuditEventResponse.model_validate(e) for e in events]


@router.get("/audit-events/summary")
def get_audit_summary(
    principal: AuthenticatedPrincipal = Depends(require_permissions("audit:read")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    service = AuditService(db)
    summary = service.summarize_for_organization(principal.organization_id)
    summary["integrity_chain"] = service.compute_integrity_chain_digest(principal.organization_id)
    return summary
