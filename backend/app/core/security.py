"""Password hashing, JWT lifecycle, TOTP MFA, RBAC permission matrix, and FastAPI auth dependencies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.core.exceptions import AuthenticationError, AuthorizationError, TenantIsolationError
from backend.app.core.logging import actor_id_ctx, tenant_id_ctx
from backend.app.db.session import get_db
from backend.app.models.auth import User

_password_hasher = PasswordHasher()
_bearer_scheme = HTTPBearer(auto_error=False)


ROLE_PERMISSIONS: dict[str, set[str]] = {
    "patient": {
        "patient:read_self",
        "appointment:book_self",
        "appointment:read_self",
        "prescription:read_self",
        "lab:read_self",
        "billing:read_self",
        "message:send_self",
        "consent:manage_self",
    },
    "doctor": {
        "patient:read",
        "patient:write",
        "appointment:read",
        "appointment:write",
        "ehr:read",
        "ehr:write",
        "prescription:read",
        "prescription:prescribe",
        "lab:order",
        "lab:read",
        "radiology:order",
        "telemedicine:conduct",
        "admission:request",
        "discharge:approve",
        "break_glass:request",
    },
    "nurse": {
        "patient:read",
        "appointment:read",
        "ehr:read",
        "vitals:write",
        "nursing:write",
        "bed:read",
        "emergency:triage",
        "lab:sample_collect",
    },
    "emergency_clinician": {
        "patient:read",
        "patient:write",
        "ehr:read",
        "ehr:write",
        "emergency:triage",
        "emergency:write",
        "prescription:prescribe",
        "lab:order",
        "bed:read",
        "break_glass:request",
    },
    "pharmacist": {
        "prescription:read",
        "pharmacy:read",
        "pharmacy:write",
        "pharmacy:dispense",
        "billing:create_pharmacy",
    },
    "lab_tech": {
        "lab:read",
        "lab:sample_collect",
        "lab:result_enter",
        "lab:result_verify",
        "radiology:read",
    },
    "billing_staff": {
        "billing:read",
        "billing:write",
        "billing:refund",
        "insurance:read",
        "insurance:write",
    },
    "hospital_admin": {
        "org:read",
        "org:write",
        "staff:read",
        "staff:write",
        "patient:read",
        "appointment:read",
        "bed:read",
        "bed:write",
        "billing:read",
        "audit:read",
        "analytics:read",
        "workflow:manage",
    },
    "radiologist": {
        "patient:read",
        "ehr:read",
        "radiology:read",
        "radiology:order",
    },
    "receptionist": {
        "patient:read",
        "patient:write",
        "appointment:read",
        "appointment:write",
        "bed:read",
        "billing:read",
        "emergency:triage",
    },
    "insurance_admin": {
        "billing:read",
        "insurance:read",
        "insurance:write",
        "patient:read",
    },
    "super_admin": {"*"},
}


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: str
    organization_id: str
    email: str
    full_name: str
    role: str
    permissions: frozenset[str]


def hash_password(plain_password: str) -> str:
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def compute_totp(secret: str, *, for_time: int | None = None, step_seconds: int = 30) -> str:
    padded = secret + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded.upper(), casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // step_seconds)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{code_int % 1_000_000:06d}"


def verify_totp(secret: str, code: str, *, window: int = 1) -> bool:
    if not code or not code.isdigit() or len(code) != 6:
        return False
    now = int(time.time())
    for delta in range(-window, window + 1):
        expected = compute_totp(secret, for_time=now + delta * 30)
        if hmac.compare_digest(expected, code):
            return True
    return False


def create_jwt_token(
    *,
    subject: str,
    organization_id: str,
    role: str,
    token_type: str,
    expires_delta: timedelta,
    settings: Settings,
    jti: str | None = None,
) -> tuple[str, str, datetime]:
    token_jti = jti or str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    payload = {
        "sub": subject,
        "org": organization_id,
        "role": role,
        "type": token_type,
        "jti": token_jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return encoded, token_jti, expires_at


def decode_jwt_token(token: str, settings: Settings, *, expected_type: str = "access") -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Unexpected token type supplied.")
    if not payload.get("sub") or not payload.get("org"):
        raise AuthenticationError("Malformed authentication token claims.")
    return payload


def permissions_for_role(role: str) -> frozenset[str]:
    return frozenset(ROLE_PERMISSIONS.get(role, set()))


def has_permission(principal: AuthenticatedPrincipal, required_permission: str) -> bool:
    if "*" in principal.permissions:
        return True
    return required_permission in principal.permissions


def _get_effective_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Missing Bearer authentication token.")

    settings = _get_effective_settings(request)
    payload = decode_jwt_token(credentials.credentials, settings, expected_type="access")
    user = db.get(User, payload["sub"])
    if user is None or user.is_deleted or not user.is_active:
        raise AuthenticationError("User account is inactive or unavailable.")
    if user.organization_id != payload["org"]:
        raise TenantIsolationError("Token organization mismatch.")

    tenant_id_ctx.set(user.organization_id)
    actor_id_ctx.set(user.id)

    return AuthenticatedPrincipal(
        user_id=user.id,
        organization_id=user.organization_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        permissions=permissions_for_role(user.role),
    )


def require_permissions(*required: str) -> Callable[[AuthenticatedPrincipal], AuthenticatedPrincipal]:
    """Dependency enforcing RBAC permissions on an endpoint."""

    def _checker(principal: AuthenticatedPrincipal = Depends(get_current_principal)) -> AuthenticatedPrincipal:
        for perm in required:
            if not has_permission(principal, perm):
                raise AuthorizationError(
                    f"Role '{principal.role}' lacks required permission '{perm}'.",
                    details={"required_permission": perm, "role": principal.role},
                )
        return principal

    return _checker


def assert_same_tenant(principal: AuthenticatedPrincipal, target_organization_id: str) -> None:
    if principal.role != "super_admin" and principal.organization_id != target_organization_id:
        raise TenantIsolationError(
            "Cross-tenant access is prohibited.",
            details={"requested_organization_id": target_organization_id},
        )


def validate_password_policy(plain_password: str, *, min_length: int = 12) -> tuple[bool, list[str]]:
    """Validate enterprise clinical password complexity and return (is_valid, violations)."""
    violations: list[str] = []
    if len(plain_password) < min_length:
        violations.append(f"Password must be at least {min_length} characters long.")
    if any(ch.isspace() for ch in plain_password):
        violations.append("Password must not contain whitespace.")
    if not any(ch.isupper() for ch in plain_password):
        violations.append("Password must contain at least one uppercase letter.")
    if not any(ch.islower() for ch in plain_password):
        violations.append("Password must contain at least one lowercase letter.")
    if not any(ch.isdigit() for ch in plain_password):
        violations.append("Password must contain at least one digit.")
    if not any(not ch.isalnum() and not ch.isspace() for ch in plain_password):
        violations.append("Password must contain at least one special character.")
    return len(violations) == 0, violations


def inspect_token_metadata(
    token: str,
    settings: Settings,
    *,
    expected_type: str = "access",
) -> dict[str, object]:
    """Return non-sensitive token lifecycle diagnostics for session telemetry."""
    payload = decode_jwt_token(token, settings, expected_type=expected_type)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    exp_ts = int(payload.get("exp", 0))
    return {
        "subject": payload["sub"],
        "organization_id": payload["org"],
        "role": payload.get("role"),
        "token_type": payload.get("type"),
        "jti": payload.get("jti"),
        "issued_at": payload.get("iat"),
        "expires_at": exp_ts,
        "remaining_seconds": max(0, exp_ts - now_ts),
    }
