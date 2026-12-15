"""Structured JSON logging with request and tenant correlation context."""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
tenant_id_ctx: ContextVar[str | None] = ContextVar("tenant_id", default=None)
actor_id_ctx: ContextVar[str | None] = ContextVar("actor_id", default=None)


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with clinical/audit correlation fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx.get(),
            "tenant_id": tenant_id_ctx.get(),
            "actor_id": actor_id_ctx.get(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload["details"] = extra_data
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root CareConnect logger with structured JSON output."""
    root = logging.getLogger("careconnect")
    root.setLevel(level)
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the careconnect namespace."""
    configure_logging()
    return logging.getLogger(f"careconnect.{name}")
