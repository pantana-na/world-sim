"""Zero-Trust IAP JWT verification, sliding-window rate limiting, and X-Idempotency-Key store."""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request, status


def is_local_dev_allowed() -> bool:
    """Local dev bypass is strictly forbidden whenever running on Cloud Run (K_SERVICE set)."""
    if os.getenv("K_SERVICE", "").strip():
        return False
    return os.getenv("ENV", "local").strip().lower() == "local"


def verify_iap_jwt(token: str, audience: str) -> str:
    """Cryptographically verify Google IAP JWT (`x-goog-iap-jwt-assertion`) and return caller email."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    claims = id_token.verify_token(
        token,
        google_requests.Request(),
        audience=audience,
        certs_url="https://www.gstatic.com/iap/verify/public_key",
    )
    email = str(claims.get("email") or "").strip()
    if not email:
        raise ValueError("IAP JWT missing email claim")
    return email


def resolve_authenticated_caller(request: Request) -> str:
    """Enforce Pattern 1B Direct Cloud Run IAP (`WAF-02`) with fail-closed local dev guard."""
    iap_jwt = request.headers.get("x-goog-iap-jwt-assertion", "").strip()
    audience = os.getenv("IAP_AUDIENCE", "").strip()

    if iap_jwt:
        if not audience:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="IAP_AUDIENCE not configured on server",
            )
        try:
            return verify_iap_jwt(iap_jwt, audience)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired IAP assertion",
            ) from exc

    if is_local_dev_allowed():
        return request.headers.get("x-local-dev-user", "local-dev@localhost").strip() or "local-dev@localhost"

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing required x-goog-iap-jwt-assertion header (Pattern 1B IAP)",
    )


class SlidingWindowRateLimiter:
    """Per-caller sliding-window rate limiter enforcing SAIF-DMS chat budgets."""

    def __init__(self, max_requests: int = 10, window_sec: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check_and_record(self, key: str, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_sec
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(ts)
            return True


@dataclass(frozen=True)
class CachedIdempotentResponse:
    status_code: int
    payload: Any
    stored_at: float


class IdempotencyStore:
    """TTL-bounded `X-Idempotency-Key` deduplication cache for mutating endpoints."""

    def __init__(self, ttl_sec: float = 300.0) -> None:
        self.ttl_sec = ttl_sec
        self._lock = threading.Lock()
        self._cache: dict[str, CachedIdempotentResponse] = {}

    def get(self, composite_key: str) -> CachedIdempotentResponse | None:
        now = time.monotonic()
        with self._lock:
            item = self._cache.get(composite_key)
            if item is None:
                return None
            if (now - item.stored_at) > self.ttl_sec:
                del self._cache[composite_key]
                return None
            return item

    def put(self, composite_key: str, status_code: int, payload: Any) -> None:
        now = time.monotonic()
        with self._lock:
            self._cache[composite_key] = CachedIdempotentResponse(
                status_code=status_code,
                payload=payload,
                stored_at=now,
            )
