"""Centralized immutable audit logging service."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.core.logging import request_id_ctx
from backend.app.models.audit import AuditEvent


class AuditService:
    """Records and queries tamper-evident healthcare audit events."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        *,
        organization_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        actor_id: str | None = None,
        actor_role: str | None = None,
        outcome: str = "success",
        ip_address: str | None = None,
        is_break_glass: bool = False,
        justification: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            organization_id=organization_id,
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            request_id=request_id_ctx.get(),
            ip_address=ip_address,
            is_break_glass=is_break_glass,
            justification=justification,
            details_json=json.dumps(details or {}, default=str),
        )
        self.session.add(event)
        self.session.flush()
        return event

    def list_for_organization(
        self,
        organization_id: str,
        *,
        action: str | None = None,
        break_glass_only: bool = False,
        limit: int = 50,
    ) -> list[AuditEvent]:
        stmt = (
            select(AuditEvent)
            .where(AuditEvent.organization_id == organization_id)
            .order_by(desc(AuditEvent.occurred_at))
            .limit(limit)
        )
        if action:
            stmt = stmt.where(AuditEvent.action == action)
        if break_glass_only:
            stmt = stmt.where(AuditEvent.is_break_glass.is_(True))
        return list(self.session.scalars(stmt).all())
