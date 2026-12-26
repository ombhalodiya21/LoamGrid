# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

SAFETY_INTERVAL_DISCLAIMER = (
    "Informational interval computed from user-entered product label values; "
    "always verify physical product labels and local agricultural regulations."
)


@dataclass(frozen=True, slots=True)
class SafetyIntervalResult:
    """Informational PHI and REI safety interval windows derived from label values."""

    earliest_safe_harvest_date: date | None
    earliest_reentry_at: datetime | None
    disclaimer: str = SAFETY_INTERVAL_DISCLAIMER


def compute_safety_intervals(
    applied_at_utc: datetime,
    applied_local_date: date,
    phi_days: int | None,
    rei_hours: int | None,
) -> SafetyIntervalResult:
    """Compute informational PHI harvest date and REI re-entry timestamp from label intervals."""
    normalized_utc = (
        applied_at_utc.replace(tzinfo=UTC)
        if applied_at_utc.tzinfo is None
        else applied_at_utc.astimezone(UTC)
    )

    if phi_days is not None and phi_days < 0:
        raise ValueError("phi_days must be non-negative.")
    if rei_hours is not None and rei_hours < 0:
        raise ValueError("rei_hours must be non-negative.")

    safe_harvest = (
        applied_local_date + timedelta(days=phi_days)
        if phi_days is not None and phi_days > 0
        else None
    )
    reentry_at = (
        normalized_utc + timedelta(hours=rei_hours)
        if rei_hours is not None and rei_hours > 0
        else None
    )

    return SafetyIntervalResult(
        earliest_safe_harvest_date=safe_harvest,
        earliest_reentry_at=reentry_at,
        disclaimer=SAFETY_INTERVAL_DISCLAIMER,
    )
