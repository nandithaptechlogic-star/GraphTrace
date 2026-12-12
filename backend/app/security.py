"""Security middleware: sliding-window rate limiting and HTTP security headers."""

from __future__ import annotations

from collections import defaultdict, deque
import threading
import time
from typing import Deque, Dict

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class RateLimitAndSecurityMiddleware(BaseHTTPMiddleware):
    """Applies per-IP rate limiting on /api routes and standard security headers."""

    def __init__(self, app, requests_per_minute: int = 60) -> None:
        super().__init__(app)
        self.requests_per_minute = max(5, requests_per_minute)
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path != "/api/health":
            client_ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            cutoff = now - 60.0
            with self._lock:
                bucket = self._hits[client_ip]
                while bucket and bucket[0] < cutoff:
                    bucket.popleft()
                if len(bucket) >= self.requests_per_minute:
                    return JSONResponse(
                        status_code=429,
                        content={
                            "error": "rate_limit_exceeded",
                            "detail": "Too many API requests. Retry after a short pause.",
                        },
                        headers={"Retry-After": "15"},
                    )
                bucket.append(now)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response
