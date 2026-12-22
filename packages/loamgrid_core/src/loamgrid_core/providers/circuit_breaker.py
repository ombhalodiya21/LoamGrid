# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.models.infra import CircuitState, ProviderCircuit, ProviderRateWindow
from loamgrid_core.providers.errors import (
    ProviderCircuitOpenError,
    ProviderRateLimitError,
    sanitize_error_message,
)
from loamgrid_core.providers.policies import DEFAULT_PROVIDER_POLICIES, ProviderPolicy


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _dialect_name(db: Session) -> str:
    bind = db.get_bind()
    return bind.dialect.name if bind is not None else "postgresql"


def _resolve_policy(provider: str, policy: ProviderPolicy | None) -> ProviderPolicy:
    if policy is not None:
        return policy
    return DEFAULT_PROVIDER_POLICIES.get(provider, ProviderPolicy(provider=provider))


class PostgresCircuitBreaker:
    """Durable PostgreSQL-backed circuit breaker shared across API and ephemeral workers."""

    def __init__(self, *, now_fn: Callable[[], datetime] | None = None) -> None:
        self._now_fn = now_fn or (lambda: datetime.now(UTC))

    def _ensure_row(
        self,
        db: Session,
        provider: str,
        policy: ProviderPolicy,
        now: datetime,
    ) -> ProviderCircuit:
        row = db.execute(
            select(ProviderCircuit)
            .where(ProviderCircuit.provider == provider)
            .with_for_update()
        ).scalar_one_or_none()
        if row is not None:
            return row

        values = {
            "provider": provider,
            "state": CircuitState.CLOSED,
            "consecutive_failures": 0,
            "failure_threshold": policy.failure_threshold,
            "updated_at": now,
        }
        stmt: Any
        if _dialect_name(db) == "postgresql":
            stmt = pg_insert(ProviderCircuit).values(**values).on_conflict_do_nothing(
                index_elements=["provider"]
            )
        else:
            stmt = sqlite_insert(ProviderCircuit).values(**values).on_conflict_do_nothing(
                index_elements=["provider"]
            )
        db.execute(stmt)
        db.flush()

        row = db.execute(
            select(ProviderCircuit)
            .where(ProviderCircuit.provider == provider)
            .with_for_update()
        ).scalar_one()
        return row

    def before_request(
        self,
        db: Session,
        provider: str,
        *,
        policy: ProviderPolicy | None = None,
        commit: bool = True,
    ) -> ProviderCircuit:
        """Check circuit state; transition expired open circuits to half_open or raise."""
        resolved = _resolve_policy(provider, policy)
        now = self._now_fn()
        row = self._ensure_row(db, provider, resolved, now)

        if row.state == CircuitState.OPEN:
            cooldown_until = _as_utc(row.cooldown_until)
            if cooldown_until is not None and now < cooldown_until:
                retry_after = max(1, int((cooldown_until - now).total_seconds()))
                if commit:
                    db.commit()
                raise ProviderCircuitOpenError(
                    provider=provider,
                    error_code="circuit_open",
                    message=(
                        f"Circuit breaker for provider {provider!r} is open; "
                        f"retry after {retry_after}s."
                    ),
                    retry_after_seconds=retry_after,
                )

            row.state = CircuitState.HALF_OPEN
            row.updated_at = now
            db.flush()
            if commit:
                db.commit()
            return row

        if commit:
            db.commit()
        return row

    def record_success(
        self,
        db: Session,
        provider: str,
        *,
        policy: ProviderPolicy | None = None,
        commit: bool = True,
    ) -> ProviderCircuit:
        """Reset failure count and close the circuit after a successful upstream call."""
        resolved = _resolve_policy(provider, policy)
        now = self._now_fn()
        row = self._ensure_row(db, provider, resolved, now)
        row.state = CircuitState.CLOSED
        row.consecutive_failures = 0
        row.opened_at = None
        row.cooldown_until = None
        row.last_success_at = now
        row.last_error_code = None
        row.last_error_message = None
        row.updated_at = now
        db.flush()
        if commit:
            db.commit()
        return row

    def record_failure(
        self,
        db: Session,
        provider: str,
        *,
        error_code: str,
        error_message: str,
        policy: ProviderPolicy | None = None,
        commit: bool = True,
    ) -> ProviderCircuit:
        """Increment failure count and open the circuit when threshold or half-open probe fails."""
        resolved = _resolve_policy(provider, policy)
        now = self._now_fn()
        row = self._ensure_row(db, provider, resolved, now)

        was_half_open = row.state == CircuitState.HALF_OPEN
        row.consecutive_failures += 1
        row.last_failure_at = now
        row.last_error_code = error_code[:64]
        row.last_error_message = sanitize_error_message(error_message, max_len=255)
        row.updated_at = now

        threshold = max(1, resolved.failure_threshold)
        row.failure_threshold = threshold
        if was_half_open or row.consecutive_failures >= threshold:
            row.state = CircuitState.OPEN
            row.opened_at = now
            row.cooldown_until = now + timedelta(seconds=resolved.cooldown_seconds)

        db.flush()
        if commit:
            db.commit()
        return row


class PostgresRateLimiter:
    """Atomic per-minute request limiter stored in PostgreSQL provider_rate_windows."""

    def __init__(self, *, now_fn: Callable[[], datetime] | None = None) -> None:
        self._now_fn = now_fn or (lambda: datetime.now(UTC))

    def acquire_rate_slot(
        self,
        db: Session,
        provider: str,
        max_calls_per_minute: int,
        *,
        commit: bool = True,
    ) -> int:
        """Atomically increment the current minute bucket if under max_calls_per_minute."""
        now = self._now_fn()
        retry_after = max(1, 60 - now.second)
        if max_calls_per_minute <= 0:
            raise ProviderRateLimitError(
                provider=provider,
                error_code="rate_limited",
                message=f"Rate limit (0/min) configured for provider {provider!r}.",
                retry_after_seconds=retry_after,
            )

        window_start = now.replace(second=0, microsecond=0)
        values = {
            "id": uuid.uuid4(),
            "provider": provider,
            "window_start": window_start,
            "request_count": 1,
            "updated_at": now,
        }

        insert_fn: Any = (
            pg_insert(ProviderRateWindow)
            if _dialect_name(db) == "postgresql"
            else sqlite_insert(ProviderRateWindow)
        )

        stmt = (
            insert_fn.values(**values)
            .on_conflict_do_update(
                index_elements=["provider", "window_start"],
                set_={
                    "request_count": ProviderRateWindow.request_count + 1,
                    "updated_at": now,
                },
                where=(ProviderRateWindow.request_count < max_calls_per_minute),
            )
            .returning(ProviderRateWindow.request_count)
        )

        new_count = db.execute(stmt).scalar_one_or_none()
        if new_count is None:
            if commit:
                db.commit()
            raise ProviderRateLimitError(
                provider=provider,
                error_code="rate_limited",
                message=(
                    f"Fair-use rate limit ({max_calls_per_minute}/min) exceeded "
                    f"for provider {provider!r}."
                ),
                retry_after_seconds=retry_after,
            )

        if commit:
            db.commit()
        return int(new_count)
