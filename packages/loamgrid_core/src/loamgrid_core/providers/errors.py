# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re

_URL_CREDENTIALS_RE = re.compile(r"(https?://)[^@\s/]+@", re.IGNORECASE)
_URL_QUERY_RE = re.compile(r"(https?://[^\s?]+)\?[^\s]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE)
_SECRET_PARAM_RE = re.compile(
    r"\b(api[_-]?key|token|secret|password|auth)\s*[:=]\s*[^\s,;]+",
    re.IGNORECASE,
)


def sanitize_error_message(message: str, *, max_len: int = 255) -> str:
    """Strip URL query strings, credentials, and tokens from persisted error messages."""
    cleaned = _URL_CREDENTIALS_RE.sub(r"\1", message)
    cleaned = _URL_QUERY_RE.sub(r"\1", cleaned)
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    cleaned = _SECRET_PARAM_RE.sub(r"\1=[REDACTED]", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


class ProviderError(RuntimeError):
    """Base error for external provider client operations."""


class ProviderUnavailableError(ProviderError):
    """Raised when an upstream provider fails or is unreachable with no usable cache fallback."""

    def __init__(
        self,
        *,
        provider: str,
        error_code: str,
        message: str,
        retry_after_seconds: int | None = None,
    ) -> None:
        sanitized = sanitize_error_message(message)
        super().__init__(sanitized)
        self.provider = provider
        self.error_code = error_code
        self.message = sanitized
        self.retry_after_seconds = retry_after_seconds


class ProviderCircuitOpenError(ProviderUnavailableError):
    """Raised immediately when a provider circuit breaker is open during cooldown."""


class ProviderRateLimitError(ProviderUnavailableError):
    """Raised when the local fair-use per-minute rate limit bucket is exhausted."""
