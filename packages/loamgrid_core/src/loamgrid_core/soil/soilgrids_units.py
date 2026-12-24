# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

SOILGRIDS_METHOD_VERSION = "soilgrids-v2-parse-v1.0"
# ISRIC SoilGrids v2.0 uncertainty is always (Q0.95 - Q0.05) / Q0.50 * 10 (dimensionless * 10),
# regardless of the property's d_factor (e.g., bdod and nitrogen use d_factor=100 for values).
SOILGRIDS_UNCERTAINTY_D_FACTOR = 10.0


@dataclass(frozen=True, slots=True)
class SoilGridsPropertySpec:
    """Conversion specification from ISRIC SoilGrids v2.0 mapped units to conventional units."""

    property_code: str
    label: str
    mapped_unit: str
    conventional_unit: str
    d_factor: float


SOILGRIDS_PROPERTY_SPECS: dict[str, SoilGridsPropertySpec] = {
    "phh2o": SoilGridsPropertySpec(
        property_code="phh2o",
        label="Soil pH (H2O)",
        mapped_unit="pHx10",
        conventional_unit="pH",
        d_factor=10.0,
    ),
    "soc": SoilGridsPropertySpec(
        property_code="soc",
        label="Soil Organic Carbon",
        mapped_unit="dg/kg",
        conventional_unit="g/kg",
        d_factor=10.0,
    ),
    "nitrogen": SoilGridsPropertySpec(
        property_code="nitrogen",
        label="Total Nitrogen",
        mapped_unit="cg/kg",
        conventional_unit="g/kg",
        d_factor=100.0,
    ),
    "clay": SoilGridsPropertySpec(
        property_code="clay",
        label="Clay Fraction",
        mapped_unit="g/kg",
        conventional_unit="%",
        d_factor=10.0,
    ),
    "sand": SoilGridsPropertySpec(
        property_code="sand",
        label="Sand Fraction",
        mapped_unit="g/kg",
        conventional_unit="%",
        d_factor=10.0,
    ),
    "silt": SoilGridsPropertySpec(
        property_code="silt",
        label="Silt Fraction",
        mapped_unit="g/kg",
        conventional_unit="%",
        d_factor=10.0,
    ),
    "bdod": SoilGridsPropertySpec(
        property_code="bdod",
        label="Bulk Density",
        mapped_unit="cg/cm3",
        conventional_unit="g/cm3",
        d_factor=100.0,
    ),
    "cec": SoilGridsPropertySpec(
        property_code="cec",
        label="Cation Exchange Capacity",
        mapped_unit="mmol(c)/kg",
        conventional_unit="cmol(c)/kg",
        d_factor=10.0,
    ),
}

SOILGRIDS_DEPTHS: tuple[tuple[str, int, int], ...] = (
    ("0-5cm", 0, 5),
    ("5-15cm", 5, 15),
    ("15-30cm", 15, 30),
    ("30-60cm", 30, 60),
    ("60-100cm", 60, 100),
    ("100-200cm", 100, 200),
)


@dataclass(frozen=True, slots=True)
class ParsedSoilEstimate:
    """Normalized SoilGrids v2.0 property-depth cell in conventional agronomic units."""

    property_code: str
    depth_label: str
    depth_top_cm: int
    depth_bottom_cm: int
    mean_value: float | None
    q05_value: float | None
    q50_value: float | None
    q95_value: float | None
    uncertainty_value: float | None
    unit: str
    mapped_unit: str
    conversion_factor: float
    status: Literal["available", "unavailable_masked"]


def _convert_mapped(raw_val: object, d_factor: float) -> float | None:
    if raw_val is None or isinstance(raw_val, bool):
        return None
    try:
        num = float(raw_val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num / d_factor, 4)


