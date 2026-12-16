"""Background task queue supporting Redis lists with retry and dead-letter handling."""

from __future__ import annotations

import json
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

import redis

from backend.app.core.logging import get_logger

logger = get_logger("workers")


class TaskQueueService:
    """Coordinates asynchronous healthcare jobs (reminders, reports, indexing) via Redis or memory fallback."""

    QUEUE_KEY = "careconnect:jobs:pending"
    DLQ_KEY = "careconnect:jobs:dead_letter"

    def __init__(self, redis_url: str | None = None, *, socket_timeout: float = 1.5) -> None:
        self._client: redis.Redis | None = None
        self._mem_queue: deque[str] = deque()
        self._mem_dlq: list[str] = []
        self._handlers: dict[str, Callable[[dict[str, Any]], Any]] = {}
        if redis_url and redis_url.startswith("redis://"):
            try:
                self._client = redis.Redis.from_url(
                    redis_url,
                    decode_responses=True,
                    socket_timeout=socket_timeout,
                    socket_connect_timeout=socket_timeout,
                )
            except Exception as exc:
                logger.warning("Redis queue init failed; using memory queue: %s", exc)
                self._client = None

    def register_handler(self, job_type: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        self._handlers[job_type] = handler

    def enqueue(
        self,
        *,
        job_type: str,
        organization_id: str,
        payload: dict[str, Any],
        max_retries: int = 2,
    ) -> dict[str, Any]:
        job = {
            "job_id": f"JOB-{uuid.uuid4().hex[:10].upper()}",
            "job_type": job_type,
            "organization_id": organization_id,
            "payload": payload,
            "attempts": 0,
            "max_retries": max_retries,
            "enqueued_at": datetime.now(timezone.utc).isoformat(),
        }
        encoded = json.dumps(job, default=str)
        if self._client is not None:
            try:
                self._client.rpush(self.QUEUE_KEY, encoded)
                job["backend"] = "redis"
                return job
            except Exception as exc:
                logger.warning("Redis rpush failed; queuing in memory: %s", exc)
        self._mem_queue.append(encoded)
        job["backend"] = "memory_fallback"
        return job

    def _pop_raw(self) -> str | None:
        if self._client is not None:
            try:
                raw = self._client.lpop(self.QUEUE_KEY)
                if raw is not None:
                    return raw
            except Exception as exc:
                logger.warning("Redis lpop failed: %s", exc)
        return self._mem_queue.popleft() if self._mem_queue else None

    def _push_raw(self, key: str, encoded: str) -> None:
        if self._client is not None:
            try:
                self._client.rpush(key, encoded)
                return
            except Exception:
                pass
        if key == self.DLQ_KEY:
            self._mem_dlq.append(encoded)
        else:
            self._mem_queue.append(encoded)

    def process_next(self) -> dict[str, Any] | None:
        raw = self._pop_raw()
        if raw is None:
            return None
        job = json.loads(raw)
        handler = self._handlers.get(job["job_type"])
        if handler is None:
            job["error"] = f"No handler registered for {job['job_type']}"
            self._push_raw(self.DLQ_KEY, json.dumps(job))
            return {"status": "dead_letter", "job": job}

        try:
            job["attempts"] += 1
            result = handler(job)
            return {"status": "completed", "job": job, "result": result}
        except Exception as exc:
            job["last_error"] = str(exc)
            if job["attempts"] <= job["max_retries"]:
                job["next_retry_delay_seconds"] = self.compute_retry_backoff_seconds(job["attempts"])
                self._push_raw(self.QUEUE_KEY, json.dumps(job))
                return {"status": "requeued", "job": job}
            self._push_raw(self.DLQ_KEY, json.dumps(job))
            return {"status": "dead_letter", "job": job}

    @staticmethod
    def compute_retry_backoff_seconds(
        attempts: int,
        *,
        base_seconds: float = 2.0,
        max_seconds: float = 300.0,
    ) -> float:
        """Compute bounded exponential retry backoff delay in seconds."""
        exponent = max(0, attempts - 1)
        return float(min(max_seconds, base_seconds * (2**exponent)))

    def pending_count(self) -> int:
        if self._client is not None:
            try:
                return int(self._client.llen(self.QUEUE_KEY))
            except Exception:
                pass
        return len(self._mem_queue)

    def dead_letter_count(self) -> int:
        if self._client is not None:
            try:
                return int(self._client.llen(self.DLQ_KEY))
            except Exception:
                pass
        return len(self._mem_dlq)

    def queue_health(self) -> dict[str, Any]:
        """Return queue depth, dead-letter count, and registered worker handlers."""
        return {
            "backend_mode": "redis" if self._client is not None else "memory_fallback",
            "pending_count": self.pending_count(),
            "dead_letter_count": self.dead_letter_count(),
            "registered_handlers": sorted(self._handlers.keys()),
        }

    def drain_pending(self, max_jobs: int = 50) -> list[dict[str, Any]]:
        """Process up to max_jobs currently queued items and return outcomes."""
        outcomes: list[dict[str, Any]] = []
        for _ in range(max_jobs):
            outcome = self.process_next()
            if outcome is None:
                break
            outcomes.append(outcome)
        return outcomes
