# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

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
    status: str  # "computed" | "insufficient_inputs" | "pre_sowing"
    missing_inputs: list[str]
    assumptions: list[str]
    method_version: str = GDD_METHOD_VERSION


def compute_gdd_series(
    daily_inputs: Sequence[DailyWeatherInput],
    *,
    sowing_date: date | None,
    base_temp_c: float | None,
    upper_temp_c: float | None,
    as_of_date: date | None = None,
    expected_harvest_date: date | None = None,
) -> GddSeriesResult:
    """Compute daily capped GDD from sowing_date with exact calendar missing-day tracking."""
    missing_inputs: list[str] = []
    if sowing_date is None:
        missing_inputs.append("season.sowing_date")
    if base_temp_c is None:
        missing_inputs.append("crop_preset.base_temp_c")
    if upper_temp_c is None:
        missing_inputs.append("crop_preset.upper_temp_c")

    assumptions = [
        "GDD_daily = max(0, ((min(Tmax, Tupper) + max(Tmin, Tbase)) / 2) - Tbase).",
        (
            "Every calendar date between sowing_date and min(farm_today, expected_harvest_date) "
            "without valid Tmin/Tmax is counted in missing_days without zero-fill."
        ),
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

    if as_of_date is not None and sowing_date > as_of_date:
        return GddSeriesResult(
            rows=[],
            total_gdd=None,
            base_temp_c=base_temp_c,
            upper_temp_c=upper_temp_c,
            observed_days=0,
            missing_days=0,
            status="pre_sowing",
            missing_inputs=[],
            assumptions=[
                *assumptions,
                (
                    f"Planned season sowing_date ({sowing_date.isoformat()}) is after "
                    f"farm local date ({as_of_date.isoformat()}); GDD accumulation starts on sowing_date."
                ),
            ],
            method_version=GDD_METHOD_VERSION,
        )

    by_date: dict[date, DailyWeatherInput] = {d.local_date: d for d in daily_inputs}
    timeline_days: list[tuple[date, DailyWeatherInput | None]] = []

    if as_of_date is not None:
        window_end = (
            min(as_of_date, expected_harvest_date)
            if expected_harvest_date is not None
            else as_of_date
        )
        cursor = sowing_date
        while cursor <= window_end:
            timeline_days.append((cursor, by_date.get(cursor)))
            cursor += timedelta(days=1)
    else:
        relevant = sorted(
            (
                d
                for d in daily_inputs
                if d.local_date >= sowing_date
                and (expected_harvest_date is None or d.local_date <= expected_harvest_date)
            ),
            key=lambda item: item.local_date,
        )
        timeline_days = [(d.local_date, d) for d in relevant]

    rows: list[DailyGddRow] = []
    running_gdd = 0.0
    observed_days = 0
    missing_days = 0

    for target_date, day in timeline_days:
        if (
            day is None
            or day.tmin_c is None
            or day.tmax_c is None
            or day.tmax_c < day.tmin_c
        ):
            missing_days += 1
            rows.append(
                DailyGddRow(
                    local_date=target_date,
                    tmin_c=day.tmin_c if day else None,
                    tmax_c=day.tmax_c if day else None,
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
                local_date=target_date,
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
