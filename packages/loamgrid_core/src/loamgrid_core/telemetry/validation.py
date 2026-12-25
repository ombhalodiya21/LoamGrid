# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from loamgrid_core.models.telemetry import SensorDataKind, SensorMetricCode

TELEMETRY_INGEST_METHOD_VERSION = "telemetry-ingest-v1.0"
MAX_BATCH_SIZE = 200
MAX_METADATA_BYTES = 2048
MAX_FUTURE_SKEW = timedelta(minutes=5)
MAX_HISTORICAL_AGE = timedelta(days=3650)
VALID_SCENARIOS = frozenset({"drought", "rain", "irrigation"})


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """Canonical physical bounds and SI unit for a telemetry metric channel."""

    code: SensorMetricCode
    unit: str
    min_val: float
    max_val: float
    label: str


METRIC_SPECS: dict[SensorMetricCode, MetricSpec] = {
    SensorMetricCode.SOIL_MOISTURE_PCT: MetricSpec(
        code=SensorMetricCode.SOIL_MOISTURE_PCT,
        unit="%",
        min_val=0.0,
        max_val=100.0,
        label="Soil Moisture",
    ),
    SensorMetricCode.SOIL_TEMP_C: MetricSpec(
        code=SensorMetricCode.SOIL_TEMP_C,
        unit="C",
        min_val=-20.0,
        max_val=65.0,
        label="Soil Temperature",
    ),
    SensorMetricCode.SOIL_EC_DS_M: MetricSpec(
        code=SensorMetricCode.SOIL_EC_DS_M,
        unit="dS/m",
        min_val=0.0,
        max_val=30.0,
        label="Soil Electrical Conductivity",
    ),
    SensorMetricCode.RAINFALL_MM: MetricSpec(
        code=SensorMetricCode.RAINFALL_MM,
        unit="mm",
        min_val=0.0,
        max_val=500.0,
        label="Rainfall",
    ),
    SensorMetricCode.AIR_TEMP_C: MetricSpec(
        code=SensorMetricCode.AIR_TEMP_C,
        unit="C",
        min_val=-50.0,
        max_val=65.0,
        label="Air Temperature",
    ),
    SensorMetricCode.AIR_RH_PCT: MetricSpec(
        code=SensorMetricCode.AIR_RH_PCT,
        unit="%",
        min_val=0.0,
        max_val=100.0,
        label="Air Relative Humidity",
    ),
    SensorMetricCode.BATTERY_PCT: MetricSpec(
        code=SensorMetricCode.BATTERY_PCT,
        unit="%",
        min_val=0.0,
        max_val=100.0,
        label="Device Battery",
    ),
}


