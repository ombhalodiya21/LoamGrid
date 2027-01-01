# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from loamgrid_core.models.benchmarks import BenchmarkMetricCode

BENCHMARK_METHOD_VERSION = "cooperative-benchmark-v1.0"
CONSENT_VERSION = "benchmark-consent-v1.0"
MIN_COHORT_FARMS = 5

_QUARTILE_QUANT = Decimal("0.0001")
_TENTH_QUANT = Decimal("0.1")
_REGION_RE = re.compile(r"^[A-Z0-9_-]{2,64}$")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")

QuartileBand = Literal["below_p25", "p25_to_p50", "p50_to_p75", "above_p75"]

_MONETARY_METRICS: frozenset[BenchmarkMetricCode] = frozenset(
    {
        BenchmarkMetricCode.COST_PER_HA,
        BenchmarkMetricCode.GROSS_REVENUE_PER_HA,
        BenchmarkMetricCode.NET_MARGIN_PER_HA,
    }
)

_PHYSICAL_UNITS: dict[BenchmarkMetricCode, str] = {
    BenchmarkMetricCode.YIELD_T_HA: "t/ha",
    BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3: "kg/m3",
    BenchmarkMetricCode.IRRIGATION_MM_SEASON: "mm",
    BenchmarkMetricCode.APPLIED_N_KG_HA: "kg/ha",
    BenchmarkMetricCode.APPLIED_P2O5_KG_HA: "kg/ha",
    BenchmarkMetricCode.APPLIED_K2O_KG_HA: "kg/ha",
}

ConsentCategory = Literal["yield", "water_efficiency", "nutrients", "economics"]

_CONSENT_CATEGORIES: dict[BenchmarkMetricCode, ConsentCategory] = {
    BenchmarkMetricCode.YIELD_T_HA: "yield",
    BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3: "water_efficiency",
    BenchmarkMetricCode.IRRIGATION_MM_SEASON: "water_efficiency",
    BenchmarkMetricCode.APPLIED_N_KG_HA: "nutrients",
    BenchmarkMetricCode.APPLIED_P2O5_KG_HA: "nutrients",
    BenchmarkMetricCode.APPLIED_K2O_KG_HA: "nutrients",
    BenchmarkMetricCode.COST_PER_HA: "economics",
    BenchmarkMetricCode.GROSS_REVENUE_PER_HA: "economics",
    BenchmarkMetricCode.NET_MARGIN_PER_HA: "economics",
}


@dataclass(frozen=True, slots=True)
class QuartileSummary:
    """Privacy-preserving quartile distribution without min, max, or farm identifiers."""

    cohort_farm_count: int
    p25: Decimal
    p50: Decimal
    p75: Decimal
    iqr: Decimal


def _to_finite_decimal(value: Decimal | int | float | str) -> Decimal:
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    if not dec.is_finite():
        raise ValueError("Benchmark values must be finite numbers.")
    return dec


def normalize_crop_slug(crop_name: str) -> str:
    """Normalize a human crop name or slug into a safe lowercase snake slug."""
    cleaned = _NON_SLUG_RE.sub("_", crop_name.strip().lower()).strip("_")
    if not cleaned:
        raise ValueError("crop_name cannot be empty after normalization.")
    return cleaned[:80]


def normalize_region_code(region_code: str) -> str:
    """Normalize and validate an uppercase agro-region code (2..64 chars)."""
    cleaned = region_code.strip().upper().replace(" ", "_")
    if not _REGION_RE.fullmatch(cleaned):
        raise ValueError(
            "region_code must be 2 to 64 characters of A-Z, 0-9, '-' or '_'."
        )
    return cleaned


def format_cohort_size_band(farm_count: int) -> str:
    """Return a bucketed cohort size label to harden against differencing attacks."""
    if farm_count < MIN_COHORT_FARMS:
        raise ValueError(
            f"Cohort farm count ({farm_count}) is below minimum anonymity threshold ({MIN_COHORT_FARMS})."
        )
    if farm_count <= 9:
        return "5-9 farms"
    if farm_count <= 24:
        return "10-24 farms"
    if farm_count <= 49:
        return "25-49 farms"
    return "50+ farms"


