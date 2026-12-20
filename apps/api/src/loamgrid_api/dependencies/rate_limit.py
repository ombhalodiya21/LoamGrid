# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections import deque

from fastapi import Request

from loamgrid_api.errors import AppError
from loamgrid_core.security import normalize_email


class SlidingWindowRateLimiter:
    """Thread-safe zero-Redis in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: float | None = None,
    ) -> int | None:
        """Record a request if under limit; return retry-after seconds if exceeded."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - float(window_seconds)

        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(oldest + float(window_seconds) - ts))
                return retry_after

            bucket.append(ts)
            return None

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets (for isolated test execution)."""
        with self._lock:
            self._buckets.clear()


_rate_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    """Reset the shared in-process rate limiter state."""
    _rate_limiter.reset()


def get_client_ip(request: Request) -> str:
    """Extract client IP address safely (prefers X-Forwarded-For first hop when present)."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        first_hop = forwarded_for.split(",", 1)[0].strip()
        if first_hop:
            return first_hop[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


def enforce_rate_limit(
    *,
    request: Request,
    scope: str,
    limit: int,
    window_seconds: int,
    email: str | None = None,
) -> None:
    """Enforce sliding-window rate limit keyed by client IP and optional email hash."""
    ip = get_client_ip(request)
    if email:
        email_digest = hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()[:16]
        key = f"{scope}:{ip}:{email_digest}"
    else:
        key = f"{scope}:{ip}"

    retry_after = _rate_limiter.check(key, limit=limit, window_seconds=window_seconds)
    if retry_after is not None:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many requests. Wait before trying again.",
            details={"retry_after_seconds": retry_after, "scope": scope},
            headers={"Retry-After": str(retry_after)},
        )
