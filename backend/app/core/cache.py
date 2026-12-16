"""Redis-backed caching layer with tenant prefixing, invalidation, and graceful failure handling."""

from __future__ import annotations

import json
import time
from threading import Lock
from typing import Any

import redis

from backend.app.core.logging import get_logger

logger = get_logger("cache")


class CacheService:
    """Tenant-scoped JSON cache supporting Redis primary and in-memory fallback."""

    def __init__(self, redis_url: str | None = None, *, socket_timeout: float = 1.5) -> None:
        self.redis_url = redis_url
        self._client: redis.Redis | None = None
        self._memory_store: dict[str, tuple[str, float | None]] = {}
        self._lock = Lock()
        self._hits = 0
        self._misses = 0
        self._writes = 0
        if redis_url and redis_url.startswith("redis://"):
            try:
                self._client = redis.Redis.from_url(
                    redis_url,
                    decode_responses=True,
                    socket_timeout=socket_timeout,
                    socket_connect_timeout=socket_timeout,
                )
            except Exception as exc:
                logger.warning("Redis client initialization failed; using fallback: %s", exc)
                self._client = None

    @staticmethod
    def tenant_key(organization_id: str, key: str) -> str:
        return f"careconnect:{organization_id}:{key}"

    @classmethod
    def build_scoped_key(cls, organization_id: str, namespace: str, *parts: str) -> str:
        """Build a normalized, tenant-scoped composite cache key."""
        clean_parts = [
            str(part).strip().replace(":", "_").replace(" ", "_")
            for part in (namespace, *parts)
            if str(part).strip()
        ]
        return cls.tenant_key(organization_id, ":".join(clean_parts) if clean_parts else "default")

    def ping(self) -> bool:
        if self._client is None:
            return False
        try:
            return bool(self._client.ping())
        except Exception:
            return False

    def set_json(self, organization_id: str, key: str, value: Any, *, ttl_seconds: int = 300) -> str:
        namespaced = self.tenant_key(organization_id, key)
        serialized = json.dumps(value, default=str)
        with self._lock:
            self._writes += 1
        if self._client is not None:
            try:
                self._client.setex(namespaced, ttl_seconds, serialized)
                return "redis"
            except Exception as exc:
                logger.warning("Redis setex failed; degrading to in-memory cache: %s", exc)
        expires_at = time.monotonic() + ttl_seconds if ttl_seconds > 0 else None
        with self._lock:
            self._memory_store[namespaced] = (serialized, expires_at)
        return "memory_fallback"

    def get_json(self, organization_id: str, key: str) -> Any | None:
        namespaced = self.tenant_key(organization_id, key)
        if self._client is not None:
            try:
                raw = self._client.get(namespaced)
                if raw is not None:
                    with self._lock:
                        self._hits += 1
                    return json.loads(raw)
            except Exception as exc:
                logger.warning("Redis get failed; checking in-memory fallback: %s", exc)
        with self._lock:
            entry = self._memory_store.get(namespaced)
            if entry is None:
                self._misses += 1
                return None
            raw_val, exp = entry
            if exp is not None and time.monotonic() > exp:
                del self._memory_store[namespaced]
                self._misses += 1
                return None
            self._hits += 1
            return json.loads(raw_val)

    def invalidate(self, organization_id: str, key: str) -> None:
        namespaced = self.tenant_key(organization_id, key)
        if self._client is not None:
            try:
                self._client.delete(namespaced)
            except Exception as exc:
                logger.warning("Redis delete failed: %s", exc)
        with self._lock:
            self._memory_store.pop(namespaced, None)

    def invalidate_prefix(self, organization_id: str, prefix: str) -> int:
        full_prefix = self.tenant_key(organization_id, prefix)
        removed = 0
        if self._client is not None:
            try:
                keys = list(self._client.scan_iter(match=f"{full_prefix}*"))
                if keys:
                    removed += int(self._client.delete(*keys))
            except Exception as exc:
                logger.warning("Redis prefix invalidation failed: %s", exc)
        with self._lock:
            mem_keys = [k for k in self._memory_store if k.startswith(full_prefix)]
            for k in mem_keys:
                del self._memory_store[k]
                removed += 1
        return removed

    def telemetry_summary(self) -> dict[str, Any]:
        """Return cache hit/miss telemetry and active backend mode."""
        redis_ok = self.ping()
        with self._lock:
            total_reads = self._hits + self._misses
            hit_ratio = round(self._hits / total_reads, 4) if total_reads else 0.0
            return {
                "backend_mode": "redis" if redis_ok else "memory_fallback",
                "redis_connected": redis_ok,
                "hits": self._hits,
                "misses": self._misses,
                "writes": self._writes,
                "hit_ratio": hit_ratio,
                "memory_entries": len(self._memory_store),
            }
