# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

SPRAY_METHOD_VERSION = "spray-delta-t-v1.0"

STULL_TEMP_MIN_C = -20.0
STULL_TEMP_MAX_C = 50.0
STULL_RH_MIN_PCT = 5.0
STULL_RH_MAX_PCT = 100.0

SprayStatus = Literal["go", "caution", "avoid", "unavailable"]

SPRAY_WINDOW_THRESHOLDS: dict[str, float] = {
    "wind_go_max_kmh": 15.0,
    "wind_avoid_kmh": 22.0,
    "gust_go_max_kmh": 22.0,
    "gust_avoid_kmh": 28.0,
    "precip_prob_caution_pct": 20.0,
    "precip_prob_avoid_pct": 35.0,
    "precip_mm_avoid": 0.2,
    "delta_t_min_avoid_c": 1.0,
    "delta_t_min_go_c": 2.0,
    "delta_t_max_go_c": 8.0,
    "delta_t_max_avoid_c": 10.0,
}

SPRAY_ASSUMPTIONS: tuple[str, ...] = (
    (
        f"Stull (2011) empirical wet-bulb formula valid for T in [{STULL_TEMP_MIN_C:.0f}, "
        f"{STULL_TEMP_MAX_C:.0f}] C and RH in [{STULL_RH_MIN_PCT:.0f}, {STULL_RH_MAX_PCT:.0f}]%; "
        "out-of-range or missing hourly inputs return status='unavailable'."
    ),
    "Stored 10 m wind speeds (m/s) are converted to km/h (* 3.6) at a single boundary inside spray_windows.py.",
)


@dataclass(frozen=True, slots=True)
class HourlySprayInput:
    """Hourly meteorological forecast/observation input in SI units."""

    observed_at: datetime
    local_time_label: str
    temp_c: float | None
    rh_pct: float | None
    wind_10m_ms: float | None
    wind_gust_10m_ms: float | None
    precip_mm: float | None
    precip_prob_pct: float | None


@dataclass(frozen=True, slots=True)
class HourlySprayWindow:
    """Hourly spray & field-workability classification with transparent reasons."""

    observed_at: datetime
    local_time_label: str
    status: SprayStatus
    temp_c: float | None
    rh_pct: float | None
    wet_bulb_c: float | None
    delta_t_c: float | None
    wind_10m_kmh: float | None
    wind_gust_10m_kmh: float | None
    precip_mm: float | None
    precip_prob_pct: float | None
    reasons: list[str]


@dataclass(frozen=True, slots=True)
class SprayWindowSeriesResult:
    """Multi-hour spray workability series with threshold rules and summary counts."""

    hours: list[HourlySprayWindow]
    thresholds: dict[str, float]
    go_hours: int
    caution_hours: int
    avoid_hours: int
    unavailable_hours: int
    assumptions: list[str] = field(default_factory=lambda: list(SPRAY_ASSUMPTIONS))
    method_version: str = SPRAY_METHOD_VERSION


def _ms_to_kmh(speed_ms: float | None) -> float | None:
    """Single-point conversion from stored SI m/s wind speed to km/h."""
    if speed_ms is None or speed_ms < 0.0:
        return None
    return round(speed_ms * 3.6, 1)


def compute_wet_bulb_stull_c(temp_c: float, rh_pct: float) -> float:
    """Compute wet-bulb temperature (°C) using Stull (2011) empirical formula.

    Valid domain: temp_c in [-20.0, 50.0] °C and rh_pct in [5.0, 100.0]%.
    """
    if not (STULL_TEMP_MIN_C <= temp_c <= STULL_TEMP_MAX_C):
        raise ValueError(
            f"temp_c ({temp_c}) is outside Stull (2011) valid range "
            f"[{STULL_TEMP_MIN_C}, {STULL_TEMP_MAX_C}] C."
        )
    if not (STULL_RH_MIN_PCT <= rh_pct <= STULL_RH_MAX_PCT):
        raise ValueError(
            f"rh_pct ({rh_pct}) is outside Stull (2011) valid range "
            f"[{STULL_RH_MIN_PCT}, {STULL_RH_MAX_PCT}]%."
        )

    rh = rh_pct
    t = temp_c
    term1 = t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
    term2 = math.atan(t + rh)
    term3 = math.atan(rh - 1.676331)
    term4 = 0.00391838 * (rh ** 1.5) * math.atan(0.023101 * rh)
    return float(term1 + term2 - term3 + term4 - 4.686035)


