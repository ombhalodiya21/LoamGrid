# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from loamgrid_core.agromet.disease_screening import (
    DISEASE_SCREENING_DISCLAIMER,
    DISEASE_SCREENING_METHOD_VERSION,
    DISEASE_SCREENING_THRESHOLDS,
    evaluate_disease_screening,
)
from loamgrid_core.agromet.spray_windows import (
    SPRAY_METHOD_VERSION,
    SPRAY_WINDOW_THRESHOLDS,
    HourlySprayInput,
    classify_hourly_spray_windows,
)
from loamgrid_core.satellite.anomalies import (
    ANOMALY_INSPECTION_BOUNDARY_NOTE,
    SPECTRAL_ANOMALY_METHOD_VERSION,
    SpectralPassSnapshot,
    screen_spectral_anomalies,
)

ADVISORY_METHOD_VERSION = "advisory-rules-v1.0"

WATER_DEFICIT_MODERATE_MM = 50.0
WATER_DEFICIT_HIGH_MM = 75.0
SPRAY_MIN_VALID_HOURS = 12
SPRAY_CONSTRAINED_MAX_GO_HOURS = 4
OBSERVED_MOISTURE_MODERATE_PCT = 18.0
OBSERVED_MOISTURE_HIGH_PCT = 12.0
INVENTORY_LOW_RATIO = Decimal("0.15")
INVENTORY_CRITICAL_RATIO = Decimal("0.05")
INVENTORY_EXPIRY_LOOKAHEAD_DAYS = 14

WATER_DEFICIT_BOUNDARY_NOTE = (
    "FAO-56 water balance is a meteorological model estimate, not a soil-probe measurement. "
    "Check topsoil and root-zone moisture in the field before scheduling irrigation."
)
SPRAY_BOUNDARY_NOTE = (
    "Forecast spray workability reflects gridded NWP conditions; verify local wind gusts, "
    "temperature inversions, and product label limits on-site before spraying."
)
OBSERVED_MOISTURE_BOUNDARY_NOTE = (
    "Reflects an observed point-sensor reading at the installed probe depth; inspect soil "
    "moisture across the parcel and verify probe seating before irrigating."
)
PHI_BOUNDARY_NOTE = (
    "Pre-harvest interval guard reflects operator-entered application dates and catalog label "
    "days. Always verify the physical product label and local regulations before harvest."
)
INVENTORY_BOUNDARY_NOTE = (
    "Inventory stock alert reflects recorded batch balances and expiration dates; verify "
    "physical warehouse counts and container integrity before field scheduling."
)


@dataclass(frozen=True, slots=True)
class WaterBalanceInput:
    """Latest computed FAO-56 water balance snapshot for an active parcel season."""

    season_id: uuid.UUID
    crop_name: str
    balance_date: date
    status: str
    weather_data_kind: str
    cumulative_deficit_mm: float | None
    et0_mm: float | None = None
    etc_mm: float | None = None
    irrigation_mm: float = 0.0


@dataclass(frozen=True, slots=True)
class ObservedMoistureInput:
    """Recent (<= 24h) soil moisture reading; simulated readings are strictly excluded."""

    device_id: uuid.UUID
    device_code: str
    device_name: str
    data_kind: str
    metric_code: str
    value: float
    observed_at: datetime


@dataclass(frozen=True, slots=True)
class PhiApplicationInput:
    """Non-archived application log with an active pre-harvest interval date."""

    application_log_id: uuid.UUID
    input_item_name: str | None
    applied_local_date: date
    earliest_safe_harvest_date: date


@dataclass(frozen=True, slots=True)
class InventoryLotInput:
    """Non-archived farm inventory lot balance and expiration snapshot."""

    inventory_lot_id: uuid.UUID
    input_item_name: str
    batch_code: str
    unit: str
    quantity_initial: Decimal
    quantity_remaining: Decimal
    expires_at: date | None


