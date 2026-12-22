# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypeVar

import httpx
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.models.infra import CircuitState
from loamgrid_core.providers.cache_service import ProviderCacheService
from loamgrid_core.providers.circuit_breaker import (
    PostgresCircuitBreaker,
    PostgresRateLimiter,
)
from loamgrid_core.providers.errors import (
    ProviderCircuitOpenError,
    ProviderRateLimitError,
    ProviderUnavailableError,
    sanitize_provider_error,
)
from loamgrid_core.providers.policies import ProviderPolicy

RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class ProviderFetchResult:
    """Result envelope returned by BaseProviderClient.fetch_json."""

    data: dict[str, Any]
    from_cache: bool
    is_stale: bool
    fetched_at: datetime
    status_code: int
    degraded_reason: str | None = None
    cache_key: str = ""


def _parse_retry_after_seconds(header_val: str | None, *, max_backoff_s: float) -> float | None:
    if not header_val:
        return None
    stripped = header_val.strip()
    try:
        parsed = float(stripped)
    except ValueError:
        return None
    if parsed < 0:
        return 0.0
    return min(parsed, max_backoff_s)


class BaseProviderClient:
    """Resilient httpx client with cache, DB circuit breaker, rate window, and jittered retries."""

    def __init__(
        self,
        policy: ProviderPolicy,
        *,
        app_version: str = "0.2.0",
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        rng_fn: Callable[[], float] | None = None,
        now_fn: Callable[[], datetime] | None = None,
        circuit_breaker: PostgresCircuitBreaker | None = None,
        rate_limiter: PostgresRateLimiter | None = None,
        cache_service: ProviderCacheService | None = None,
    ) -> None:
        self.policy = policy
        self.app_version = app_version
        self._sleep_fn = sleep_fn or time.sleep
        self._rng_fn = rng_fn or random.random
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._circuit_breaker = circuit_breaker or PostgresCircuitBreaker(now_fn=self._now_fn)
        self._rate_limiter = rate_limiter or PostgresRateLimiter(now_fn=self._now_fn)
        self._cache_service = cache_service or ProviderCacheService(now_fn=self._now_fn)

        timeout = httpx.Timeout(
            connect=policy.connect_timeout_s,
            read=policy.read_timeout_s,
            write=policy.write_timeout_s,
            pool=policy.pool_timeout_s,
        )
        headers = {
            "User-Agent": f"LoamGrid/{app_version} (+https://github.com/ombhalodiya21/LoamGrid)",
            "Accept": "application/json",
        }
        self._client = httpx.Client(
            timeout=timeout,
            headers=headers,
            transport=transport,
        )

    def close(self) -> None:
        """Close the underlying httpx client pool."""
        self._client.close()

    def __enter__(self) -> BaseProviderClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _run_db_tx(
        self,
        db_target: Session | sessionmaker[Session],
        fn: Callable[[Session], _T],
    ) -> _T:
        """Execute a short DB unit of work and commit/release before any network I/O or sleep."""
        if isinstance(db_target, Session):
            try:
                result = fn(db_target)
                if db_target.in_transaction():
                    db_target.commit()
                return result
            except Exception:
                if db_target.in_transaction():
                    db_target.rollback()
                raise

        with db_target() as session:
            try:
                result = fn(session)
                if session.in_transaction():
                    session.commit()
                return result
            except Exception:
                if session.in_transaction():
                    session.rollback()
                raise

    def _record_failure_tx(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        def _op(session: Session) -> None:
            self._circuit_breaker.record_failure(
                session,
                self.policy.provider,
                error_code=error_code,
                error_message=error_message,
                policy=self.policy,
                commit=True,
            )

        self._run_db_tx(db_target, _op)

    def _record_success_tx(
        self,
        db_target: Session | sessionmaker[Session],
    ) -> None:
        def _op(session: Session) -> None:
            self._circuit_breaker.record_success(
                session,
                self.policy.provider,
                policy=self.policy,
                commit=True,
            )

        self._run_db_tx(db_target, _op)

    def _persist_success_tx(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        cache_key: str,
        payload: dict[str, Any],
        status_code: int,
        ttl_seconds: int,
        method: str,
        fetched_at: datetime,
    ) -> None:
        def _op(session: Session) -> None:
            self._cache_service.set_cached(
                session,
                cache_key=cache_key,
                provider=self.policy.provider,
                payload=payload,
                status_code=status_code,
                ttl_seconds=ttl_seconds,
                metadata_json={"method": method.upper()},
                now=fetched_at,
                commit=False,
            )
            self._circuit_breaker.record_success(
                session,
                self.policy.provider,
                policy=self.policy,
                commit=True,
            )

        self._run_db_tx(db_target, _op)

    def _release_half_open_tx(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        cooldown_seconds: int,
    ) -> None:
        def _op(session: Session) -> None:
            self._circuit_breaker.release_half_open_probe(
                session,
                self.policy.provider,
                cooldown_seconds=cooldown_seconds,
                commit=True,
            )

        self._run_db_tx(db_target, _op)

    def _compute_retry_delay(
        self,
        attempt: int,
        retry_after_header: str | None = None,
    ) -> float:
        retry_after = _parse_retry_after_seconds(
            retry_after_header,
            max_backoff_s=self.policy.max_backoff_s,
        )
        jitter = max(0.0, min(1.0, float(self._rng_fn())))
        if retry_after is not None:
            # Honor Retry-After with small additive jitter capped by max_backoff_s.
            return min(self.policy.max_backoff_s, retry_after + jitter * min(0.5, retry_after))
        cap = float(min(self.policy.max_backoff_s, self.policy.base_backoff_s * (2**attempt)))
        return float(max(0.0, jitter * cap))

    def _try_stale_fallback(
        self,
        db_target: Session | sessionmaker[Session],
        cache_key: str,
        reason: str,
        exc: ProviderUnavailableError,
        now: datetime,
    ) -> ProviderFetchResult:
        if self.policy.allow_stale_on_error:
            stale = self._run_db_tx(
                db_target,
                lambda s: self._cache_service.get_cached(
                    s,
                    cache_key,
                    allow_stale=True,
                    now=now,
                ),
            )
            if stale.hit and stale.payload is not None:
                return ProviderFetchResult(
                    data=stale.payload,
                    from_cache=True,
                    is_stale=True,
                    fetched_at=stale.fetched_at or now,
                    status_code=200,
                    degraded_reason=reason,
                    cache_key=cache_key,
                )
        raise exc

    def fetch_json(
        self,
        db: Session | sessionmaker[Session] | None = None,
        *,
        session_factory: sessionmaker[Session] | None = None,
        cache_key: str,
        method: str = "GET",
        url: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        force_refresh: bool = False,
    ) -> ProviderFetchResult:
        """Fetch JSON with short DB transactions released before any httpx I/O or sleep."""
        db_target = session_factory if session_factory is not None else db
        if db_target is None:
            raise ValueError("Either db Session or session_factory must be provided.")

        now = self._now_fn()
        if not force_refresh:
            cached = self._run_db_tx(
                db_target,
                lambda s: self._cache_service.get_cached(s, cache_key, allow_stale=False, now=now),
            )
            if cached.hit and cached.payload is not None:
                return ProviderFetchResult(
                    data=cached.payload,
                    from_cache=True,
                    is_stale=False,
                    fetched_at=cached.fetched_at or now,
                    status_code=200,
                    cache_key=cache_key,
                )

        try:
            circuit_row = self._run_db_tx(
                db_target,
                lambda s: self._circuit_breaker.before_request(
                    s,
                    self.policy.provider,
                    policy=self.policy,
                    commit=True,
                ),
            )
        except ProviderCircuitOpenError as exc:
            return self._try_stale_fallback(db_target, cache_key, "circuit_open", exc, now)

        holding_half_open_probe = circuit_row.state == CircuitState.HALF_OPEN
        resolved_ttl = ttl_seconds if ttl_seconds is not None else self.policy.default_ttl_seconds
        last_error_code = "provider_error"
        last_error_message = sanitize_provider_error(
            f"Upstream provider {self.policy.provider!r} failed."
        )
        last_retry_after: int | None = None

        for attempt in range(self.policy.max_retries + 1):
            try:
                self._run_db_tx(
                    db_target,
                    lambda s: self._rate_limiter.acquire_rate_slot(
                        s,
                        self.policy.provider,
                        self.policy.max_calls_per_minute,
                        commit=True,
                    ),
                )
            except ProviderRateLimitError as exc:
                if holding_half_open_probe and attempt == 0:
                    self._release_half_open_tx(
                        db_target,
                        cooldown_seconds=min(
                            self.policy.cooldown_seconds,
                            exc.retry_after_seconds or 15,
                        ),
                    )
                return self._try_stale_fallback(db_target, cache_key, "rate_limited", exc, now)

            try:
                response = self._client.request(
                    method=method.upper(),
                    url=url,
                    params=params,
                    json=json_body,
                )
            except httpx.TimeoutException as exc:
                last_error_code = "timeout"
                last_error_message = sanitize_provider_error(
                    f"{type(exc).__name__}: request to {self.policy.provider} timed out."
                )
                if attempt < self.policy.max_retries:
                    self._sleep_fn(self._compute_retry_delay(attempt))
                    continue
                self._record_failure_tx(
                    db_target,
                    error_code=last_error_code,
                    error_message=last_error_message,
                )
                err = ProviderUnavailableError(
                    provider=self.policy.provider,
                    error_code=last_error_code,
                    message=last_error_message,
                )
                return self._try_stale_fallback(db_target, cache_key, last_error_code, err, now)
            except httpx.TransportError as exc:
                last_error_code = "transport_error"
                last_error_message = sanitize_provider_error(
                    f"{type(exc).__name__}: transport failure contacting {self.policy.provider}."
                )
                if attempt < self.policy.max_retries:
                    self._sleep_fn(self._compute_retry_delay(attempt))
                    continue
                self._record_failure_tx(
                    db_target,
                    error_code=last_error_code,
                    error_message=last_error_message,
                )
                err = ProviderUnavailableError(
                    provider=self.policy.provider,
                    error_code=last_error_code,
                    message=last_error_message,
                )
                return self._try_stale_fallback(db_target, cache_key, last_error_code, err, now)

            if 200 <= response.status_code < 300:
                try:
                    parsed = response.json()
                except ValueError:
                    last_error_code = "invalid_json"
                    last_error_message = sanitize_provider_error(
                        f"Provider {self.policy.provider} returned invalid JSON."
                    )
                    self._record_failure_tx(
                        db_target,
                        error_code=last_error_code,
                        error_message=last_error_message,
                    )
                    err = ProviderUnavailableError(
                        provider=self.policy.provider,
                        error_code=last_error_code,
                        message=last_error_message,
                    )
                    return self._try_stale_fallback(db_target, cache_key, last_error_code, err, now)

                if not isinstance(parsed, dict):
                    parsed = {"items": parsed}

                fetched_at = self._now_fn()
                self._persist_success_tx(
                    db_target,
                    cache_key=cache_key,
                    payload=parsed,
                    status_code=response.status_code,
                    ttl_seconds=resolved_ttl,
                    method=method,
                    fetched_at=fetched_at,
                )
                return ProviderFetchResult(
                    data=parsed,
                    from_cache=False,
                    is_stale=False,
                    fetched_at=fetched_at,
                    status_code=response.status_code,
                    cache_key=cache_key,
                )

            retry_after_hdr = response.headers.get("Retry-After")
            parsed_ra = _parse_retry_after_seconds(
                retry_after_hdr,
                max_backoff_s=self.policy.max_backoff_s,
            )
            last_retry_after = int(parsed_ra) if parsed_ra is not None else None
            last_error_code = f"http_{response.status_code}"
            last_error_message = sanitize_provider_error(
                f"Provider {self.policy.provider} returned HTTP {response.status_code}: "
                f"{response.text[:300]}",
                max_len=240,
            )

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < self.policy.max_retries:
                self._sleep_fn(self._compute_retry_delay(attempt, retry_after_hdr))
                continue

            if response.status_code == 429 or response.status_code >= 500:
                self._record_failure_tx(
                    db_target,
                    error_code=last_error_code,
                    error_message=last_error_message,
                )
            elif holding_half_open_probe:
                self._record_success_tx(db_target)
            err = ProviderUnavailableError(
                provider=self.policy.provider,
                error_code=last_error_code,
                message=last_error_message,
                retry_after_seconds=last_retry_after,
            )
            return self._try_stale_fallback(db_target, cache_key, last_error_code, err, now)

        # Unreachable fallback guard
        err = ProviderUnavailableError(
            provider=self.policy.provider,
            error_code=last_error_code,
            message=last_error_message,
            retry_after_seconds=last_retry_after,
        )
        return self._try_stale_fallback(db_target, cache_key, last_error_code, err, now)
