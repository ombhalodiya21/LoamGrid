# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from loamgrid_core.benchmarks.quartiles import (
    BENCHMARK_METHOD_VERSION,
    MIN_COHORT_FARMS,
    classify_quartile_band,
    coarsen_calibrated_fraction,
    coarsen_fraction_to_tenth,
    compute_decimal_quartiles,
    format_cohort_size_band,
    is_monetary_metric,
    normalize_crop_slug,
    normalize_region_code,
)
from loamgrid_core.models.benchmarks import BenchmarkMetricCode


def _make_farm_map(values: list[str]) -> dict[uuid.UUID, Decimal]:
    return {uuid.uuid4(): Decimal(v) for v in values}


def test_decimal_quartiles_suppressed_under_k5() -> None:
    for n in (0, 1, 2, 3, 4):
        farm_map = _make_farm_map([str(i + 1) for i in range(n)])
        assert compute_decimal_quartiles(farm_map) is None

    with pytest.raises(ValueError):
        compute_decimal_quartiles(_make_farm_map(["1", "2", "3", "4"]), min_k=4)


def test_decimal_quartiles_exact_postgresql_percentile_cont_interpolation() -> None:
    # 5 sorted values: [1.0, 2.0, 3.0, 4.0, 5.0] -> idx=(n-1)*p -> 1.0, 2.0, 3.0 -> p25=2.0, p50=3.0, p75=4.0
    q5 = compute_decimal_quartiles(_make_farm_map(["5.0", "1.0", "4.0", "2.0", "3.0"]))
    assert q5 is not None
    assert q5.cohort_farm_count == 5
    assert q5.p25 == Decimal("2.0000")
    assert q5.p50 == Decimal("3.0000")
    assert q5.p75 == Decimal("4.0000")
    assert q5.iqr == Decimal("2.0000")
    assert not hasattr(q5, "min")
    assert not hasattr(q5, "max")

    # 6 sorted values: [10, 20, 30, 40, 50, 60]
    # p25: idx=1.25 -> 20 + 0.25*(30-20) = 22.5000
    # p50: idx=2.50 -> 30 + 0.50*(40-30) = 35.0000
    # p75: idx=3.75 -> 40 + 0.75*(50-40) = 47.5000
    q6 = compute_decimal_quartiles(_make_farm_map(["60", "10", "40", "20", "50", "30"]))
    assert q6 is not None
    assert q6.p25 == Decimal("22.5000")
    assert q6.p50 == Decimal("35.0000")
    assert q6.p75 == Decimal("47.5000")
    assert q6.iqr == Decimal("25.0000")

    # 7 sorted values: [1.11, 2.22, 3.33, 4.44, 5.55, 6.66, 7.77]
    # idx = 6*0.25=1.5 -> (2.22+3.33)/2 = 2.7750
    # idx = 6*0.50=3.0 -> 4.4400
    # idx = 6*0.75=4.5 -> (5.55+6.66)/2 = 6.1050
    q7 = compute_decimal_quartiles(
        _make_farm_map(["7.77", "1.11", "4.44", "2.22", "6.66", "3.33", "5.55"])
    )
    assert q7 is not None
    assert q7.p25 == Decimal("2.7750")
    assert q7.p50 == Decimal("4.4400")
    assert q7.p75 == Decimal("6.1050")
    assert q7.iqr == Decimal("3.3300")

    # 10 sorted values: [1..10]
    # p25: idx=2.25 -> 3.2500; p50: idx=4.5 -> 5.5000; p75: idx=6.75 -> 7.7500
    q10 = compute_decimal_quartiles(
        _make_farm_map(["10", "3", "7", "1", "9", "5", "2", "8", "4", "6"])
    )
    assert q10 is not None
    assert q10.p25 == Decimal("3.2500")
    assert q10.p50 == Decimal("5.5000")
    assert q10.p75 == Decimal("7.7500")
    assert q10.iqr == Decimal("4.5000")


def test_format_cohort_size_band_and_rejects_under_k5() -> None:
    for invalid in (0, 1, 2, 3, 4):
        with pytest.raises(ValueError):
            format_cohort_size_band(invalid)

    assert format_cohort_size_band(5) == "5-9 farms"
    assert format_cohort_size_band(9) == "5-9 farms"
    assert format_cohort_size_band(10) == "10-24 farms"
    assert format_cohort_size_band(24) == "10-24 farms"
    assert format_cohort_size_band(25) == "25-49 farms"
    assert format_cohort_size_band(49) == "25-49 farms"
    assert format_cohort_size_band(50) == "50+ farms"
    assert format_cohort_size_band(120) == "50+ farms"


def test_classify_quartile_band_and_helpers() -> None:
    p25 = Decimal("2.0000")
    p50 = Decimal("4.0000")
    p75 = Decimal("6.0000")

    assert classify_quartile_band(Decimal("1.9999"), p25, p50, p75) == "below_p25"
    assert classify_quartile_band(Decimal("2.0000"), p25, p50, p75) == "p25_to_p50"
    assert classify_quartile_band(Decimal("3.9999"), p25, p50, p75) == "p25_to_p50"
    assert classify_quartile_band(Decimal("4.0000"), p25, p50, p75) == "p50_to_p75"
    assert classify_quartile_band(Decimal("6.0000"), p25, p50, p75) == "p50_to_p75"
    assert classify_quartile_band(Decimal("6.0001"), p25, p50, p75) == "above_p75"

    # Degenerate equal quartiles classify cleanly as median band
    assert (
        classify_quartile_band(
            Decimal("5.0"), Decimal("5.0"), Decimal("5.0"), Decimal("5.0")
        )
        == "p50_to_p75"
    )

    assert normalize_crop_slug("Winter Wheat ") == "winter_wheat"
    assert normalize_crop_slug("Rice (Paddy)") == "rice_paddy"
    assert normalize_region_code(" in-gj ") == "IN-GJ"
    assert normalize_region_code("national") == "NATIONAL"
    assert MIN_COHORT_FARMS == 5
    assert BENCHMARK_METHOD_VERSION == "cooperative-benchmark-v1.0"

    assert is_monetary_metric(BenchmarkMetricCode.COST_PER_HA) is True
    assert is_monetary_metric(BenchmarkMetricCode.GROSS_REVENUE_PER_HA) is True
    assert is_monetary_metric(BenchmarkMetricCode.NET_MARGIN_PER_HA) is True
    assert is_monetary_metric(BenchmarkMetricCode.YIELD_T_HA) is False
    assert is_monetary_metric(BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3) is False


def test_coarsen_calibrated_fraction_hides_exact_denominator() -> None:
    assert coarsen_calibrated_fraction(0, 5) == 0.0
    assert coarsen_calibrated_fraction(1, 5) == 0.2
    assert coarsen_calibrated_fraction(1, 6) == 0.2
    assert coarsen_calibrated_fraction(2, 6) == 0.3
    assert coarsen_calibrated_fraction(3, 7) == 0.4
    assert coarsen_calibrated_fraction(5, 5) == 1.0
    assert coarsen_fraction_to_tenth(Decimal("0.1667")) == 0.2
    assert coarsen_fraction_to_tenth(Decimal("0.25")) == 0.3

    with pytest.raises(ValueError):
        coarsen_calibrated_fraction(1, 0)