@dataclass(frozen=True, slots=True)
class ParcelAdvisoryInputs:
    """Normalized pure-Python inputs for evaluating all parcel-scoped rules."""

    parcel_id: uuid.UUID
    parcel_name: str
    farm_today: date
    water_balance: WaterBalanceInput | None = None
    satellite_passes: Sequence[SpectralPassSnapshot] = ()
    recent_hourly_weather_72h: Sequence[HourlySprayInput] = ()
    forecast_hourly_48h: Sequence[HourlySprayInput] = ()
    sensor_readings_24h: Sequence[ObservedMoistureInput] = ()
    phi_applications: Sequence[PhiApplicationInput] = ()


@dataclass(frozen=True, slots=True)
class AdvisoryCandidate:
    """Deterministic, evidence-linked advisory candidate emitted by advisory-rules-v1.0."""

    rule_code: str
    fingerprint: str
    parcel_id: uuid.UUID | None
    severity: Literal["info", "moderate", "high"]
    epistemic_badge: Literal["ESTIMATED", "PROVISIONAL", "MEASURED"]
    data_kind: str
    title: str
    summary: str
    recommended_action: str
    thresholds_json: dict[str, Any]
    evidence_json: dict[str, Any]
    advisory_boundary_note: str


def _evaluate_water_deficit(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    wb = inputs.water_balance
    if wb is None or wb.status != "computed" or wb.cumulative_deficit_mm is None:
        return []
    deficit = round(float(wb.cumulative_deficit_mm), 2)
    if deficit < WATER_DEFICIT_MODERATE_MM:
        return []

    severity: Literal["info", "moderate", "high"] = (
        "high" if deficit >= WATER_DEFICIT_HIGH_MM else "moderate"
    )
    threshold_crossed = (
        WATER_DEFICIT_HIGH_MM if severity == "high" else WATER_DEFICIT_MODERATE_MM
    )
    data_kind = (
        wb.weather_data_kind
        if wb.weather_data_kind in ("observed", "forecast", "reanalysis")
        else "reanalysis"
    )
    return [
        AdvisoryCandidate(
            rule_code="water_deficit_inspect",
            fingerprint=f"water_deficit:{inputs.parcel_id}:{wb.season_id}",
            parcel_id=inputs.parcel_id,
            severity=severity,
            epistemic_badge="ESTIMATED",
            data_kind=data_kind,
            title=f"Root-zone water deficit elevated on {inputs.parcel_name}",
            summary=(
                f"Modeled FAO-56 cumulative root-zone deficit reached {deficit:.1f} mm "
                f"for {wb.crop_name} as of {wb.balance_date.isoformat()}, crossing the "
                f"{threshold_crossed:.0f} mm inspection threshold."
            ),
            recommended_action=(
                f"Inspect soil moisture and crop turgor on {inputs.parcel_name} and verify "
                "whether an irrigation pass should be scheduled."
            ),
            thresholds_json={
                "moderate_deficit_mm": WATER_DEFICIT_MODERATE_MM,
                "high_deficit_mm": WATER_DEFICIT_HIGH_MM,
                "observed_cumulative_deficit_mm": deficit,
            },
            evidence_json={
                "parcel_id": str(inputs.parcel_id),
                "parcel_name": inputs.parcel_name,
                "season_id": str(wb.season_id),
                "crop_name": wb.crop_name,
                "balance_date": wb.balance_date.isoformat(),
                "cumulative_deficit_mm": deficit,
                "et0_mm": round(wb.et0_mm, 2) if wb.et0_mm is not None else None,
                "etc_mm": round(wb.etc_mm, 2) if wb.etc_mm is not None else None,
                "irrigation_mm": round(wb.irrigation_mm, 2),
                "deep_link_tab": "weather",
            },
            advisory_boundary_note=WATER_DEFICIT_BOUNDARY_NOTE,
        )
    ]


def _evaluate_spectral_drops(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    # Strictly ignore cloud-masked / failed scenes before pairing consecutive valid passes.
    ready_passes = sorted(
        (p for p in inputs.satellite_passes if p.status == "ready"),
        key=lambda p: (p.acquired_at, str(p.scene_id)),
    )
    if len(ready_passes) < 2:
        return []

    latest_two = ready_passes[-2:]
    alerts = screen_spectral_anomalies(latest_two)
    candidates: list[AdvisoryCandidate] = []
    for alert in alerts:
        if alert.index_code not in ("ndmi", "ndvi"):
            continue
        rule_code = "spectral_ndmi_drop" if alert.index_code == "ndmi" else "spectral_ndvi_drop"
        severity: Literal["info", "moderate", "high"] = (
            "high" if alert.severity == "elevated" else "moderate"
        )
        resampling_method = "bilinear" if alert.index_code == "ndmi" else None
        candidates.append(
            AdvisoryCandidate(
                rule_code=rule_code,
                fingerprint=f"spectral:{alert.index_code}:{inputs.parcel_id}:{alert.current_stac_item_id}",
                parcel_id=inputs.parcel_id,
                severity=severity,
                epistemic_badge="ESTIMATED",
                data_kind="satellite_derived",
                title=f"{alert.title} on {inputs.parcel_name}",
                summary=alert.reason,
                recommended_action=(
                    f"Inspect {inputs.parcel_name} in-field for canopy stress, irrigation "
                    "uniformity, pest pressure, or planned harvest activity."
                ),
                thresholds_json={
                    "index_code": alert.index_code.upper(),
                    "delta_threshold": alert.threshold_triggered,
                    "observed_delta": alert.delta_value,
                    "max_gap_days": 45,
                    "source_method_version": SPECTRAL_ANOMALY_METHOD_VERSION,
                },
                evidence_json={
                    "parcel_id": str(inputs.parcel_id),
                    "parcel_name": inputs.parcel_name,
                    "index_code": alert.index_code.upper(),
                    "current_scene_id": str(alert.current_scene_id),
                    "previous_scene_id": str(alert.previous_scene_id),
                    "current_stac_item_id": alert.current_stac_item_id,
                    "previous_stac_item_id": alert.previous_stac_item_id,
                    "current_acquired_at": alert.current_acquired_at.isoformat(),
                    "previous_acquired_at": alert.previous_acquired_at.isoformat(),
                    "current_valid_pixel_fraction": alert.current_valid_pixel_fraction,
                    "previous_valid_pixel_fraction": alert.previous_valid_pixel_fraction,
                    "previous_value": alert.previous_value,
                    "current_value": alert.current_value,
                    "delta_value": alert.delta_value,
                    "native_resolution_m": alert.native_resolution_m,
                    "resampling_method": resampling_method,
                    "days_between_passes": alert.days_between_passes,
                    "deep_link_tab": "satellite",
                },
                advisory_boundary_note=ANOMALY_INSPECTION_BOUNDARY_NOTE,
            )
        )
    return candidates


def _evaluate_disease_screen(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    if not inputs.recent_hourly_weather_72h:
        return []
    screening = evaluate_disease_screening(inputs.recent_hourly_weather_72h)
    if screening.risk_level != "elevated":
        return []

    return [
        AdvisoryCandidate(
            rule_code="disease_screen_elevated",
            fingerprint=f"disease_screen:{inputs.parcel_id}:{inputs.farm_today.isoformat()}",
            parcel_id=inputs.parcel_id,
            severity="moderate",
            epistemic_badge="PROVISIONAL",
            data_kind="forecast",
            title=f"Elevated weather favorability screening on {inputs.parcel_name}",
            summary=(
                f"PROVISIONAL regional weather screen is elevated ({screening.matched_hours}h "
                f"warm high-humidity canopy hours; 48h precip "
                f"{screening.precip_48h_mm if screening.precip_48h_mm is not None else 0.0:.1f} mm) "
                f"across {screening.evaluated_hours} evaluated hours."
            ),
            recommended_action=(
                f"Scout lower and mid-canopy foliage on {inputs.parcel_name} for visible lesions "
                "or spore signs before deciding on any crop protection action."
            ),
            thresholds_json={
                **DISEASE_SCREENING_THRESHOLDS,
                "triggered_risk_level": "elevated",
                "source_method_version": DISEASE_SCREENING_METHOD_VERSION,
            },
            evidence_json={
                "parcel_id": str(inputs.parcel_id),
                "parcel_name": inputs.parcel_name,
                "local_date": inputs.farm_today.isoformat(),
                "risk_level": screening.risk_level,
                "matched_hours": screening.matched_hours,
                "evaluated_hours": screening.evaluated_hours,
                "precip_48h_mm": screening.precip_48h_mm,
                "deep_link_tab": "weather",
            },
            advisory_boundary_note=DISEASE_SCREENING_DISCLAIMER,
        )
    ]


def _evaluate_spray_window(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    if not inputs.forecast_hourly_48h:
        return []
    ordered_48h = sorted(inputs.forecast_hourly_48h, key=lambda h: h.observed_at)[:48]
    result = classify_hourly_spray_windows(ordered_48h)
    total_valid_hours = result.go_hours + result.caution_hours + result.avoid_hours
    if total_valid_hours < SPRAY_MIN_VALID_HOURS or result.go_hours >= SPRAY_CONSTRAINED_MAX_GO_HOURS:
        return []

    start_local_date = inputs.farm_today
    severity: Literal["info", "moderate", "high"] = (
        "moderate" if result.go_hours == 0 else "info"
    )
    return [
        AdvisoryCandidate(
            rule_code="spray_window_constrained",
            fingerprint=f"spray_window:{inputs.parcel_id}:{start_local_date.isoformat()}",
            parcel_id=inputs.parcel_id,
            severity=severity,
            epistemic_badge="ESTIMATED",
            data_kind="forecast",
            title=f"Limited spray workability over next 48h on {inputs.parcel_name}",
            summary=(
                f"Only {result.go_hours} Go hour(s) identified across {total_valid_hours} valid "
                f"forecast hours ({result.caution_hours} Caution, {result.avoid_hours} Avoid) due "
                "to wind, precipitation, or Delta-T thresholds."
            ),
            recommended_action=(
                f"Review hourly Delta-T and wind forecast on {inputs.parcel_name} before "
                "scheduling sprayer passes."
            ),
            thresholds_json={
                **SPRAY_WINDOW_THRESHOLDS,
                "min_valid_hours_required": SPRAY_MIN_VALID_HOURS,
                "max_go_hours_trigger": SPRAY_CONSTRAINED_MAX_GO_HOURS,
                "source_method_version": SPRAY_METHOD_VERSION,
            },
            evidence_json={
                "parcel_id": str(inputs.parcel_id),
                "parcel_name": inputs.parcel_name,
                "start_local_date": start_local_date.isoformat(),
                "total_valid_hours": total_valid_hours,
                "go_hours": result.go_hours,
                "caution_hours": result.caution_hours,
                "avoid_hours": result.avoid_hours,
                "unavailable_hours": result.unavailable_hours,
                "deep_link_tab": "weather",
            },
            advisory_boundary_note=SPRAY_BOUNDARY_NOTE,
        )
    ]


def _evaluate_observed_moisture(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    # Non-negotiable epistemic rule: NEVER trigger operational advisories from simulated sensors.
    latest_by_device: dict[uuid.UUID, ObservedMoistureInput] = {}
    for reading in inputs.sensor_readings_24h:
        if reading.data_kind != "observed":
            continue
        if reading.metric_code != "soil_moisture_pct":
            continue
        prev = latest_by_device.get(reading.device_id)
        if prev is None or reading.observed_at > prev.observed_at:
            latest_by_device[reading.device_id] = reading

    candidates: list[AdvisoryCandidate] = []
    for device_id, reading in sorted(latest_by_device.items(), key=lambda kv: str(kv[0])):
        val = round(float(reading.value), 2)
        if val >= OBSERVED_MOISTURE_MODERATE_PCT:
            continue
        severity: Literal["info", "moderate", "high"] = (
            "high" if val < OBSERVED_MOISTURE_HIGH_PCT else "moderate"
        )
        threshold_crossed = (
            OBSERVED_MOISTURE_HIGH_PCT
            if severity == "high"
            else OBSERVED_MOISTURE_MODERATE_PCT
        )
        candidates.append(
            AdvisoryCandidate(
                rule_code="observed_moisture_low",
                fingerprint=f"observed_moisture_low:{inputs.parcel_id}:{device_id}",
                parcel_id=inputs.parcel_id,
                severity=severity,
                epistemic_badge="MEASURED",
                data_kind="observed",
                title=f"Low observed soil moisture on {inputs.parcel_name}",
                summary=(
                    f"Physical probe {reading.device_name} ({reading.device_code}) recorded "
                    f"{val:.1f}% volumetric soil moisture at {reading.observed_at.isoformat()}, "
                    f"below the {threshold_crossed:.0f}% inspection threshold."
                ),
                recommended_action=(
                    f"Inspect probe {reading.device_code} on {inputs.parcel_name}, check soil "
                    "profile moisture manually, and verify irrigation line pressure."
                ),
                thresholds_json={
                    "moderate_below_pct": OBSERVED_MOISTURE_MODERATE_PCT,
                    "high_below_pct": OBSERVED_MOISTURE_HIGH_PCT,
                    "observed_value_pct": val,
                },
                evidence_json={
                    "parcel_id": str(inputs.parcel_id),
                    "parcel_name": inputs.parcel_name,
                    "device_id": str(device_id),
                    "device_code": reading.device_code,
                    "device_name": reading.device_name,
                    "soil_moisture_pct": val,
                    "observed_at": reading.observed_at.isoformat(),
                    "data_kind": "observed",
                    "deep_link_tab": "sensors",
                },
                advisory_boundary_note=OBSERVED_MOISTURE_BOUNDARY_NOTE,
            )
        )
    return candidates


def _evaluate_phi_guards(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    candidates: list[AdvisoryCandidate] = []
    for app in sorted(
        inputs.phi_applications,
        key=lambda a: (a.earliest_safe_harvest_date, str(a.application_log_id)),
    ):
        if app.earliest_safe_harvest_date < inputs.farm_today:
            continue
        days_remaining = (app.earliest_safe_harvest_date - inputs.farm_today).days
        severity: Literal["info", "moderate", "high"] = (
            "high" if days_remaining <= 3 else "moderate"
        )
        label = app.input_item_name or "recorded crop protection input"
        candidates.append(
            AdvisoryCandidate(
                rule_code="phi_active_guard",
                fingerprint=f"phi_guard:{inputs.parcel_id}:{app.application_log_id}",
                parcel_id=inputs.parcel_id,
                severity=severity,
                epistemic_badge="MEASURED",
                data_kind="observed",
                title=f"Active pre-harvest interval (PHI) on {inputs.parcel_name}",
                summary=(
                    f"{label} applied on {app.applied_local_date.isoformat()} has an active "
                    f"earliest safe harvest date of {app.earliest_safe_harvest_date.isoformat()} "
                    f"({days_remaining} day(s) remaining)."
                ),
                recommended_action=(
                    f"Hold harvest operations on {inputs.parcel_name} until "
                    f"{app.earliest_safe_harvest_date.isoformat()} and confirm physical label PHI."
                ),
                thresholds_json={
                    "earliest_safe_harvest_date": app.earliest_safe_harvest_date.isoformat(),
                    "farm_today": inputs.farm_today.isoformat(),
                    "days_remaining": days_remaining,
                },
                evidence_json={
                    "parcel_id": str(inputs.parcel_id),
                    "parcel_name": inputs.parcel_name,
                    "application_log_id": str(app.application_log_id),
                    "input_item_name": app.input_item_name,
                    "applied_local_date": app.applied_local_date.isoformat(),
                    "earliest_safe_harvest_date": app.earliest_safe_harvest_date.isoformat(),
                    "days_remaining": days_remaining,
                    "deep_link_tab": "operations",
                },
                advisory_boundary_note=PHI_BOUNDARY_NOTE,
            )
        )
    return candidates


def evaluate_parcel_advisory_rules(inputs: ParcelAdvisoryInputs) -> list[AdvisoryCandidate]:
    """Evaluate all 7 parcel-scoped deterministic advisory rules."""
    candidates: list[AdvisoryCandidate] = []
    candidates.extend(_evaluate_water_deficit(inputs))
    candidates.extend(_evaluate_spectral_drops(inputs))
    candidates.extend(_evaluate_disease_screen(inputs))
    candidates.extend(_evaluate_spray_window(inputs))
    candidates.extend(_evaluate_observed_moisture(inputs))
    candidates.extend(_evaluate_phi_guards(inputs))
    return candidates


def evaluate_inventory_stock_alerts(
    lots: Sequence[InventoryLotInput],
    *,
    farm_today: date,
) -> list[AdvisoryCandidate]:
    """Evaluate farm-wide inventory low-stock (<= 15%) and near-expiry (<= 14d) alerts."""
    expiry_cutoff = farm_today + timedelta(days=INVENTORY_EXPIRY_LOOKAHEAD_DAYS)
    candidates: list[AdvisoryCandidate] = []

    for lot in sorted(lots, key=lambda item: str(item.inventory_lot_id)):
        if lot.quantity_initial <= Decimal("0") or lot.quantity_remaining <= Decimal("0"):
            continue
        ratio = lot.quantity_remaining / lot.quantity_initial
        is_low_stock = ratio <= INVENTORY_LOW_RATIO
        is_expiring = lot.expires_at is not None and lot.expires_at <= expiry_cutoff
        if not is_low_stock and not is_expiring:
            continue

        is_expired = lot.expires_at is not None and lot.expires_at <= farm_today
        is_critical_stock = ratio <= INVENTORY_CRITICAL_RATIO
        severity: Literal["info", "moderate", "high"] = (
            "high" if (is_expired or is_critical_stock) else "moderate"
        )
        pct_remaining = round(float(ratio * Decimal("100")), 1)
        reasons: list[str] = []
        if is_low_stock:
            reasons.append(
                f"{lot.quantity_remaining} of {lot.quantity_initial} {lot.unit} remaining ({pct_remaining:.1f}%)"
            )
        if is_expiring and lot.expires_at is not None:
            if is_expired:
                reasons.append(f"expired on {lot.expires_at.isoformat()}")
            else:
                reasons.append(f"expires on {lot.expires_at.isoformat()}")

        candidates.append(
            AdvisoryCandidate(
                rule_code="inventory_stock_alert",
                fingerprint=f"inventory_lot:{lot.inventory_lot_id}",
                parcel_id=None,
                severity=severity,
                epistemic_badge="MEASURED",
                data_kind="observed",
                title=f"Inventory lot alert: {lot.input_item_name} ({lot.batch_code})",
                summary=f"Batch {lot.batch_code} of {lot.input_item_name}: {'; '.join(reasons)}.",
                recommended_action=(
                    f"Verify physical stock for batch {lot.batch_code} and plan replenishment or "
                    "proper disposal before upcoming field operations."
                ),
                thresholds_json={
                    "low_stock_ratio_threshold": float(INVENTORY_LOW_RATIO),
                    "expiry_lookahead_days": INVENTORY_EXPIRY_LOOKAHEAD_DAYS,
                    "remaining_ratio": round(float(ratio), 4),
                    "expires_at": lot.expires_at.isoformat() if lot.expires_at else None,
                },
                evidence_json={
                    "inventory_lot_id": str(lot.inventory_lot_id),
                    "input_item_name": lot.input_item_name,
                    "batch_code": lot.batch_code,
                    "unit": lot.unit,
                    "quantity_initial": str(lot.quantity_initial),
                    "quantity_remaining": str(lot.quantity_remaining),
                    "remaining_ratio": round(float(ratio), 4),
                    "expires_at": lot.expires_at.isoformat() if lot.expires_at else None,
                    "deep_link_path": "/app/operations",
                },
                advisory_boundary_note=INVENTORY_BOUNDARY_NOTE,
            )
        )
    return candidates


def evaluate_farm_advisory_rules(
    *,
    parcel_inputs: Sequence[ParcelAdvisoryInputs],
    inventory_lots: Sequence[InventoryLotInput],
    farm_today: date,
) -> list[AdvisoryCandidate]:
    """Evaluate all 8 deterministic advisory rules across a farm's parcels and inventory."""
    candidates: list[AdvisoryCandidate] = []
    for p_input in parcel_inputs:
        candidates.extend(evaluate_parcel_advisory_rules(p_input))
    candidates.extend(evaluate_inventory_stock_alerts(inventory_lots, farm_today=farm_today))
    return candidates
