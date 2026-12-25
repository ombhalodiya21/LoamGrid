# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest

from loamgrid_core.models.telemetry import SensorDataKind, SensorMetricCode
from loamgrid_core.telemetry import (
    MAX_BATCH_SIZE,
    METRIC_SPECS,
    generate_virtual_scenario,
    validate_batch_limits,
    validate_reading_input,
)
from loamgrid_core.telemetry.validation import TelemetryValidationError


def test_virtual_simulator_is_deterministic_across_scenarios() -> None:
    end_utc = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    for scenario in ("drought", "rain", "irrigation"):
        first = generate_virtual_scenario(
            scenario=scenario,  # type: ignore[arg-type]
            end_time_utc=end_utc,
            steps=24,
            interval_minutes=60,
        )
        second = generate_virtual_scenario(
            scenario=scenario,  # type: ignore[arg-type]
            end_time_utc=end_utc,
            steps=24,
            interval_minutes=60,
        )
        assert first == second
        assert len(first) == 24 * 5
        assert all(pt.data_kind == SensorDataKind.SIMULATED for pt in first)
        assert all(pt.scenario_name == scenario for pt in first)


def test_virtual_simulator_physical_trajectories() -> None:
    end_utc = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    drought_pts = generate_virtual_scenario(
        scenario="drought",
        end_time_utc=end_utc,
        steps=24,
        interval_minutes=60,
    )
    drought_moisture = [
        p.value for p in drought_pts if p.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT
    ]
    drought_rain = [
        p.value for p in drought_pts if p.metric_code == SensorMetricCode.RAINFALL_MM
    ]
    assert drought_moisture[-1] < drought_moisture[0] - 10.0
    assert all(r == 0.0 for r in drought_rain)

    rain_pts = generate_virtual_scenario(
        scenario="rain",
        end_time_utc=end_utc,
        steps=24,
        interval_minutes=60,
    )
    rain_moisture = [
        p.value for p in rain_pts if p.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT
    ]
    rain_mm = [p.value for p in rain_pts if p.metric_code == SensorMetricCode.RAINFALL_MM]
    assert sum(rain_mm) == pytest.approx(24.0, abs=0.5)
    assert max(rain_mm) > 1.0
    assert max(rain_moisture) > rain_moisture[0] + 10.0

    irrig_pts = generate_virtual_scenario(
        scenario="irrigation",
        end_time_utc=end_utc,
        steps=24,
        interval_minutes=60,
    )
    irrig_moisture = [
        p.value for p in irrig_pts if p.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT
    ]
    irrig_rain = [p.value for p in irrig_pts if p.metric_code == SensorMetricCode.RAINFALL_MM]
    assert irrig_moisture[-1] > irrig_moisture[0] + 10.0
    assert all(r == 0.0 for r in irrig_rain)


def test_validate_reading_input_rejects_invalid_bounds_units_timestamps_and_epistemics() -> None:
    now = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    # Out-of-bounds moisture (125%)
    with pytest.raises(TelemetryValidationError) as exc_moisture:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=125.0,
            unit="%",
            observed_at=now - timedelta(minutes=10),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
        )
    assert exc_moisture.value.error_code == "value_out_of_physical_range"

    # Out-of-bounds soil_temp_c (-40 C)
    with pytest.raises(TelemetryValidationError) as exc_temp:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_TEMP_C,
            value=-40.0,
            unit="C",
            observed_at=now - timedelta(minutes=10),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
        )
    assert exc_temp.value.error_code == "value_out_of_physical_range"

    # NaN / Inf rejected
    for bad_val in (math.nan, math.inf, -math.inf):
        with pytest.raises(TelemetryValidationError) as exc_nan:
            validate_reading_input(
                metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                value=bad_val,
                unit="%",
                observed_at=now - timedelta(minutes=1),
                now_utc=now,
                data_kind=SensorDataKind.OBSERVED,
            )
        assert exc_nan.value.error_code == "value_out_of_physical_range"

    # Mismatched unit
    with pytest.raises(TelemetryValidationError) as exc_unit:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_TEMP_C,
            value=24.0,
            unit="F",
            observed_at=now - timedelta(minutes=5),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
        )
    assert exc_unit.value.error_code == "unit_mismatch"

    # Naive timestamp rejected
    with pytest.raises(TelemetryValidationError) as exc_naive:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.0,
            unit="%",
            observed_at=datetime(2026, 12, 25, 9, 55),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
        )
    assert exc_naive.value.error_code == "naive_timestamp"

    # Future timestamp (+15m > 5m skew) rejected
    with pytest.raises(TelemetryValidationError) as exc_future:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.0,
            unit="%",
            observed_at=now + timedelta(minutes=15),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
        )
    assert exc_future.value.error_code == "timestamp_in_future"

    # Too old (> 10 years) rejected
    with pytest.raises(TelemetryValidationError) as exc_old:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.0,
            unit="%",
            observed_at=now - timedelta(days=3660),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
        )
    assert exc_old.value.error_code == "timestamp_too_old"

    # Observed with scenario_name rejected
    with pytest.raises(TelemetryValidationError) as exc_obs_scen:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.0,
            unit="%",
            observed_at=now - timedelta(minutes=5),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
            scenario_name="drought",
        )
    assert exc_obs_scen.value.error_code == "observed_cannot_carry_scenario"

    # Simulated without valid scenario rejected
    with pytest.raises(TelemetryValidationError) as exc_sim_scen:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.0,
            unit="%",
            observed_at=now - timedelta(minutes=5),
            now_utc=now,
            data_kind=SensorDataKind.SIMULATED,
            scenario_name=None,
        )
    assert exc_sim_scen.value.error_code == "invalid_scenario_name"

    # Oversized metadata (> 2048 bytes) rejected
    with pytest.raises(TelemetryValidationError) as exc_meta:
        validate_reading_input(
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.0,
            unit="%",
            observed_at=now - timedelta(minutes=5),
            now_utc=now,
            data_kind=SensorDataKind.OBSERVED,
            metadata_json={"payload": "x" * 2100},
        )
    assert exc_meta.value.error_code == "metadata_too_large"

    # Batch limit guards
    with pytest.raises(TelemetryValidationError) as exc_empty:
        validate_batch_limits(0)
    assert exc_empty.value.error_code == "empty_batch"

    with pytest.raises(TelemetryValidationError) as exc_max:
        validate_batch_limits(MAX_BATCH_SIZE + 1)
    assert exc_max.value.error_code == "batch_size_exceeded"

    assert set(METRIC_SPECS.keys()) == set(SensorMetricCode)
