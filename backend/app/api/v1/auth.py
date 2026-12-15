"""Authentication, MFA, session rotation, and emergency break-glass API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.core.security import (
    AuthenticatedPrincipal,
    decode_jwt_token,
    get_current_principal,
    require_permissions,
)
from backend.app.db.session import get_db
from backend.app.schemas.auth import (
    BreakGlassGrantRequest,
    BreakGlassGrantResponse,
    LoginRequest,
    MfaSetupResponse,
    MfaVerifyRequest,
    RefreshTokenRequest,
    RegisterUserRequest,
    TokenPairResponse,
    UserProfileResponse,
)
from backend.app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["authentication"])


def _settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.post("/register", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterUserRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    service = AuthService(db, _settings(request))
    user = service.register_user(payload)
    from backend.app.core.security import permissions_for_role

    return UserProfileResponse(
        id=user.id,
        organization_id=user.organization_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        mfa_enabled=user.mfa_enabled,
        permissions=sorted(permissions_for_role(user.role)),
    )


@router.post("/login", response_model=TokenPairResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenPairResponse:
    service = AuthService(db, _settings(request))
    client_host = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return service.login(payload, ip_address=client_host, user_agent=user_agent)


@router.post("/refresh", response_model=TokenPairResponse)
def refresh(
    payload: RefreshTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenPairResponse:
    cfg = _settings(request)
    decoded = decode_jwt_token(payload.refresh_token, cfg, expected_type="refresh")
    service = AuthService(db, cfg)
    return service.refresh_tokens(decoded["jti"], decoded["sub"])


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: RefreshTokenRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> None:
    cfg = _settings(request)
    decoded = decode_jwt_token(payload.refresh_token, cfg, expected_type="refresh")
    AuthService(db, cfg).revoke_session(decoded["jti"], principal.user_id)


@router.get("/me", response_model=UserProfileResponse)
def me(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    from backend.app.models.auth import User

    user = db.get(User, principal.user_id)
    return UserProfileResponse(
        id=principal.user_id,
        organization_id=principal.organization_id,
        email=principal.email,
        full_name=principal.full_name,
        role=principal.role,
        is_active=bool(user.is_active) if user else True,
        mfa_enabled=bool(user.mfa_enabled) if user else False,
        permissions=sorted(principal.permissions),
    )


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def mfa_setup(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MfaSetupResponse:
    secret, uri = AuthService(db, _settings(request)).begin_mfa_setup(principal.user_id)
    return MfaSetupResponse(secret=secret, provisioning_uri=uri)


@router.post("/mfa/verify", status_code=status.HTTP_204_NO_CONTENT)
def mfa_verify(
    payload: MfaVerifyRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> None:
    AuthService(db, _settings(request)).confirm_mfa_setup(principal.user_id, payload.code)


@router.post("/break-glass", response_model=BreakGlassGrantResponse, status_code=status.HTTP_201_CREATED)
def grant_break_glass(
    payload: BreakGlassGrantRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_permissions("break_glass:request")),
    db: Session = Depends(get_db),
) -> BreakGlassGrantResponse:
    client_host = request.client.host if request.client else None
    grant = AuthService(db, _settings(request)).grant_break_glass(
        organization_id=principal.organization_id,
        grantee_user_id=principal.user_id,
        grantee_role=principal.role,
        payload=payload,
        ip_address=client_host,
    )
    return BreakGlassGrantResponse(
        id=grant.id,
        grantee_user_id=grant.grantee_user_id,
        patient_id=grant.patient_id,
        justification=grant.justification,
        granted_at=grant.granted_at,
        expires_at=grant.expires_at,
    )


@router.get("/break-glass/active", response_model=list[BreakGlassGrantResponse])
def list_active_break_glass(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_permissions("audit:read")),
    db: Session = Depends(get_db),
) -> list[BreakGlassGrantResponse]:
    grants = AuthService(db, _settings(request)).list_active_break_glass(principal.organization_id)
    return [
        BreakGlassGrantResponse(
            id=g.id,
            grantee_user_id=g.grantee_user_id,
            patient_id=g.patient_id,
            justification=g.justification,
            granted_at=g.granted_at,
            expires_at=g.expires_at,
        )
        for g in grants
    ]