class TelemetryValidationError(ValueError):
    """Structured telemetry validation failure with machine-readable error code."""

    def __init__(
        self,
        *,
        error_code: str,
        field: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.field = field
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class ValidatedReading:
    """Normalized, bounds-checked telemetry point ready for persistence."""

    metric_code: SensorMetricCode
    value: float
    unit: str
    observed_at_utc: datetime
    data_kind: SensorDataKind
    scenario_name: str | None
    metadata_json: dict[str, Any]


def validate_batch_limits(readings_count: int, *, max_batch_size: int = MAX_BATCH_SIZE) -> None:
    """Enforce bounded MQTT/HTTP batch size limits."""
    if readings_count < 1:
        raise TelemetryValidationError(
            error_code="empty_batch",
            field="readings",
            message="At least one sensor reading is required.",
            details={"min_batch_size": 1},
        )
    if readings_count > max_batch_size:
        raise TelemetryValidationError(
            error_code="batch_size_exceeded",
            field="readings",
            message=f"Batch size {readings_count} exceeds maximum allowed {max_batch_size}.",
            details={"max_batch_size": max_batch_size, "received": readings_count},
        )


def validate_reading_input(
    metric_code: SensorMetricCode | str,
    value: float | int,
    unit: str,
    observed_at: datetime,
    now_utc: datetime,
    data_kind: SensorDataKind | str,
    scenario_name: str | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> ValidatedReading:
    """Validate physical bounds, SI units, UTC timestamp, metadata size, and epistemic contract."""
    try:
        resolved_metric = (
            metric_code
            if isinstance(metric_code, SensorMetricCode)
            else SensorMetricCode(str(metric_code))
        )
    except ValueError as exc:
        raise TelemetryValidationError(
            error_code="invalid_metric_code",
            field="metric_code",
            message=f"Unsupported sensor metric code: {metric_code!r}.",
            details={"metric_code": str(metric_code)},
        ) from exc

    spec = METRIC_SPECS[resolved_metric]

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TelemetryValidationError(
            error_code="value_out_of_physical_range",
            field="value",
            message=f"{resolved_metric.value} value must be a finite numeric scalar.",
        )

    numeric_value = float(value)
    if not math.isfinite(numeric_value) or numeric_value < spec.min_val or numeric_value > spec.max_val:
        raise TelemetryValidationError(
            error_code="value_out_of_physical_range",
            field="value",
            message=(
                f"{resolved_metric.value} value {numeric_value} is outside physical range "
                f"[{spec.min_val}, {spec.max_val}] {spec.unit}."
            ),
            details={
                "metric_code": resolved_metric.value,
                "min_val": spec.min_val,
                "max_val": spec.max_val,
                "unit": spec.unit,
            },
        )

    if unit != spec.unit:
        raise TelemetryValidationError(
            error_code="unit_mismatch",
            field="unit",
            message=(
                f"Expected canonical SI unit {spec.unit!r} for {resolved_metric.value}, "
                f"got {unit!r}."
            ),
            details={
                "metric_code": resolved_metric.value,
                "expected_unit": spec.unit,
                "received_unit": unit,
            },
        )

    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise TelemetryValidationError(
            error_code="naive_timestamp",
            field="observed_at",
            message="observed_at must be timezone-aware (UTC ISO-8601).",
        )

    if now_utc.tzinfo is None or now_utc.utcoffset() is None:
        now_resolved = now_utc.replace(tzinfo=UTC)
    else:
        now_resolved = now_utc.astimezone(UTC)

    observed_utc = observed_at.astimezone(UTC)
    if observed_utc > now_resolved + MAX_FUTURE_SKEW:
        raise TelemetryValidationError(
            error_code="timestamp_in_future",
            field="observed_at",
            message="observed_at cannot be more than 5 minutes ahead of server UTC time.",
            details={
                "observed_at": observed_utc.isoformat(),
                "server_now": now_resolved.isoformat(),
            },
        )
    if observed_utc < now_resolved - MAX_HISTORICAL_AGE:
        raise TelemetryValidationError(
            error_code="timestamp_too_old",
            field="observed_at",
            message="observed_at cannot be older than 10 years.",
            details={
                "observed_at": observed_utc.isoformat(),
                "server_now": now_resolved.isoformat(),
            },
        )

    try:
        resolved_kind = (
            data_kind if isinstance(data_kind, SensorDataKind) else SensorDataKind(str(data_kind))
        )
    except ValueError as exc:
        raise TelemetryValidationError(
            error_code="invalid_data_kind",
            field="data_kind",
            message=f"Unsupported sensor data_kind: {data_kind!r}.",
        ) from exc

    if resolved_kind == SensorDataKind.OBSERVED:
        if scenario_name is not None:
            raise TelemetryValidationError(
                error_code="observed_cannot_carry_scenario",
                field="scenario_name",
                message="Observed readings must not carry a simulation scenario_name.",
            )
    else:
        if scenario_name not in VALID_SCENARIOS:
            raise TelemetryValidationError(
                error_code="invalid_scenario_name",
                field="scenario_name",
                message=(
                    "Simulated readings must carry a valid scenario_name "
                    "('drought', 'rain', or 'irrigation')."
                ),
                details={"valid_scenarios": sorted(VALID_SCENARIOS)},
            )

    clean_metadata: dict[str, Any] = {}
    if metadata_json is not None:
        if not isinstance(metadata_json, dict):
            raise TelemetryValidationError(
                error_code="invalid_metadata",
                field="metadata_json",
                message="metadata_json must be a JSON object.",
            )
        encoded = json.dumps(metadata_json, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_METADATA_BYTES:
            raise TelemetryValidationError(
                error_code="metadata_too_large",
                field="metadata_json",
                message=f"metadata_json exceeds maximum {MAX_METADATA_BYTES} bytes.",
                details={"max_bytes": MAX_METADATA_BYTES, "received_bytes": len(encoded)},
            )
        clean_metadata = dict(metadata_json)

    return ValidatedReading(
        metric_code=resolved_metric,
        value=round(numeric_value, 4),
        unit=spec.unit,
        observed_at_utc=observed_utc,
        data_kind=resolved_kind,
        scenario_name=scenario_name,
        metadata_json=clean_metadata,
    )
