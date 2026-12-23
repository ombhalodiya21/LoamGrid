# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from loamgrid_core.agromet.fao56 import DailyWeatherInput

GDD_METHOD_VERSION = "gdd-capped-v1.0"


@dataclass(frozen=True, slots=True)
class DailyGddRow:
    """Single day thermal-time (GDD) entry preserving missing days explicitly."""

    local_date: date
    tmin_c: float | None
    tmax_c: float | None
    gdd_daily: float | None
    gdd_cumulative: float | None
    is_missing: bool


@dataclass(frozen=True, slots=True)
class GddSeriesResult:
    """Cumulative capped Growing Degree Days outcome with missing-day accounting."""

    rows: list[DailyGddRow]
    total_gdd: float | None
    base_temp_c: float | None
    upper_temp_c: float | None
    observed_days: int
    missing_days: int
    status: str  # "computed" | "insufficient_inputs"
    missing_inputs: list[str]
    assumptions: list[str]
    method_version: str = GDD_METHOD_VERSION


def compute_gdd_series(
    daily_inputs: Sequence[DailyWeatherInput],
    *,
    sowing_date: date | None,
    base_temp_c: float | None,
    upper_temp_c: float | None,
) -> GddSeriesResult:
    """Compute daily capped GDD from sowing_date with explicit missing-day tracking."""
    missing_inputs: list[str] = []
    if sowing_date is None:
        missing_inputs.append("season.sowing_date")
    if base_temp_c is None:
        missing_inputs.append("crop_preset.base_temp_c")
    if upper_temp_c is None:
        missing_inputs.append("crop_preset.upper_temp_c")

    assumptions = [
        "GDD_daily = max(0, ((min(Tmax, Tupper) + max(Tmin, Tbase)) / 2) - Tbase).",
        "Missing daily temperature records are left null and counted in missing_days without zero-fill.",
    ]

    if missing_inputs:
        return GddSeriesResult(
            rows=[],
            total_gdd=None,
            base_temp_c=base_temp_c,
            upper_temp_c=upper_temp_c,
            observed_days=0,
            missing_days=0,
            status="insufficient_inputs",
            missing_inputs=missing_inputs,
            assumptions=assumptions,
            method_version=GDD_METHOD_VERSION,
        )

    assert sowing_date is not None
    assert base_temp_c is not None
    assert upper_temp_c is not None

    if upper_temp_c < base_temp_c:
        raise ValueError(f"upper_temp_c ({upper_temp_c}) must be >= base_temp_c ({base_temp_c}).")

    relevant = sorted(
        (d for d in daily_inputs if d.local_date >= sowing_date),
        key=lambda item: item.local_date,
    )

    rows: list[DailyGddRow] = []
    running_gdd = 0.0
    observed_days = 0
    missing_days = 0

    for day in relevant:
        if day.tmin_c is None or day.tmax_c is None:
            missing_days += 1
            rows.append(
                DailyGddRow(
                    local_date=day.local_date,
                    tmin_c=day.tmin_c,
                    tmax_c=day.tmax_c,
                    gdd_daily=None,
                    gdd_cumulative=None,
                    is_missing=True,
                )
            )
            continue

        tmax_cap = min(day.tmax_c, upper_temp_c)
        tmin_adj = min(max(day.tmin_c, base_temp_c), upper_temp_c)
        daily_gdd = max(0.0, ((tmax_cap + tmin_adj) / 2.0) - base_temp_c)
        running_gdd += daily_gdd
        observed_days += 1

        rows.append(
            DailyGddRow(
                local_date=day.local_date,
                tmin_c=day.tmin_c,
                tmax_c=day.tmax_c,
                gdd_daily=round(daily_gdd, 2),
                gdd_cumulative=round(running_gdd, 2),
                is_missing=False,
            )
        )

    if observed_days == 0:
        return GddSeriesResult(
            rows=rows,
            total_gdd=None,
            base_temp_c=base_temp_c,
            upper_temp_c=upper_temp_c,
            observed_days=0,
            missing_days=missing_days,
            status="insufficient_inputs",
            missing_inputs=["weather_records.temperature"],
            assumptions=assumptions,
            method_version=GDD_METHOD_VERSION,
        )

    return GddSeriesResult(
        rows=rows,
        total_gdd=round(running_gdd, 2),
        base_temp_c=base_temp_c,
        upper_temp_c=upper_temp_c,
        observed_days=observed_days,
        missing_days=missing_days,
        status="computed",
        missing_inputs=[],
        assumptions=assumptions,
        method_version=GDD_METHOD_VERSION,
    )
