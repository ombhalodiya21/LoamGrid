# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re

_URL_CREDENTIALS_RE = re.compile(r"(https?://)[^@\s/]+@", re.IGNORECASE)
_URL_QUERY_RE = re.compile(r"(https?://[^\s?]+)\?[^\s\"'<>)\]]+", re.IGNORECASE)
_RELATIVE_QUERY_RE = re.compile(r"([A-Za-z0-9_./~-]+)\?[^\s\"'<>)\]]+")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE)
_SECRET_PARAM_RE = re.compile(
    r"\b(api[_-]?key|token|secret|password|auth|sig|se|skoid|sktid|skt|ske|sks|skv|sr|sp|sv|st|X-Amz-Signature|X-Amz-Credential|X-Amz-Security-Token)\s*[:=]\s*[^\s,;\"'&]+",
    re.IGNORECASE,
)


def sanitize_provider_error(exc_or_msg: str | BaseException, max_len: int = 240) -> str:
    """Strip query strings, credentials, and newlines, then truncate safely to <= max_len."""
    if isinstance(exc_or_msg, BaseException):
        raw = str(exc_or_msg).strip() or type(exc_or_msg).__name__
    else:
        raw = str(exc_or_msg)

    cleaned = _URL_CREDENTIALS_RE.sub(r"\1", raw)
    cleaned = _URL_QUERY_RE.sub(r"\1", cleaned)
    cleaned = _RELATIVE_QUERY_RE.sub(r"\1", cleaned)
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    cleaned = _SECRET_PARAM_RE.sub(r"\1=[REDACTED]", cleaned)
    cleaned = " ".join(cleaned.split())
    if max_len <= 0:
        return ""
    if len(cleaned) > max_len:
        if max_len <= 3:
            return cleaned[:max_len]
        return cleaned[: max_len - 3] + "..."
    return cleaned


def sanitize_error_message(message: str, *, max_len: int = 240) -> str:
    """Backward-compatible alias for sanitize_provider_error."""
    return sanitize_provider_error(message, max_len=max_len)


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
        sanitized = sanitize_provider_error(message, max_len=240)
        super().__init__(sanitized)
        self.provider = provider
        self.error_code = error_code
        self.message = sanitized
        self.retry_after_seconds = retry_after_seconds


class ProviderCircuitOpenError(ProviderUnavailableError):
    """Raised immediately when a provider circuit breaker is open or probing in half_open."""


class ProviderRateLimitError(ProviderUnavailableError):
    """Raised when the local fair-use per-minute rate limit bucket is exhausted."""
