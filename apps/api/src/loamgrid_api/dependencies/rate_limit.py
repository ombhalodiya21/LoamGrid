# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import ipaddress
import math
import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import Request

from loamgrid_api.errors import AppError
from loamgrid_core.config import Settings
from loamgrid_core.security import normalize_email

_DEFAULT_MAX_KEYS = 10_000


@dataclass(slots=True)
class _RateBucket:
    timestamps: deque[float]
    window_seconds: int


class SlidingWindowRateLimiter:
    """Thread-safe bounded-memory in-memory sliding-window rate limiter."""

    def __init__(self, *, max_keys: int = _DEFAULT_MAX_KEYS) -> None:
        if max_keys < 1:
            raise ValueError("max_keys must be at least 1.")
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._buckets: dict[str, _RateBucket] = {}

    def _prune_expired_locked(self, now: float) -> None:
        expired_keys = [
            k
            for k, entry in self._buckets.items()
            if not entry.timestamps or entry.timestamps[-1] <= now - float(entry.window_seconds)
        ]
        for k in expired_keys:
            self._buckets.pop(k, None)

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
            entry = self._buckets.get(key)
            if entry is None:
                if len(self._buckets) >= self._max_keys:
                    self._prune_expired_locked(ts)
                while len(self._buckets) >= self._max_keys:
                    oldest_key = next(iter(self._buckets))
                    self._buckets.pop(oldest_key, None)
                entry = _RateBucket(timestamps=deque(), window_seconds=window_seconds)
                self._buckets[key] = entry
            else:
                # Refresh insertion order for bounded LRU eviction.
                self._buckets.pop(key)
                self._buckets[key] = entry
                entry.window_seconds = window_seconds

            bucket = entry.timestamps
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(oldest + float(window_seconds) - ts))
                return retry_after

            bucket.append(ts)
            return None

    def bucket_count(self) -> int:
        """Return current number of tracked buckets (useful for tests/diagnostics)."""
        with self._lock:
            return len(self._buckets)

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets (for isolated test execution)."""
        with self._lock:
            self._buckets.clear()


_rate_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    """Reset the shared in-process rate limiter state."""
    _rate_limiter.reset()


def _parse_valid_ip(raw_ip: str | None) -> str | None:
    if not raw_ip:
        return None
    candidate = raw_ip.strip()
    if not candidate:
        return None
    try:
        parsed = ipaddress.ip_address(candidate)
    except ValueError:
        return None
    return str(parsed)[:64]


def _resolve_settings(request: Request, settings: Settings | None) -> Settings | None:
    if settings is not None:
        return settings
    app_ref = getattr(request, "app", None)
    state_ref = getattr(app_ref, "state", None)
    resolved = getattr(state_ref, "settings", None)
    return resolved if isinstance(resolved, Settings) else None


def get_client_ip(request: Request, settings: Settings | None = None) -> str:
    """Extract client IP safely, trusting proxy headers only when TRUST_PROXY_HEADERS=True."""
    resolved_settings = _resolve_settings(request, settings)
    if resolved_settings is not None and resolved_settings.TRUST_PROXY_HEADERS:
        cf_ip = _parse_valid_ip(request.headers.get("CF-Connecting-IP"))
        if cf_ip is not None:
            return cf_ip

        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            first_hop = _parse_valid_ip(forwarded_for.split(",", 1)[0])
            if first_hop is not None:
                return first_hop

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
    settings: Settings | None = None,
) -> None:
    """Enforce sliding-window rate limit keyed by client IP and optional email hash."""
    ip = get_client_ip(request, settings=settings)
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


def allow_mqtt_log_write(
    *,
    scope: str,
    client_ip: str | None,
    limit: int = 10,
    window_seconds: int = 60,
) -> bool:
    """Return True if an unauthenticated/rate-limited MQTT log insert is within per-IP cap."""
    ip_key = (client_ip or "unknown").strip()[:64] or "unknown"
    return _rate_limiter.check(f"{scope}:{ip_key}", limit=limit, window_seconds=window_seconds) is None
