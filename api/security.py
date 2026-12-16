"""Request-level protections: client IP, rate limits, origin check, headers,
error hygiene."""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

import config

log = logging.getLogger("security")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str:
    """Caddy is the only way in (ports are bound to 127.0.0.1) and it replaces
    X-Forwarded-For with the real peer address, so the last entry is the
    client. Without the header (direct local access) the socket peer is used."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def hmac_hex(*parts: str, n: int = 64) -> str:
    msg = "\x1f".join(parts).encode()
    return hmac.new(config.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:n]


def ip_hash(ip: str) -> str:
    """Pseudonymous, rotates daily: quotas work per day, but an IP can't be
    followed across days or recovered from the database."""
    day = datetime.now(timezone.utc).date().isoformat()
    return hmac_hex("ip", day, ip, n=24)


def sha256(s: str | bytes) -> bytes:
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).digest()


class RateLimiter:
    """Sliding-window counters in memory. The API runs as a single process,
    so this is exact; counters reset on restart (acceptable: quotas that must
    survive restarts live in Postgres)."""

    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = {}
        self.last_sweep = time.monotonic()

    def hit(self, key: str, limit: int, window_s: float) -> bool:
        now = time.monotonic()
        if now - self.last_sweep > 300:
            self._sweep(now)
        q = self.hits.setdefault(key, deque())
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True

    def _sweep(self, now: float) -> None:
        self.last_sweep = now
        for k in [k for k, q in self.hits.items() if not q or q[-1] < now - 3600]:
            del self.hits[k]


limiter = RateLimiter()


def limit(request: Request, bucket: str, limit_n: int, window_s: float, key: str | None = None) -> None:
    k = f"{bucket}:{key if key is not None else client_ip(request)}"
    if not limiter.hit(k, limit_n, window_s):
        raise HTTPException(429, "Too many requests. Please wait a bit and try again.",
                            headers={"Retry-After": str(int(window_s))})


class SecurityMiddleware(BaseHTTPMiddleware):
    """Per-IP request budget, same-origin enforcement for state-changing
    requests, no-store caching, request ids, and errors without internals."""

    async def dispatch(self, request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        request.state.rid = rid
        t0 = time.monotonic()
        path = request.url.path
        try:
            if path != "/api/health":
                if not limiter.hit(f"all:{client_ip(request)}", config.RATE_GENERAL_PER_MIN, 60):
                    return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429,
                                        headers={"Retry-After": "60"})
            if request.method in UNSAFE:
                origin = request.headers.get("origin")
                # Browsers always send Origin on POST/PUT/DELETE from fetch().
                # Missing or foreign origin → refuse (CSRF defence layer 1).
                if origin is None or origin.rstrip("/") not in config.ALLOWED_ORIGINS:
                    return JSONResponse({"detail": "Cross-origin request refused."}, status_code=403)
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error rid=%s %s %s", rid, request.method, path)
            response = JSONResponse({"detail": "Something went wrong on our side.", "request_id": rid},
                                    status_code=500)
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Request-Id"] = rid
        # Access log without query strings (they can carry OAuth codes).
        log.info("%s %s %s %.0fms rid=%s", request.method, path, response.status_code,
                 (time.monotonic() - t0) * 1000, rid)
        return response
