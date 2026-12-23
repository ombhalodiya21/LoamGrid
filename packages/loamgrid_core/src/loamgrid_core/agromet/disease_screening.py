# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from loamgrid_core.agromet.spray_windows import HourlySprayInput

DISEASE_SCREENING_METHOD_VERSION = "disease-screen-v1.0"
DISEASE_SCREENING_DISCLAIMER = (
    "Uncalibrated regional weather screening rule — indicates conditions worth scouting, "
    "not a validated disease forecast or diagnosis."
)

DISEASE_SCREENING_THRESHOLDS: dict[str, float] = {
    "fungal_rh_min_pct": 85.0,
    "fungal_temp_min_c": 15.0,
    "fungal_temp_max_c": 28.0,
    "fungal_moderate_hours": 6.0,
    "fungal_elevated_hours": 14.0,
    "rain_splash_window_hours": 48.0,
    "rain_splash_precip_min_mm": 10.0,
    "rain_splash_temp_min_c": 12.0,
    "rain_splash_temp_max_c": 26.0,
    "min_valid_hours_required": 12.0,
}

DiseaseRiskLevel = Literal["low", "moderate", "elevated", "insufficient_inputs"]


@dataclass(frozen=True, slots=True)
class DiseaseScreeningRuleMatch:
    """Evaluated status of an individual weather favorability screening rule."""

    rule_id: str
    label: str
    triggered: bool
    observed_value: float | None
    threshold_summary: str


@dataclass(frozen=True, slots=True)
class DiseaseScreeningResult:
    """Uncalibrated weather-favorability screening output (always PROVISIONAL)."""

    risk_level: DiseaseRiskLevel
    matched_hours: int
    evaluated_hours: int
    precip_48h_mm: float | None
    thresholds_used: dict[str, float]
    rules: list[DiseaseScreeningRuleMatch]
    epistemic_badge: str
    disclaimer: str
    missing_inputs: list[str]
    method_version: str = DISEASE_SCREENING_METHOD_VERSION


def evaluate_disease_screening(
    hourly_inputs: Sequence[HourlySprayInput],
) -> DiseaseScreeningResult:
    """Evaluate uncalibrated foliar humidity & rain-splash screening rules over up to 72h."""
    cfg = DISEASE_SCREENING_THRESHOLDS
    ordered = sorted(hourly_inputs, key=lambda h: h.observed_at)[:72]

    valid_temp_rh = [
        h for h in ordered if h.temp_c is not None and h.rh_pct is not None
    ]
    evaluated_hours = len(valid_temp_rh)

    if evaluated_hours < int(cfg["min_valid_hours_required"]):
        return DiseaseScreeningResult(
            risk_level="insufficient_inputs",
            matched_hours=0,
            evaluated_hours=evaluated_hours,
            precip_48h_mm=None,
            thresholds_used=dict(cfg),
            rules=[],
            epistemic_badge="PROVISIONAL",
            disclaimer=DISEASE_SCREENING_DISCLAIMER,
            missing_inputs=["hourly_weather_72h"],
            method_version=DISEASE_SCREENING_METHOD_VERSION,
        )

    matched_hours = sum(
        1
        for h in valid_temp_rh
        if h.rh_pct is not None
        and h.temp_c is not None
        and h.rh_pct >= cfg["fungal_rh_min_pct"]
        and cfg["fungal_temp_min_c"] <= h.temp_c <= cfg["fungal_temp_max_c"]
    )

    window_48 = ordered[: int(cfg["rain_splash_window_hours"])]
    precip_vals = [h.precip_mm for h in window_48 if h.precip_mm is not None]
    temp_vals_48 = [h.temp_c for h in window_48 if h.temp_c is not None]
    precip_48h_mm: float | None = round(sum(precip_vals), 2) if precip_vals else None
    mean_temp_48h = (
        (sum(temp_vals_48) / len(temp_vals_48)) if temp_vals_48 else None
    )

    rain_splash_triggered = (
        precip_48h_mm is not None
        and mean_temp_48h is not None
        and precip_48h_mm >= cfg["rain_splash_precip_min_mm"]
        and cfg["rain_splash_temp_min_c"] <= mean_temp_48h <= cfg["rain_splash_temp_max_c"]
    )

    fungal_triggered = matched_hours >= int(cfg["fungal_moderate_hours"])

    rules = [
        DiseaseScreeningRuleMatch(
            rule_id="foliar_fungal_humidity_window",
            label="Warm high-humidity canopy window (RH >= 85%, 15-28 C)",
            triggered=fungal_triggered,
            observed_value=float(matched_hours),
            threshold_summary=(
                f"Moderate >= {int(cfg['fungal_moderate_hours'])}h, "
                f"Elevated >= {int(cfg['fungal_elevated_hours'])}h"
            ),
        ),
        DiseaseScreeningRuleMatch(
            rule_id="rain_splash_risk",
            label="48h rain-splash favorability (Precip >= 10 mm, mean 12-26 C)",
            triggered=rain_splash_triggered,
            observed_value=precip_48h_mm,
            threshold_summary=(
                f"Precip >= {cfg['rain_splash_precip_min_mm']} mm over 48h "
                f"at {cfg['rain_splash_temp_min_c']}-{cfg['rain_splash_temp_max_c']} C"
            ),
        ),
    ]

    if matched_hours >= int(cfg["fungal_elevated_hours"]) or (
        rain_splash_triggered and fungal_triggered
    ):
        risk_level: DiseaseRiskLevel = "elevated"
    elif fungal_triggered or rain_splash_triggered:
        risk_level = "moderate"
    else:
        risk_level = "low"

    return DiseaseScreeningResult(
        risk_level=risk_level,
        matched_hours=matched_hours,
        evaluated_hours=evaluated_hours,
        precip_48h_mm=precip_48h_mm,
        thresholds_used=dict(cfg),
        rules=rules,
        epistemic_badge="PROVISIONAL",
        disclaimer=DISEASE_SCREENING_DISCLAIMER,
        missing_inputs=[],
        method_version=DISEASE_SCREENING_METHOD_VERSION,
    )
