"""Organization, hospital, branch, department, and audit Pydantic schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OrganizationCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    org_type: str = "multi_specialty_hospital"
    country_code: str = "IN"
    timezone: str = "Asia/Kolkata"


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    org_type: str
    country_code: str
    timezone: str
    is_active: bool
    created_at: datetime


class HospitalCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    facility_type: str = "hospital"
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    state: str | None = None
    bed_capacity: int = Field(default=0, ge=0)


class HospitalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    code: str
    name: str
    facility_type: str
    city: str | None
    bed_capacity: int
    is_active: bool


class BranchCreate(BaseModel):
    hospital_id: str
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    phone: str | None = None
    address: str | None = None
    is_emergency_enabled: bool = True


class BranchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    hospital_id: str
    code: str
    name: str
    is_emergency_enabled: bool
    is_active: bool


class DepartmentCreate(BaseModel):
    branch_id: str
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    department_type: str = "clinical"
    floor_location: str | None = None


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    branch_id: str
    code: str
    name: str
    department_type: str
    floor_location: str | None
    is_active: bool


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    occurred_at: datetime
    organization_id: str
    actor_id: str | None
    actor_role: str | None
    action: str
    resource_type: str
    resource_id: str | None
    outcome: str
    is_break_glass: bool
    justification: str | None
