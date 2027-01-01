# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from loamgrid_core.analytics.rollups import (
    RotationSeasonPoint,
    _build_rollup_economics,
    analyze_parcel_crop_rotation,
    compute_trapezoidal_integrated_ndvi,
    compute_water_use_efficiency,
    compute_yoy_delta,
    infer_crop_family,
)
from loamgrid_core.models.analytics import CropRotationFamily
from loamgrid_core.operations.accounting import CostLedgerInput, HarvestLedgerInput


def test_decimal_water_use_efficiency_and_null_guards() -> None:
    # 5,000 kg over 1.0 ha with 300 mm effective precip + 200 mm irrigation = 5,000 m3 -> 1.0000 kg/m3
    wue = compute_water_use_efficiency(
        Decimal("5000.00"),
        Decimal("300.00"),
        Decimal("200.00"),
        Decimal("1.0000"),
    )
    assert wue == Decimal("1.0000")

    # Non-trivial precision
    wue_2 = compute_water_use_efficiency(
        Decimal("9000.00"),
        Decimal("250.00"),
        Decimal("150.00"),
        Decimal("2.0000"),
    )
    # 9000 / (400 * 10 * 2) = 9000 / 8000 = 1.1250
    assert wue_2 == Decimal("1.1250")

    # Zero water or missing harvest returns None cleanly
    assert (
        compute_water_use_efficiency(None, Decimal("300"), Decimal("200"), Decimal("1.0"))
        is None
    )
    assert (
        compute_water_use_efficiency(Decimal("5000"), Decimal("0"), Decimal("0"), Decimal("1.0"))
        is None
    )
    assert (
        compute_water_use_efficiency(Decimal("5000"), None, None, Decimal("1.0"))
        is None
    )


def test_trapezoidal_integrated_ndvi_ready_scenes_only() -> None:
    # 3 ready scenes: Jan 1 (0.20), Jan 11 (0.60), Jan 21 (0.40) -> intermediate cloudy scene excluded
    # Segment 1 (10 days): (0.20 + 0.60) / 2 * 10 = 4.0
    # Segment 2 (10 days): (0.60 + 0.40) / 2 * 10 = 5.0
    # Total = 9.0 NDVI-days
    ready_points = [
        (date(2026, 1, 21), 0.40),
        (date(2026, 1, 1), 0.20),
        (date(2026, 1, 11), 0.60),
    ]
    assert compute_trapezoidal_integrated_ndvi(ready_points) == 9.0

    # < 2 ready scenes returns None
    assert compute_trapezoidal_integrated_ndvi([(date(2026, 1, 1), 0.5)]) is None
    assert compute_trapezoidal_integrated_ndvi([]) is None


def test_mixed_currency_isolation_and_cost_only_missing_revenue() -> None:
    costs = [
        CostLedgerInput(category="seed", amount=Decimal("12000.00"), currency_code="INR"),
        CostLedgerInput(category="fertilizer", amount=Decimal("8000.00"), currency_code="INR"),
    ]
    harvests = [
        # Priced in USD while costs are in INR -> currencies MUST NOT blend
        HarvestLedgerInput(
            harvested_area_ha=Decimal("2.0000"),
            effective_quantity_kg=Decimal("8000.00"),
            sale_price_per_kg=Decimal("0.3000"),
            gross_revenue=Decimal("2400.00"),
            currency_code="USD",
        ),
    ]
    econ = _build_rollup_economics(
        cur_costs=costs,
        cur_harvests=harvests,
        parcel_area_ha=Decimal("2.0000"),
    )
    by_cur = {item["currency_code"]: item for item in econ}
    assert set(by_cur.keys()) == {"INR", "USD"}
    assert by_cur["INR"]["direct_cost"] == "20000.00"
    assert by_cur["INR"]["gross_revenue"] is None
    assert by_cur["INR"]["net_margin"] is None
    assert by_cur["INR"]["economics_status"] == "cost_only_missing_revenue"

    assert by_cur["USD"]["gross_revenue"] == "2400.00"
    assert by_cur["USD"]["net_margin"] is None
    assert by_cur["USD"]["economics_status"] == "revenue_only_missing_cost"

    # Unpriced harvest with INR costs -> cost_only_missing_revenue and net_margin == None
    econ_unpriced = _build_rollup_economics(
        cur_costs=costs,
        cur_harvests=[
            HarvestLedgerInput(
                harvested_area_ha=Decimal("2.0000"),
                effective_quantity_kg=Decimal("8000.00"),
                sale_price_per_kg=None,
                gross_revenue=None,
                currency_code=None,
            )
        ],
        parcel_area_ha=Decimal("2.0000"),
    )
    assert len(econ_unpriced) == 1
    assert econ_unpriced[0]["currency_code"] == "INR"
    assert econ_unpriced[0]["economics_status"] == "cost_only_missing_revenue"
    assert econ_unpriced[0]["net_margin"] is None


