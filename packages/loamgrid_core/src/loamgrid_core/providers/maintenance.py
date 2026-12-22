# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete
from sqlalchemy.orm import Session

from loamgrid_core.models.infra import ProviderCache, ProviderRateWindow


@dataclass(frozen=True, slots=True)
class ProviderMaintenanceResult:
    """Summary counts returned by prune_expired_provider_records."""

    cache_rows_deleted: int
    rate_windows_deleted: int


def prune_expired_provider_records(
    db: Session,
    *,
    stale_grace_days: int = 14,
    rate_window_retention_hours: int = 24,
    now: datetime | None = None,
    commit: bool = True,
) -> ProviderMaintenanceResult:
    """Delete expired provider_cache past stale grace window and old provider_rate_windows."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cache_cutoff = resolved_now - timedelta(days=max(0, stale_grace_days))
    rate_cutoff = resolved_now - timedelta(hours=max(0, rate_window_retention_hours))

    cache_res = cast(
        CursorResult[Any],
        db.execute(delete(ProviderCache).where(ProviderCache.expires_at <= cache_cutoff)),
    )
    rate_res = cast(
        CursorResult[Any],
        db.execute(
            delete(ProviderRateWindow).where(ProviderRateWindow.window_start <= rate_cutoff)
        ),
    )

    if commit:
        db.commit()
    else:
        db.flush()

    return ProviderMaintenanceResult(
        cache_rows_deleted=int(cache_res.rowcount or 0),
        rate_windows_deleted=int(rate_res.rowcount or 0),
    )