def parse_soilgrids_v2_payload(payload: dict[str, Any]) -> list[ParsedSoilEstimate]:
    """Parse ISRIC SoilGrids v2.0 REST response into 48 conventional property-depth records."""
    properties_block = payload.get("properties")
    layers = properties_block.get("layers") if isinstance(properties_block, dict) else None
    layer_by_name: dict[str, dict[str, dict[str, Any]]] = {}

    if isinstance(layers, list):
        for layer in layers:
            if not isinstance(layer, dict):
                continue
            prop_name = str(layer.get("name") or "").strip().lower()
            if prop_name not in SOILGRIDS_PROPERTY_SPECS:
                continue
            depth_map: dict[str, dict[str, Any]] = {}
            raw_depths = layer.get("depths")
            if isinstance(raw_depths, list):
                for depth_entry in raw_depths:
                    if not isinstance(depth_entry, dict):
                        continue
                    label = str(depth_entry.get("label") or "").strip()
                    values = depth_entry.get("values")
                    if label and isinstance(values, dict):
                        depth_map[label] = values
            layer_by_name[prop_name] = depth_map

    results: list[ParsedSoilEstimate] = []
    for prop_code, spec in SOILGRIDS_PROPERTY_SPECS.items():
        prop_depths = layer_by_name.get(prop_code, {})
        for depth_label, top_cm, bottom_cm in SOILGRIDS_DEPTHS:
            raw_vals = prop_depths.get(depth_label)
            if not isinstance(raw_vals, dict):
                results.append(
                    ParsedSoilEstimate(
                        property_code=prop_code,
                        depth_label=depth_label,
                        depth_top_cm=top_cm,
                        depth_bottom_cm=bottom_cm,
                        mean_value=None,
                        q05_value=None,
                        q50_value=None,
                        q95_value=None,
                        uncertainty_value=None,
                        unit=spec.conventional_unit,
                        mapped_unit=spec.mapped_unit,
                        conversion_factor=spec.d_factor,
                        status="unavailable_masked",
                    )
                )
                continue

            mean_val = _convert_mapped(raw_vals.get("mean"), spec.d_factor)
            q05_val = _convert_mapped(raw_vals.get("Q0.05"), spec.d_factor)
            raw_q50 = raw_vals.get("Q0.5") if "Q0.5" in raw_vals else raw_vals.get("Q0.50")
            q50_val = _convert_mapped(raw_q50, spec.d_factor)
            q95_val = _convert_mapped(raw_vals.get("Q0.95"), spec.d_factor)
            unc_val = _convert_mapped(
                raw_vals.get("uncertainty"), SOILGRIDS_UNCERTAINTY_D_FACTOR
            )

            if mean_val is None:
                results.append(
                    ParsedSoilEstimate(
                        property_code=prop_code,
                        depth_label=depth_label,
                        depth_top_cm=top_cm,
                        depth_bottom_cm=bottom_cm,
                        mean_value=None,
                        q05_value=None,
                        q50_value=None,
                        q95_value=None,
                        uncertainty_value=None,
                        unit=spec.conventional_unit,
                        mapped_unit=spec.mapped_unit,
                        conversion_factor=spec.d_factor,
                        status="unavailable_masked",
                    )
                )
            else:
                results.append(
                    ParsedSoilEstimate(
                        property_code=prop_code,
                        depth_label=depth_label,
                        depth_top_cm=top_cm,
                        depth_bottom_cm=bottom_cm,
                        mean_value=mean_val,
                        q05_value=q05_val,
                        q50_value=q50_val,
                        q95_value=q95_val,
                        uncertainty_value=unc_val,
                        unit=spec.conventional_unit,
                        mapped_unit=spec.mapped_unit,
                        conversion_factor=spec.d_factor,
                        status="available",
                    )
                )

    return results


def classify_usda_soil_texture(
    clay_pct: float | None,
    sand_pct: float | None,
    silt_pct: float | None,
) -> str | None:
    """Classify USDA soil texture class from clay/sand/silt percentages or return None."""
    if clay_pct is None or sand_pct is None or silt_pct is None:
        return None
    if not (math.isfinite(clay_pct) and math.isfinite(sand_pct) and math.isfinite(silt_pct)):
        return None
    if clay_pct < 0.0 or sand_pct < 0.0 or silt_pct < 0.0:
        return None

    total = clay_pct + sand_pct + silt_pct
    if total < 97.0 or total > 103.0 or total <= 0.0:
        return None

    # Normalize minor rounding drift within [97, 103] to 100.0%
    scale = 100.0 / total
    clay = clay_pct * scale
    sand = sand_pct * scale
    silt = silt_pct * scale

    if (silt + 1.5 * clay) < 15.0:
        return "Sand"
    if (silt + 1.5 * clay) >= 15.0 and (silt + 2.0 * clay) < 30.0:
        return "Loamy Sand"
    if (
        (7.0 <= clay < 20.0 and sand > 52.0 and (silt + 2.0 * clay) >= 30.0)
        or (clay < 7.0 and silt < 50.0 and (silt + 2.0 * clay) >= 30.0)
    ):
        return "Sandy Loam"
    if 7.0 <= clay < 27.0 and 28.0 <= silt < 50.0 and sand <= 52.0:
        return "Loam"
    if (silt >= 50.0 and 12.0 <= clay < 27.0) or (50.0 <= silt < 80.0 and clay < 12.0):
        return "Silt Loam"
    if silt >= 80.0 and clay < 12.0:
        return "Silt"
    if 20.0 <= clay < 35.0 and silt < 28.0 and sand > 45.0:
        return "Sandy Clay Loam"
    if 27.0 <= clay < 40.0 and 20.0 < sand <= 45.0:
        return "Clay Loam"
    if 27.0 <= clay < 40.0 and sand <= 20.0:
        return "Silty Clay Loam"
    if clay >= 35.0 and sand >= 45.0:
        return "Sandy Clay"
    if clay >= 40.0 and silt >= 40.0:
        return "Silty Clay"
    return "Clay"