def test_crop_rotation_streak_analyzer_and_family_mapping() -> None:
    assert infer_crop_family("winter_wheat") == CropRotationFamily.CEREAL
    assert infer_crop_family("soybean") == CropRotationFamily.LEGUME
    assert infer_crop_family("groundnut") == CropRotationFamily.LEGUME
    assert infer_crop_family("sunflower") == CropRotationFamily.OILSEED
    assert infer_crop_family("cotton") == CropRotationFamily.FIBER
    assert infer_crop_family("potato") == CropRotationFamily.ROOT_TUBER
    assert infer_crop_family("tomato") == CropRotationFamily.VEGETABLE

    # 2024 Wheat -> 2025 Wheat -> 2026 Soybean -> 2-season Wheat streak
    rot_streak = analyze_parcel_crop_rotation(
        [
            RotationSeasonPoint(
                season_id=uuid.uuid4(),
                season_year=2026,
                crop_name="Soybean",
                crop_slug="soybean",
                crop_family=CropRotationFamily.LEGUME,
            ),
            RotationSeasonPoint(
                season_id=uuid.uuid4(),
                season_year=2024,
                crop_name="Wheat",
                crop_slug="wheat",
                crop_family=CropRotationFamily.CEREAL,
            ),
            RotationSeasonPoint(
                season_id=uuid.uuid4(),
                season_year=2025,
                crop_name="Wheat",
                crop_slug="wheat",
                crop_family=CropRotationFamily.CEREAL,
            ),
        ]
    )
    assert rot_streak.consecutive_same_crop_count == 2
    assert len(rot_streak.streaks) == 1
    assert rot_streak.streaks[0].crop_slug == "wheat"
    assert rot_streak.streaks[0].season_count == 2
    assert "Same crop (Wheat) recorded for 2 consecutive seasons" in rot_streak.observations[0]

    # 2024 Cotton -> 2025 Groundnut -> 2026 Wheat -> 0 consecutive streaks
    rot_clean = analyze_parcel_crop_rotation(
        [
            RotationSeasonPoint(
                season_id=uuid.uuid4(),
                season_year=2024,
                crop_name="Cotton",
                crop_slug="cotton",
                crop_family=CropRotationFamily.FIBER,
            ),
            RotationSeasonPoint(
                season_id=uuid.uuid4(),
                season_year=2025,
                crop_name="Groundnut",
                crop_slug="groundnut",
                crop_family=CropRotationFamily.LEGUME,
            ),
            RotationSeasonPoint(
                season_id=uuid.uuid4(),
                season_year=2026,
                crop_name="Wheat",
                crop_slug="wheat",
                crop_family=CropRotationFamily.CEREAL,
            ),
        ]
    )
    assert rot_clean.consecutive_same_crop_count == 0
    assert rot_clean.streaks == []
    assert rot_clean.observations == []


def test_yoy_delta_math() -> None:
    d = compute_yoy_delta(Decimal("6.0000"), Decimal("5.0000"))
    assert d is not None
    assert d["absolute_delta"] == Decimal("1.0000")
    assert d["pct_delta"] == Decimal("20.00")

    assert compute_yoy_delta(None, Decimal("5.0")) is None
    assert compute_yoy_delta(Decimal("5.0"), None) is None

    zero_prev = compute_yoy_delta(Decimal("5.0"), Decimal("0"))
    assert zero_prev is not None
    assert zero_prev["absolute_delta"] == Decimal("5.0000")
    assert zero_prev["pct_delta"] is None
