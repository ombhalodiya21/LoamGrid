# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.models.infra import ProviderCache


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _dialect_name(db: Session) -> str:
    bind = db.get_bind()
    return bind.dialect.name if bind is not None else "postgresql"


@dataclass(frozen=True, slots=True)
class CacheLookupResult:
    """Typed result of looking up a deterministic cache key in provider_cache."""

    hit: bool
    is_stale: bool
    payload: dict[str, Any] | None = None
    object_key: str | None = None
    fetched_at: datetime | None = None
    expires_at: datetime | None = None
    metadata_json: dict[str, Any] = field(default_factory=dict)


class ProviderCacheService:
    """Read/write service over PostgreSQL provider_cache with stale-while-error support."""

    def __init__(self, *, now_fn: Callable[[], datetime] | None = None) -> None:
        self._now_fn = now_fn or (lambda: datetime.now(UTC))

    def get_cached(
        self,
        db: Session,
        cache_key: str,
        *,
        allow_stale: bool = False,
        now: datetime | None = None,
    ) -> CacheLookupResult:
        """Look up cached provider payload by cache_key, optionally returning expired rows."""
        resolved_now = _as_utc(now or self._now_fn())
        row = db.execute(
            select(ProviderCache).where(ProviderCache.cache_key == cache_key)
        ).scalar_one_or_none()
        if row is None:
            return CacheLookupResult(hit=False, is_stale=False)

        fetched_at = _as_utc(row.fetched_at)
        expires_at = _as_utc(row.expires_at)
        is_stale = expires_at <= resolved_now

        if is_stale and not allow_stale:
            return CacheLookupResult(
                hit=False,
                is_stale=True,
                payload=None,
                object_key=None,
                fetched_at=fetched_at,
                expires_at=expires_at,
                metadata_json=dict(row.metadata_json or {}),
            )

        return CacheLookupResult(
            hit=True,
            is_stale=is_stale,
            payload=row.payload,
            object_key=row.object_key,
            fetched_at=fetched_at,
            expires_at=expires_at,
            metadata_json=dict(row.metadata_json or {}),
        )

    def set_cached(
        self,
        db: Session,
        *,
        cache_key: str,
        provider: str,
        payload: dict[str, Any] | None,
        status_code: int,
        ttl_seconds: int,
        metadata_json: dict[str, Any] | None = None,
        object_key: str | None = None,
        now: datetime | None = None,
        commit: bool = True,
    ) -> ProviderCache:
        """Atomically insert or update a provider_cache entry with explicit TTL."""
        resolved_now = _as_utc(now or self._now_fn())
        expires_at = resolved_now + timedelta(seconds=max(1, ttl_seconds))
        meta = dict(metadata_json or {})

        values = {
            "id": uuid.uuid4(),
            "cache_key": cache_key,
            "provider": provider,
            "payload": payload,
            "object_key": object_key,
            "status_code": status_code,
            "fetched_at": resolved_now,
            "expires_at": expires_at,
            "metadata_json": meta,
            "created_at": resolved_now,
            "updated_at": resolved_now,
        }

        insert_fn: Any = (
            pg_insert(ProviderCache)
            if _dialect_name(db) == "postgresql"
            else sqlite_insert(ProviderCache)
        )

        stmt = insert_fn.values(**values).on_conflict_do_update(
            index_elements=["cache_key"],
            set_={
                "provider": provider,
                "payload": payload,
                "object_key": object_key,
                "status_code": status_code,
                "fetched_at": resolved_now,
                "expires_at": expires_at,
                "metadata_json": meta,
                "updated_at": resolved_now,
            },
        )
        db.execute(stmt)
        db.flush()
        if commit:
            db.commit()

        return db.execute(
            select(ProviderCache).where(ProviderCache.cache_key == cache_key)
        ).scalar_one()