def classify_hourly_spray_windows(
    hourly_inputs: Sequence[HourlySprayInput],
) -> SprayWindowSeriesResult:
    """Classify hourly weather inputs into go | caution | avoid | unavailable."""
    t_cfg = SPRAY_WINDOW_THRESHOLDS
    classified: list[HourlySprayWindow] = []
    go_count = 0
    caution_count = 0
    avoid_count = 0
    unavailable_count = 0

    for item in sorted(hourly_inputs, key=lambda h: h.observed_at):
        wind_kmh = _ms_to_kmh(item.wind_10m_ms)
        gust_kmh = _ms_to_kmh(item.wind_gust_10m_ms)

        if (
            item.temp_c is None
            or item.rh_pct is None
            or item.wind_10m_ms is None
            or wind_kmh is None
        ):
            unavailable_count += 1
            reason = (
                "invalid_negative_wind_speed"
                if item.wind_10m_ms is not None and item.wind_10m_ms < 0.0
                else "missing_hourly_weather_variables"
            )
            classified.append(
                HourlySprayWindow(
                    observed_at=item.observed_at,
                    local_time_label=item.local_time_label,
                    status="unavailable",
                    temp_c=item.temp_c,
                    rh_pct=item.rh_pct,
                    wet_bulb_c=None,
                    delta_t_c=None,
                    wind_10m_kmh=wind_kmh,
                    wind_gust_10m_kmh=gust_kmh,
                    precip_mm=item.precip_mm,
                    precip_prob_pct=item.precip_prob_pct,
                    reasons=[reason],
                )
            )
            continue

        if not (STULL_TEMP_MIN_C <= item.temp_c <= STULL_TEMP_MAX_C) or not (
            STULL_RH_MIN_PCT <= item.rh_pct <= STULL_RH_MAX_PCT
        ):
            unavailable_count += 1
            classified.append(
                HourlySprayWindow(
                    observed_at=item.observed_at,
                    local_time_label=item.local_time_label,
                    status="unavailable",
                    temp_c=round(item.temp_c, 2),
                    rh_pct=round(item.rh_pct, 1),
                    wet_bulb_c=None,
                    delta_t_c=None,
                    wind_10m_kmh=wind_kmh,
                    wind_gust_10m_kmh=gust_kmh,
                    precip_mm=item.precip_mm,
                    precip_prob_pct=item.precip_prob_pct,
                    reasons=["stull_wet_bulb_out_of_valid_range"],
                )
            )
            continue

        wet_bulb = compute_wet_bulb_stull_c(item.temp_c, item.rh_pct)
        delta_t = round(item.temp_c - wet_bulb, 2)

        avoid_reasons: list[str] = []
        caution_reasons: list[str] = []

        if wind_kmh > t_cfg["wind_avoid_kmh"]:
            avoid_reasons.append("wind_exceeds_22_kmh")
        elif wind_kmh > t_cfg["wind_go_max_kmh"]:
            caution_reasons.append("wind_above_15_kmh")

        if gust_kmh is not None:
            if gust_kmh > t_cfg["gust_avoid_kmh"]:
                avoid_reasons.append("wind_gust_exceeds_28_kmh")
            elif gust_kmh > t_cfg["gust_go_max_kmh"]:
                caution_reasons.append("wind_gust_above_22_kmh")

        if item.precip_mm is not None:
            if item.precip_mm >= t_cfg["precip_mm_avoid"]:
                avoid_reasons.append("active_precipitation_above_0_2_mm")
            elif item.precip_mm > 0.0:
                caution_reasons.append("trace_precipitation_detected")

        if item.precip_prob_pct is not None:
            if item.precip_prob_pct > t_cfg["precip_prob_avoid_pct"]:
                avoid_reasons.append("precip_probability_exceeds_35_pct")
            elif item.precip_prob_pct > t_cfg["precip_prob_caution_pct"]:
                caution_reasons.append("precip_probability_above_20_pct")

        if delta_t < t_cfg["delta_t_min_avoid_c"]:
            avoid_reasons.append("delta_t_below_1c_inversion_or_runoff_risk")
        elif delta_t < t_cfg["delta_t_min_go_c"]:
            caution_reasons.append("delta_t_below_2c_slow_drying")
        elif delta_t > t_cfg["delta_t_max_avoid_c"]:
            avoid_reasons.append("delta_t_above_10c_evaporation_risk")
        elif delta_t > t_cfg["delta_t_max_go_c"]:
            caution_reasons.append("delta_t_above_8c_elevated_evaporation")

        if avoid_reasons:
            status: SprayStatus = "avoid"
            reasons = avoid_reasons + caution_reasons
            avoid_count += 1
        elif caution_reasons:
            status = "caution"
            reasons = caution_reasons
            caution_count += 1
        else:
            status = "go"
            reasons = ["all_thresholds_within_go_bounds"]
            go_count += 1

        classified.append(
            HourlySprayWindow(
                observed_at=item.observed_at,
                local_time_label=item.local_time_label,
                status=status,
                temp_c=round(item.temp_c, 2),
                rh_pct=round(item.rh_pct, 1),
                wet_bulb_c=round(wet_bulb, 2),
                delta_t_c=delta_t,
                wind_10m_kmh=wind_kmh,
                wind_gust_10m_kmh=gust_kmh,
                precip_mm=item.precip_mm,
                precip_prob_pct=item.precip_prob_pct,
                reasons=reasons,
            )
        )

    return SprayWindowSeriesResult(
        hours=classified,
        thresholds=dict(t_cfg),
        go_hours=go_count,
        caution_hours=caution_count,
        avoid_hours=avoid_count,
        unavailable_hours=unavailable_count,
        assumptions=list(SPRAY_ASSUMPTIONS),
        method_version=SPRAY_METHOD_VERSION,
    )
