"""Zero-Trust IAP JWT verification, bounded sliding-window rate limiting, and X-Idempotency-Key store."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request, status
from google.auth import transport as google_transport

logger = logging.getLogger("world_sim.security")

IAP_CERTS_JWK_URL = "https://www.gstatic.com/iap/verify/public_key-jwk"
IAP_EXPECTED_ISSUER = "https://cloud.google.com/iap"
IAP_JWK_CACHE_TTL_SEC = 3600.0
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})
_WORLD_ID_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")


class _CachedJwkTransport(google_transport.Request):
    """Thread-safe TTL cache wrapping google.auth.transport.requests.Request for IAP JWK fetches."""

    def __init__(self, ttl_sec: float = IAP_JWK_CACHE_TTL_SEC) -> None:
        self._ttl_sec = ttl_sec
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, Any]] = {}
        self._inner: Any = None

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def __call__(
        self,
        url: str,
        method: str = "GET",
        body: Any = None,
        headers: Any = None,
        timeout: Any = None,
        **kwargs: Any,
    ) -> Any:
        now = time.monotonic()
        if method.upper() == "GET":
            with self._lock:
                entry = self._cache.get(url)
                if entry is not None and (now - entry[0]) < self._ttl_sec:
                    return entry[1]
        if self._inner is None:
            from google.auth.transport import requests as google_requests

            self._inner = google_requests.Request()
        resp = self._inner(url, method=method, body=body, headers=headers, timeout=timeout, **kwargs)
        if method.upper() == "GET" and getattr(resp, "status", None) == 200:
            with self._lock:
                self._cache[url] = (now, resp)
        return resp


_IAP_JWK_TRANSPORT = _CachedJwkTransport()


def is_local_dev_allowed(client_host: str | None = None) -> bool:
    """Fail-closed local dev guard: requires explicit ENV=local, no K_SERVICE, and loopback host."""
    if os.getenv("K_SERVICE", "").strip():
        return False
    if os.getenv("ENV", "").strip().lower() != "local":
        return False
    if client_host is not None and client_host not in _LOOPBACK_HOSTS:
        return False
    return True


def verify_iap_jwt(token: str, audience: str, transport: Any | None = None) -> str:
    """Cryptographically verify Google IAP ES256 JWT (`x-goog-iap-jwt-assertion`) including `iss` & `aud`."""
    from google.oauth2 import id_token

    if not audience or not audience.strip():
        raise ValueError("IAP_AUDIENCE must be configured")

    claims = id_token.verify_token(
        token,
        transport or _IAP_JWK_TRANSPORT,
        audience=audience,
        certs_url=IAP_CERTS_JWK_URL,
    )
    issuer = str(claims.get("iss") or "").strip()
    if issuer != IAP_EXPECTED_ISSUER:
        raise ValueError(f"Unexpected IAP JWT issuer: {issuer!r}")
    email = str(claims.get("email") or "").strip()
    if not email:
        raise ValueError("IAP JWT missing email claim")
    return email


def authenticate_headers(headers: Mapping[str, str], client_host: str | None = None) -> str:
    """Shared fail-closed Pattern 1B IAP authentication for both HTTP and WebSocket connections."""
    iap_jwt = (headers.get("x-goog-iap-jwt-assertion") or "").strip()
    audience = os.getenv("IAP_AUDIENCE", "").strip()

    if iap_jwt:
        if not audience:
            logger.error("IAP_AUDIENCE environment variable is not configured on server")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="IAP_AUDIENCE not configured on server",
            )
        try:
            return verify_iap_jwt(iap_jwt, audience)
        except ImportError as exc:
            logger.error("IAP JWT verification dependency error (%s): %s", type(exc).__name__, exc)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Server IAP verification dependency misconfigured",
            ) from exc
        except Exception as exc:
            logger.warning("IAP JWT verification failed (%s)", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired IAP assertion",
            ) from exc

    if is_local_dev_allowed(client_host):
        return (headers.get("x-local-dev-user") or "local-dev@localhost").strip() or "local-dev@localhost"

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing required x-goog-iap-jwt-assertion header (Pattern 1B IAP)",
    )


def resolve_authenticated_caller(request: Request) -> str:
    """FastAPI dependency enforcing Pattern 1B Direct Cloud Run IAP (`WAF-02`)."""
    client_host = request.client.host if request.client else None
    return authenticate_headers(request.headers, client_host=client_host)


def assert_director_authorized(caller_email: str) -> None:
    """Optional multi-player RBAC guard on Director endpoints (`DIRECTOR_ALLOWED_EMAILS`)."""
    raw = os.getenv("DIRECTOR_ALLOWED_EMAILS", "").strip()
    if not raw:
        return
    allowed = {entry.strip().lower() for entry in raw.split(",") if entry.strip()}
    if not allowed:
        return
    if caller_email.strip().lower() not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Director controls are restricted to authorized accounts (DIRECTOR_ALLOWED_EMAILS).",
        )


def validate_sandbox_world_id(raw_world_id: str | None) -> str | None:
    """Validate optional `?world_id=` / `X-World-Id` sandbox slug strictly (`SAIF-DMS`)."""
    if raw_world_id is None:
        return None
    cleaned = raw_world_id.strip().lower()
    if not cleaned or cleaned == "willowbrook-v1" or cleaned == "default":
        return None
    if not _WORLD_ID_SLUG_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid world_id slug (must match ^[a-z0-9][a-z0-9_-]{1,31}$).",
        )
    env_name = os.getenv("ENV", "").strip().lower()
    if env_name == "prod":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Isolated sandbox worlds are disabled in production.",
        )
    return cleaned


class SlidingWindowRateLimiter:
    """Bounded per-caller sliding-window rate limiter enforcing SAIF-DMS chat budgets."""

    def __init__(self, max_requests: int = 10, window_sec: float = 60.0, max_keys: int = 10_000) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self.max_keys = max_keys
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune_locked(self, cutoff: float) -> None:
        stale = [k for k, dq in self._hits.items() if not dq or dq[-1] <= cutoff]
        for k in stale:
            del self._hits[k]
        while len(self._hits) > self.max_keys:
            self._hits.popitem(last=False)

    def check_and_record(self, key: str, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_sec
        with self._lock:
            if len(self._hits) >= self.max_keys:
                self._prune_locked(cutoff)
            bucket = self._hits.get(key)
            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket
            else:
                self._hits.move_to_end(key)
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
    """Bounded TTL `X-Idempotency-Key` deduplication cache with per-key async flight locks."""

    def __init__(self, ttl_sec: float = 300.0, max_entries: int = 5_000) -> None:
        self.ttl_sec = ttl_sec
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, CachedIdempotentResponse] = OrderedDict()
        self._flight_locks: OrderedDict[str, asyncio.Lock] = OrderedDict()

    def _prune_locked(self, now: float) -> None:
        expired = [k for k, v in self._cache.items() if (now - v.stored_at) > self.ttl_sec]
        for k in expired:
            del self._cache[k]
        while len(self._cache) > self.max_entries:
            self._cache.popitem(last=False)
        while len(self._flight_locks) > self.max_entries:
            self._flight_locks.popitem(last=False)

    def lock_for(self, composite_key: str) -> asyncio.Lock:
        with self._lock:
            if len(self._flight_locks) >= self.max_entries:
                for k in list(self._flight_locks):
                    if len(self._flight_locks) < self.max_entries:
                        break
                    if not self._flight_locks[k].locked():
                        del self._flight_locks[k]
            lk = self._flight_locks.get(composite_key)
            if lk is None:
                lk = asyncio.Lock()
                self._flight_locks[composite_key] = lk
            else:
                self._flight_locks.move_to_end(composite_key)
            return lk

    def get(self, composite_key: str) -> CachedIdempotentResponse | None:
        now = time.monotonic()
        with self._lock:
            item = self._cache.get(composite_key)
            if item is None:
                return None
            if (now - item.stored_at) > self.ttl_sec:
                del self._cache[composite_key]
                return None
            self._cache.move_to_end(composite_key)
            return item

    def put(self, composite_key: str, status_code: int, payload: Any) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            self._cache[composite_key] = CachedIdempotentResponse(
                status_code=status_code,
                payload=payload,
                stored_at=now,
            )
