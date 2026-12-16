"""Unit tests for Redis cache prefix isolation, invalidation, graceful failure fallback, and task queue."""

from __future__ import annotations

from backend.app.core.cache import CacheService
from backend.app.workers.task_queue import TaskQueueService


def test_cache_service_handles_unreachable_redis_gracefully() -> None:
    # Unreachable local port must degrade cleanly to in-memory cache without raising
    cache = CacheService("redis://127.0.0.1:6399/0", socket_timeout=0.1)
    assert cache.ping() is False

    backend_used = cache.set_json("org-1", "patient:p1", {"name": "Asha"}, ttl_seconds=60)
    assert backend_used == "memory_fallback"
    assert cache.get_json("org-1", "patient:p1") == {"name": "Asha"}
    # Tenant isolation on cache keys
    assert cache.get_json("org-2", "patient:p1") is None

    cache.set_json("org-1", "patient:p2", {"name": "Vikram"}, ttl_seconds=60)
    removed = cache.invalidate_prefix("org-1", "patient:")
    assert removed == 2
    assert cache.get_json("org-1", "patient:p1") is None

    scoped = CacheService.build_scoped_key("org-1", "labs", "panel a:1")
    assert scoped == "careconnect:org-1:labs:panel_a_1"
    telemetry = cache.telemetry_summary()
    assert telemetry["backend_mode"] == "memory_fallback"
    assert telemetry["writes"] == 2
    assert telemetry["hits"] == 1
    assert telemetry["misses"] == 2
    assert telemetry["hit_ratio"] == round(1 / 3, 4)


def test_task_queue_enqueue_retry_and_dead_letter() -> None:
    queue = TaskQueueService("redis://127.0.0.1:6399/0", socket_timeout=0.1)
    processed: list[str] = []
    attempts_seen = 0

    def flaky_handler(job: dict) -> str:
        nonlocal attempts_seen
        attempts_seen += 1
        if attempts_seen == 1:
            raise RuntimeError("Transient downstream timeout")
        processed.append(job["payload"]["target"])
        return "ok"

    queue.register_handler("reminder.send", flaky_handler)
    queue.enqueue(job_type="reminder.send", organization_id="org-1", payload={"target": "pat-1"}, max_retries=1)

    first = queue.process_next()
    assert first is not None and first["status"] == "requeued"
    assert first["job"]["next_retry_delay_seconds"] == 2.0
    assert TaskQueueService.compute_retry_backoff_seconds(10, base_seconds=2.0, max_seconds=30.0) == 30.0

    second = queue.process_next()
    assert second is not None and second["status"] == "completed"
    assert processed == ["pat-1"]

    # Unknown job type moves to dead-letter queue
    queue.enqueue(job_type="unknown.job", organization_id="org-1", payload={}, max_retries=0)
    dlq = queue.process_next()
    assert dlq is not None and dlq["status"] == "dead_letter"
    assert queue.dead_letter_count() == 1

    queue.enqueue(job_type="reminder.send", organization_id="org-1", payload={"target": "pat-2"})
    assert queue.pending_count() == 1
    drained = queue.drain_pending(max_jobs=10)
    assert len(drained) == 1 and drained[0]["status"] == "completed"
    health = queue.queue_health()
    assert health["pending_count"] == 0
    assert health["dead_letter_count"] == 1
    assert "reminder.send" in health["registered_handlers"]