def is_monetary_metric(metric_code: BenchmarkMetricCode) -> bool:
    """Return True if metric_code is a currency-denominated economic indicator."""
    return metric_code in _MONETARY_METRICS


def metric_unit(metric_code: BenchmarkMetricCode, currency_code: str = "N/A") -> str:
    """Return canonical unit label for physical or currency-isolated economic metrics."""
    if is_monetary_metric(metric_code):
        code = currency_code.strip().upper()
        if not code or code == "N/A":
            raise ValueError("Monetary benchmark metrics require a valid ISO-4217 currency_code.")
        return f"{code}/ha"
    return _PHYSICAL_UNITS[metric_code]


def metric_consent_category(metric_code: BenchmarkMetricCode) -> ConsentCategory:
    """Return the opt-in consent category controlling sharing for metric_code."""
    return _CONSENT_CATEGORIES[metric_code]


def _percentile_cont_decimal(sorted_vals: list[Decimal], p: Decimal) -> Decimal:
    """Compute PostgreSQL PERCENTILE_CONT(p) linear interpolation using exact Decimal math."""
    n = len(sorted_vals)
    idx = p * Decimal(n - 1)
    lo = int(idx)
    hi = min(lo + 1, n - 1)
    frac = idx - Decimal(lo)
    interpolated = sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac
    return interpolated.quantize(_QUARTILE_QUANT, rounding=ROUND_HALF_UP)


def compute_decimal_quartiles(
    farm_values: Mapping[uuid.UUID, Decimal],
    min_k: int = MIN_COHORT_FARMS,
) -> QuartileSummary | None:
    """Compute continuous quartiles keyed strictly by distinct farm_id (1 farm = 1 vote).

    Returns None when len(farm_values) < min_k. Never computes or exposes min/max.
    """
    if min_k < MIN_COHORT_FARMS:
        raise ValueError(f"min_k must be at least {MIN_COHORT_FARMS}.")
    if len(farm_values) < min_k:
        return None

    sorted_vals = sorted(_to_finite_decimal(val) for val in farm_values.values())
    p25 = _percentile_cont_decimal(sorted_vals, Decimal("0.25"))
    p50 = _percentile_cont_decimal(sorted_vals, Decimal("0.50"))
    p75 = _percentile_cont_decimal(sorted_vals, Decimal("0.75"))
    iqr = (p75 - p25).quantize(_QUARTILE_QUANT, rounding=ROUND_HALF_UP)

    return QuartileSummary(
        cohort_farm_count=len(sorted_vals),
        p25=p25,
        p50=p50,
        p75=p75,
        iqr=iqr,
    )


def classify_quartile_band(
    farm_value: Decimal,
    p25: Decimal,
    p50: Decimal,
    p75: Decimal,
) -> QuartileBand:
    """Classify a single farm's metric value relative to cohort quartiles."""
    val = _to_finite_decimal(farm_value)
    q25 = _to_finite_decimal(p25)
    q50 = _to_finite_decimal(p50)
    q75 = _to_finite_decimal(p75)

    if val < q25:
        return "below_p25"
    if val < q50:
        return "p25_to_p50"
    if val <= q75:
        return "p50_to_p75"
    return "above_p75"


def coarsen_fraction_to_tenth(value: float | Decimal) -> float:
    """Round a [0, 1] fraction to the nearest 0.1 so small cohort denominators cannot leak."""
    dec = _to_finite_decimal(value)
    if dec < Decimal("0"):
        dec = Decimal("0")
    elif dec > Decimal("1"):
        dec = Decimal("1")
    return float(dec.quantize(_TENTH_QUANT, rounding=ROUND_HALF_UP))


def coarsen_calibrated_fraction(calibrated_count: int, total_count: int) -> float:
    """Compute calibrated_farm_fraction rounded cleanly to the nearest 0.1 (ROUND_HALF_UP)."""
    if total_count <= 0:
        raise ValueError("total_count must be positive.")
    return coarsen_fraction_to_tenth(Decimal(calibrated_count) / Decimal(total_count))
