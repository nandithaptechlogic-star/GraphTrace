"""Security middleware: sliding-window rate limiting and HTTP security headers."""

from __future__ import annotations

from collections import defaultdict, deque
import logging
import threading
import time
from typing import Deque, Dict

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_security_logger = logging.getLogger("cognivex.security")
_MAX_TRACKED_IPS = 1000
_CSP_REPORT_ONLY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "connect-src 'self' https://cognivex-explorer.onrender.com; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)


def _client_ip_from_request(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


class RateLimitAndSecurityMiddleware(BaseHTTPMiddleware):
    """Applies per-IP rate limiting on /api routes and standard security headers."""

    def __init__(self, app, requests_per_minute: int = 60, is_production: bool = False) -> None:
        super().__init__(app)
        self.requests_per_minute = max(5, requests_per_minute)
        self.is_production = is_production
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path != "/api/health":
            client_ip = _client_ip_from_request(request)
            now = time.monotonic()
            cutoff = now - 60.0
            with self._lock:
                if len(self._hits) > _MAX_TRACKED_IPS:
                    stale = [k for k, v in self._hits.items() if not v or v[-1] < cutoff]
                    for k in stale:
                        del self._hits[k]
                bucket = self._hits[client_ip]
                while bucket and bucket[0] < cutoff:
                    bucket.popleft()
                if len(bucket) >= self.requests_per_minute:
                    _security_logger.warning("rate_limit_exceeded ip=%s path=%s", client_ip, path)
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
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
        response.headers.setdefault("Content-Security-Policy-Report-Only", _CSP_REPORT_ONLY)
        if self.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response
