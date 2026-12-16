"""Request correlation, security headers, and sliding-window rate limiting middleware."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from threading import Lock

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.core.logging import get_logger, request_id_ctx

logger = get_logger("middleware")


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by client identifier."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False, 0
            bucket.append(now)
            return True, self.max_requests - len(bucket)


class RequestContextMiddleware:
    """Pure ASGI middleware injecting request IDs, timing, security headers, and rate limits."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        rate_limiter: InMemoryRateLimiter | None = None,
        slow_request_ms: float = 500.0,
    ) -> None:
        self.app = app
        self.rate_limiter = rate_limiter
        self.slow_request_ms = slow_request_ms
        self.slow_requests_logged = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        req_id = headers.get("x-request-id") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()

        try:
            remaining = -1
            if self.rate_limiter is not None:
                client = scope.get("client")
                client_host = client[0] if client else "unknown"
                allowed, remaining = self.rate_limiter.allow(client_host)
                if not allowed:
                    response = JSONResponse(
                        status_code=429,
                        content={
                            "error": {
                                "code": "RATE_LIMIT_EXCEEDED",
                                "message": "Too many requests. Please slow down.",
                                "details": {},
                                "request_id": req_id,
                            }
                        },
                        headers={"X-Request-ID": req_id, "X-RateLimit-Remaining": "0"},
                    )
                    await response(scope, receive, send)
                    return

            path = scope.get("path", "")
            method = scope.get("method", "GET")

            async def send_with_headers(message: Message) -> None:
                if message["type"] == "http.response.start":
                    resp_headers = MutableHeaders(scope=message)
                    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
                    resp_headers["X-Request-ID"] = req_id
                    resp_headers["X-Process-Time-Ms"] = str(elapsed_ms)
                    resp_headers["X-Content-Type-Options"] = "nosniff"
                    resp_headers["X-Frame-Options"] = "DENY"
                    resp_headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                    resp_headers["Permissions-Policy"] = "geolocation=(), payment=(), usb=()"
                    resp_headers["X-Permitted-Cross-Domain-Policies"] = "none"
                    if elapsed_ms >= self.slow_request_ms:
                        self.slow_requests_logged += 1
                        logger.warning(
                            "Slow HTTP request detected method=%s path=%s elapsed_ms=%.2f threshold_ms=%.2f",
                            method,
                            path,
                            elapsed_ms,
                            self.slow_request_ms,
                        )
                    if path.startswith("/api/"):
                        resp_headers["Cache-Control"] = "no-store"
                    if remaining >= 0:
                        resp_headers["X-RateLimit-Remaining"] = str(remaining)
                await send(message)

            await self.app(scope, receive, send_with_headers)
        finally:
            request_id_ctx.reset(token)
