"""Centralized immutable audit logging service."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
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

    def summarize_for_organization(
        self,
        organization_id: str,
        *,
        limit: int = 500,
    ) -> dict[str, Any]:
        """Return action, resource-type, outcome, and break-glass counts for a tenant."""
        events = self.list_for_organization(organization_id, limit=limit)
        action_counts = Counter(e.action for e in events)
        resource_counts = Counter(e.resource_type for e in events)
        break_glass_count = sum(1 for e in events if e.is_break_glass)
        failure_count = sum(1 for e in events if e.outcome != "success")
        return {
            "organization_id": organization_id,
            "total_events": len(events),
            "break_glass_count": break_glass_count,
            "failure_count": failure_count,
            "action_counts": dict(sorted(action_counts.items())),
            "resource_type_counts": dict(sorted(resource_counts.items())),
        }

    def compute_integrity_chain_digest(
        self,
        organization_id: str,
        *,
        limit: int = 200,
    ) -> dict[str, Any]:
        """Compute a deterministic SHA-256 chain digest over recent tenant audit events."""
        stmt = (
            select(AuditEvent)
            .where(AuditEvent.organization_id == organization_id)
            .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
            .limit(limit)
        )
        events = list(self.session.scalars(stmt).all())
        running = hashlib.sha256(organization_id.encode("utf-8")).hexdigest()
        for event in events:
            payload = "|".join(
                [
                    running,
                    event.id,
                    event.action,
                    event.resource_type,
                    event.resource_id or "",
                    event.outcome,
                    "1" if event.is_break_glass else "0",
                    event.details_json or "{}",
                ]
            )
            running = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return {
            "organization_id": organization_id,
            "event_count": len(events),
            "chain_digest": running,
            "first_event_id": events[0].id if events else None,
            "last_event_id": events[-1].id if events else None,
        }
