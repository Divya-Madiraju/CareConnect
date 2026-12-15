"""Authentication, MFA, and break-glass Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

SupportedRole = Literal[
    "patient",
    "doctor",
    "nurse",
    "emergency_clinician",
    "pharmacist",
    "lab_tech",
    "radiologist",
    "receptionist",
    "billing_staff",
    "insurance_admin",
    "hospital_admin",
    "super_admin",
]


class RegisterUserRequest(BaseModel):
    organization_id: str = Field(min_length=1, max_length=36)
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: SupportedRole = "patient"
    branch_id: str | None = None
    department_id: str | None = None


class LoginRequest(BaseModel):
    organization_id: str = Field(min_length=1, max_length=36)
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=6)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user_id: str
    organization_id: str
    role: str


class UserProfileResponse(BaseModel):
    id: str
    organization_id: str
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    mfa_enabled: bool
    permissions: list[str]


class MfaSetupResponse(BaseModel):
    secret: str
    provisioning_uri: str


class MfaVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6)


class BreakGlassGrantRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=36)
    justification: str = Field(min_length=10, max_length=1000)


class BreakGlassGrantResponse(BaseModel):
    id: str
    grantee_user_id: str
    patient_id: str
    justification: str
    granted_at: datetime
    expires_at: datetime
