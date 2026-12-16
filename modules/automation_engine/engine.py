"""Notification adapters and workflow automation engine with approval and retry controls."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol


class NotificationAdapter(Protocol):
    channel: str

    def send(self, *, recipient: str, subject: str, body: str) -> dict[str, Any]:
        ...


class MockNotificationAdapter:
    """Local development adapter requiring zero paid email/SMS credentials."""

    def __init__(self, channel: str = "in_app") -> None:
        self.channel = channel
        self.sent_messages: list[dict[str, Any]] = []

    @staticmethod
    def _sanitize_for_insecure_channel(channel: str, body: str) -> str:
        if channel in {"sms", "email"}:
            return (
                "CareConnect Notice: You have an update in your secure Patient Portal. "
                "Sign in to CareConnect to view details."
            )
        return body

    def send(self, *, recipient: str, subject: str, body: str) -> dict[str, Any]:
        safe_body = self._sanitize_for_insecure_channel(self.channel, body)
        record = {
            "delivery_id": f"MSG-{uuid.uuid4().hex[:8].upper()}",
            "channel": self.channel,
            "adapter_mode": "mock_local",
            "recipient": recipient,
            "subject": subject,
            "body": safe_body,
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "status": "delivered_mock",
        }
        self.sent_messages.append(record)
        return record


@dataclass
class WorkflowRule:
    id: str
    name: str
    trigger_event: str
    channel: str
    requires_human_approval: bool = False
    max_retries: int = 3
    enabled: bool = True


@dataclass
class WorkflowExecutionLog:
    execution_id: str
    rule_id: str
    trigger_event: str
    status: str  # pending_approval | executed | failed
    attempts: int
    executed_at: str
    details: dict[str, Any] = field(default_factory=dict)


class WorkflowAutomationEngine:
    """Executes configurable clinical/operational notification and reminder workflows."""

    def __init__(self) -> None:
        self.rules: dict[str, WorkflowRule] = {}
        self.executions: list[WorkflowExecutionLog] = []
        self.adapters: dict[str, MockNotificationAdapter] = {
            "in_app": MockNotificationAdapter("in_app"),
            "email": MockNotificationAdapter("email"),
            "sms": MockNotificationAdapter("sms"),
        }
        self._register_default_rules()

    def _register_default_rules(self) -> None:
        defaults = [
            WorkflowRule("wf-appt-rem", "Appointment Reminder", "appointment.booked", "sms", False),
            WorkflowRule("wf-lab-rel", "Lab Result Available", "lab.result_released", "in_app", False),
            WorkflowRule("wf-eq-maint", "Equipment Maintenance Due", "equipment.maintenance_due", "email", True),
        ]
        for rule in defaults:
            self.rules[rule.id] = rule

    def register_rule(self, rule: WorkflowRule) -> WorkflowRule:
        self.rules[rule.id] = rule
        return rule

    def trigger(
        self,
        *,
        trigger_event: str,
        recipient: str,
        subject: str,
        body: str,
        approved_by: str | None = None,
    ) -> list[WorkflowExecutionLog]:
        results: list[WorkflowExecutionLog] = []
        for rule in self.rules.values():
            if not rule.enabled or rule.trigger_event != trigger_event:
                continue
            if rule.requires_human_approval and not approved_by:
                log = WorkflowExecutionLog(
                    execution_id=f"EXE-{uuid.uuid4().hex[:8].upper()}",
                    rule_id=rule.id,
                    trigger_event=trigger_event,
                    status="pending_approval",
                    attempts=0,
                    executed_at=datetime.now(timezone.utc).isoformat(),
                    details={"reason": "Sensitive workflow requires human approval."},
                )
                self.executions.append(log)
                results.append(log)
                continue

            adapter = self.adapters.get(rule.channel, self.adapters["in_app"])
            delivery = adapter.send(recipient=recipient, subject=subject, body=body)
            log = WorkflowExecutionLog(
                execution_id=f"EXE-{uuid.uuid4().hex[:8].upper()}",
                rule_id=rule.id,
                trigger_event=trigger_event,
                status="executed",
                attempts=1,
                executed_at=datetime.now(timezone.utc).isoformat(),
                details={"delivery": delivery, "approved_by": approved_by},
            )
            self.executions.append(log)
            results.append(log)
        return results

    def dry_run(self, *, trigger_event: str, approved_by: str | None = None) -> list[dict[str, Any]]:
        """Evaluate which workflow rules would fire without sending notifications or recording executions."""
        matches: list[dict[str, Any]] = []
        for rule in self.rules.values():
            if not rule.enabled or rule.trigger_event != trigger_event:
                continue
            would_block = rule.requires_human_approval and not approved_by
            matches.append(
                {
                    "rule_id": rule.id,
                    "rule_name": rule.name,
                    "channel": rule.channel,
                    "requires_human_approval": rule.requires_human_approval,
                    "would_status": "pending_approval" if would_block else "executed",
                    "phi_redacted_on_channel": rule.channel in {"sms", "email"},
                }
            )
        return matches

    def get_execution_summary(self) -> dict[str, Any]:
        """Return aggregate workflow execution counts by status and rule."""
        by_status: dict[str, int] = {}
        for entry in self.executions:
            by_status[entry.status] = by_status.get(entry.status, 0) + 1
        return {
            "total_rules": len(self.rules),
            "enabled_rules": sum(1 for r in self.rules.values() if r.enabled),
            "total_executions": len(self.executions),
            "by_status": by_status,
        }
