# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from loamgrid_core.models.telemetry import SensorDataKind, SensorMetricCode
from loamgrid_core.telemetry.validation import (
    METRIC_SPECS,
    VALID_SCENARIOS,
    TelemetryValidationError,
    validate_reading_input,
)

VIRTUAL_SIM_METHOD_VERSION = "virtual-sensor-sim-v1.0"
ScenarioName = Literal["drought", "rain", "irrigation"]


@dataclass(frozen=True, slots=True)
class SimulatedReadingPoint:
    """Single deterministic synthetic telemetry reading point."""

    metric_code: SensorMetricCode
    value: float
    unit: str
    observed_at: datetime
    scenario_name: ScenarioName
    data_kind: SensorDataKind = SensorDataKind.SIMULATED


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def generate_virtual_scenario(
    scenario: ScenarioName,
    end_time_utc: datetime,
    steps: int = 24,
    interval_minutes: int = 60,
    initial_moisture_pct: float | None = None,
) -> list[SimulatedReadingPoint]:
    """Generate deterministic multi-metric synthetic sensor series ending at end_time_utc."""
    if scenario not in VALID_SCENARIOS:
        raise TelemetryValidationError(
            error_code="invalid_scenario_name",
            field="scenario",
            message=f"Unsupported scenario {scenario!r}. Expected drought, rain, or irrigation.",
        )
    if end_time_utc.tzinfo is None or end_time_utc.utcoffset() is None:
        raise TelemetryValidationError(
            error_code="naive_timestamp",
            field="end_time_utc",
            message="end_time_utc must be timezone-aware UTC datetime.",
        )
    if steps < 2 or steps > 48:
        raise TelemetryValidationError(
            error_code="invalid_steps",
            field="steps",
            message="steps must be between 2 and 48.",
        )
    if interval_minutes < 1 or interval_minutes > 1440:
        raise TelemetryValidationError(
            error_code="invalid_interval_minutes",
            field="interval_minutes",
            message="interval_minutes must be between 1 and 1440.",
        )

    end_utc = end_time_utc.astimezone(UTC).replace(second=0, microsecond=0)
    points: list[SimulatedReadingPoint] = []

    # Precompute bell-curve rainfall weights for the rain scenario (~24 mm cumulative).
    rain_weights: list[float] = []
    if scenario == "rain":
        for idx in range(steps):
            progress = idx / (steps - 1)
            w = math.exp(-0.5 * ((progress - 0.45) / 0.11) ** 2) if 0.25 <= progress <= 0.68 else 0.0
            rain_weights.append(w)
        total_weight = sum(rain_weights) or 1.0
        rain_series = [round(24.0 * w / total_weight, 2) for w in rain_weights]
    else:
        rain_series = [0.0 for _ in range(steps)]

    moisture = (
        _clamp(float(initial_moisture_pct), 8.0, 50.0)
        if initial_moisture_pct is not None
        else (34.0 if scenario == "drought" else 22.0 if scenario == "rain" else 19.0)
    )
    initial_m = moisture

    for idx in range(steps):
        progress = idx / (steps - 1)
        ts = end_utc - timedelta(minutes=interval_minutes * (steps - 1 - idx))
        hour_utc = ts.hour + ts.minute / 60.0
        diurnal = math.sin(2.0 * math.pi * (hour_utc - 8.5) / 24.0)
        rain_mm = rain_series[idx]

        if scenario == "drought":
            base_m = 14.0 + (initial_m - 14.0) * math.exp(-1.85 * progress)
            moisture_val = _clamp(base_m - 0.35 * max(0.0, diurnal), 8.0, 50.0)
            soil_temp = _clamp(24.0 + 6.5 * progress + 2.5 * max(0.0, diurnal), -20.0, 65.0)
            soil_ec = _clamp(1.10 + 0.35 * progress, 0.0, 30.0)
            battery = _clamp(94.0 - 1.5 * progress, 0.0, 100.0)
        elif scenario == "rain":
            if idx > 0:
                drainage = 0.14 * max(0.0, moisture - 25.0) + 0.05
                moisture = _clamp(moisture + 0.96 * rain_mm - drainage, 10.0, 46.0)
            moisture_val = moisture
            wet_delta = max(0.0, moisture_val - initial_m)
            storm_cooling = min(4.5, 0.22 * wet_delta + 0.18 * rain_mm)
            soil_temp = _clamp(25.2 - storm_cooling + 1.4 * diurnal, -20.0, 65.0)
            soil_ec = _clamp(1.25 - 0.015 * wet_delta, 0.1, 30.0)
            battery = _clamp(92.0 - 1.4 * progress - 0.05 * rain_mm, 0.0, 100.0)
        else:
            # Controlled irrigation: dry pre-irrigation -> rapid climb to field capacity -> steady hold.
            if progress < 0.25:
                target_m = initial_m - 0.6 * (progress / 0.25)
            elif progress <= 0.55:
                ramp = (progress - 0.25) / 0.30
                smooth_ramp = 0.5 - 0.5 * math.cos(math.pi * ramp)
                target_m = (initial_m - 0.6) + (36.2 - (initial_m - 0.6)) * smooth_ramp
            else:
                decay = (progress - 0.55) / 0.45
                target_m = 36.2 - 0.7 * decay
            moisture_val = _clamp(target_m - 0.20 * max(0.0, diurnal), 8.0, 50.0)
            irrigated_frac = _clamp((moisture_val - initial_m) / 18.0, 0.0, 1.0)
            pulse_bell = math.exp(-0.5 * ((progress - 0.42) / 0.10) ** 2)
            soil_temp = _clamp(27.5 - 3.2 * irrigated_frac + 1.5 * diurnal, -20.0, 65.0)
            soil_ec = _clamp(1.05 + 0.18 * pulse_bell - 0.05 * irrigated_frac, 0.1, 30.0)
            battery = _clamp(95.0 - 0.8 * progress, 0.0, 100.0)

        metric_values: tuple[tuple[SensorMetricCode, float], ...] = (
            (SensorMetricCode.SOIL_MOISTURE_PCT, round(moisture_val, 2)),
            (SensorMetricCode.SOIL_TEMP_C, round(soil_temp, 2)),
            (SensorMetricCode.SOIL_EC_DS_M, round(soil_ec, 3)),
            (SensorMetricCode.RAINFALL_MM, round(rain_mm, 2)),
            (SensorMetricCode.BATTERY_PCT, round(battery, 1)),
        )

        for metric_code, raw_val in metric_values:
            unit = METRIC_SPECS[metric_code].unit
            validated = validate_reading_input(
                metric_code=metric_code,
                value=raw_val,
                unit=unit,
                observed_at=ts,
                now_utc=end_utc + timedelta(minutes=1),
                data_kind=SensorDataKind.SIMULATED,
                scenario_name=scenario,
            )
            points.append(
                SimulatedReadingPoint(
                    metric_code=validated.metric_code,
                    value=validated.value,
                    unit=validated.unit,
                    observed_at=validated.observed_at_utc,
                    scenario_name=scenario,
                    data_kind=SensorDataKind.SIMULATED,
                )
            )

    return points
