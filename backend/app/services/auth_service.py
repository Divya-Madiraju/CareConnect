"""Authentication, MFA, session rotation, and emergency break-glass service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.exceptions import (
    AuthenticationError,
    ResourceNotFoundError,
    ValidationConflictError,
)
from backend.app.core.security import (
    create_jwt_token,
    generate_totp_secret,
    hash_password,
    verify_password,
    verify_totp,
)
from backend.app.models.auth import BreakGlassAccessGrant, User, UserSession
from backend.app.models.organization import Organization
from backend.app.schemas.auth import (
    BreakGlassGrantRequest,
    LoginRequest,
    RegisterUserRequest,
    TokenPairResponse,
)
from backend.app.services.audit_service import AuditService

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class AuthService:
    """Handles account registration, password/MFA login, token rotation, and break-glass grants."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditService(session)

    def register_user(self, payload: RegisterUserRequest, *, actor_id: str | None = None) -> User:
        org = self.session.get(Organization, payload.organization_id)
        if org is None or org.is_deleted or not org.is_active:
            raise ResourceNotFoundError(
                "Organization not found or inactive.",
                details={"organization_id": payload.organization_id},
            )

        existing = self.session.scalar(
            select(User).where(
                User.organization_id == payload.organization_id,
                User.email == payload.email.lower(),
                User.is_deleted.is_(False),
            )
        )
        if existing is not None:
            raise ValidationConflictError("A user with this email already exists in the organization.")

        user = User(
            organization_id=payload.organization_id,
            email=payload.email.lower(),
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            role=payload.role,
            branch_id=payload.branch_id,
            department_id=payload.department_id,
        )
        self.session.add(user)
        self.session.flush()

        self.audit.record(
            organization_id=user.organization_id,
            actor_id=actor_id or user.id,
            actor_role=user.role,
            action="USER_REGISTERED",
            resource_type="User",
            resource_id=user.id,
            details={"email": user.email, "role": user.role},
        )
        return user

    def login(
        self,
        payload: LoginRequest,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenPairResponse:
        now = datetime.now(timezone.utc)
        user = self.session.scalar(
            select(User).where(
                User.organization_id == payload.organization_id,
                User.email == payload.email.lower(),
                User.is_deleted.is_(False),
            )
        )
        if user is None or not user.is_active:
            raise AuthenticationError("Invalid credentials.")

        if user.locked_until is not None and _as_utc(user.locked_until) > now:
            raise AuthenticationError("Account temporarily locked due to repeated failed attempts.")

        if not verify_password(payload.password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            self.session.flush()
            self.audit.record(
                organization_id=user.organization_id,
                actor_id=user.id,
                actor_role=user.role,
                action="USER_LOGIN_FAILED",
                resource_type="User",
                resource_id=user.id,
                outcome="denied",
                ip_address=ip_address,
            )
            # Persist failed attempt counter and audit log before raising auth error
            self.session.commit()
            raise AuthenticationError("Invalid credentials.")

        if user.mfa_enabled:
            if not payload.mfa_code or not user.mfa_secret or not verify_totp(user.mfa_secret, payload.mfa_code):
                raise AuthenticationError("Valid MFA verification code is required.")

        user.failed_login_attempts = 0
        user.locked_until = None
        token_pair = self._issue_tokens(user, ip_address=ip_address, user_agent=user_agent)

        self.audit.record(
            organization_id=user.organization_id,
            actor_id=user.id,
            actor_role=user.role,
            action="USER_LOGIN_SUCCEEDED",
            resource_type="User",
            resource_id=user.id,
            ip_address=ip_address,
        )
        return token_pair

    def _issue_tokens(
        self,
        user: User,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenPairResponse:
        access_ttl = timedelta(minutes=self.settings.access_token_expire_minutes)
        refresh_ttl = timedelta(days=self.settings.refresh_token_expire_days)

        access_token, _, _ = create_jwt_token(
            subject=user.id,
            organization_id=user.organization_id,
            role=user.role,
            token_type="access",
            expires_delta=access_ttl,
            settings=self.settings,
        )
        refresh_token, refresh_jti, refresh_exp = create_jwt_token(
            subject=user.id,
            organization_id=user.organization_id,
            role=user.role,
            token_type="refresh",
            expires_delta=refresh_ttl,
            settings=self.settings,
        )
        self.session.add(
            UserSession(
                organization_id=user.organization_id,
                user_id=user.id,
                refresh_jti=refresh_jti,
                expires_at=refresh_exp,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        self.session.flush()

        return TokenPairResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in_seconds=int(access_ttl.total_seconds()),
            user_id=user.id,
            organization_id=user.organization_id,
            role=user.role,
        )

    def refresh_tokens(self, refresh_jti: str, user_id: str) -> TokenPairResponse:
        now = datetime.now(timezone.utc)
        user_session = self.session.scalar(
            select(UserSession).where(
                UserSession.refresh_jti == refresh_jti,
                UserSession.user_id == user_id,
            )
        )
        if (
            user_session is None
            or user_session.revoked_at is not None
            or _as_utc(user_session.expires_at) <= now
        ):
            raise AuthenticationError("Refresh session is invalid or revoked.")

        user = self.session.get(User, user_id)
        if user is None or user.is_deleted or not user.is_active:
            raise AuthenticationError("User account is unavailable.")

        user_session.revoked_at = now
        self.session.flush()
        return self._issue_tokens(user)

    def revoke_session(self, refresh_jti: str, user_id: str) -> None:
        user_session = self.session.scalar(
            select(UserSession).where(
                UserSession.refresh_jti == refresh_jti,
                UserSession.user_id == user_id,
            )
        )
        if user_session is not None and user_session.revoked_at is None:
            user_session.revoked_at = datetime.now(timezone.utc)
            self.session.flush()

    def begin_mfa_setup(self, user_id: str) -> tuple[str, str]:
        user = self.session.get(User, user_id)
        if user is None:
            raise ResourceNotFoundError("User not found.")
        secret = generate_totp_secret()
        user.mfa_secret = secret
        self.session.flush()
        issuer = quote(self.settings.mfa_issuer_name)
        label = quote(f"{self.settings.mfa_issuer_name}:{user.email}")
        uri = f"otpauth://totp/{label}?secret={secret}&issuer={issuer}"
        return secret, uri

    def confirm_mfa_setup(self, user_id: str, code: str) -> None:
        user = self.session.get(User, user_id)
        if user is None or not user.mfa_secret:
            raise AuthenticationError("MFA setup has not been initialized.")
        if not verify_totp(user.mfa_secret, code):
            raise AuthenticationError("Invalid TOTP verification code.")
        user.mfa_enabled = True
        self.session.flush()
        self.audit.record(
            organization_id=user.organization_id,
            actor_id=user.id,
            actor_role=user.role,
            action="USER_MFA_ENABLED",
            resource_type="User",
            resource_id=user.id,
        )

    def grant_break_glass(
        self,
        *,
        organization_id: str,
        grantee_user_id: str,
        grantee_role: str,
        payload: BreakGlassGrantRequest,
        ip_address: str | None = None,
    ) -> BreakGlassAccessGrant:
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=self.settings.break_glass_duration_minutes)
        grant = BreakGlassAccessGrant(
            organization_id=organization_id,
            grantee_user_id=grantee_user_id,
            patient_id=payload.patient_id,
            justification=payload.justification.strip(),
            granted_at=now,
            expires_at=expires_at,
        )
        self.session.add(grant)
        self.session.flush()

        self.audit.record(
            organization_id=organization_id,
            actor_id=grantee_user_id,
            actor_role=grantee_role,
            action="BREAK_GLASS_ACCESS_GRANTED",
            resource_type="Patient",
            resource_id=payload.patient_id,
            ip_address=ip_address,
            is_break_glass=True,
            justification=grant.justification,
            details={"grant_id": grant.id, "expires_at": expires_at.isoformat()},
        )
        return grant

    def list_active_break_glass(self, organization_id: str) -> list[BreakGlassAccessGrant]:
        now = datetime.now(timezone.utc)
        grants = self.session.scalars(
            select(BreakGlassAccessGrant).where(
                BreakGlassAccessGrant.organization_id == organization_id,
                BreakGlassAccessGrant.revoked_at.is_(None),
            )
        ).all()
        return [g for g in grants if _as_utc(g.expires_at) > now]
