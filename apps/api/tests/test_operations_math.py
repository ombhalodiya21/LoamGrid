# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from loamgrid_core.operations.accounting import (
    CostLedgerInput,
    HarvestLedgerInput,
    compute_applied_npk_kg_ha,
    compute_currency_economics_summary,
    compute_irrigation_mm,
    compute_moisture_adjusted_weight,
    quantize_money,
    quantize_qty,
    to_decimal,
)
from loamgrid_core.operations.safety_intervals import (
    SAFETY_INTERVAL_DISCLAIMER,
    compute_safety_intervals,
)


def test_decimal_precision_zero_binary_float_drift() -> None:
    # Classic binary float trap: 0.1 + 0.2 == 0.30000000000000004
    assert quantize_money(to_decimal("0.1") + to_decimal("0.2")) == Decimal("0.30")
    assert quantize_money(to_decimal(0.1) + to_decimal(0.2)) == Decimal("0.30")
    # 3 * 33.3333 -> 99.9999 -> quantizes to 100.00 cleanly
    assert quantize_money(Decimal("3") * Decimal("33.3333")) == Decimal("100.00")
    assert quantize_qty(Decimal("3") * Decimal("33.3333")) == Decimal("99.9999")
    # ROUND_HALF_UP verification
    assert quantize_money(Decimal("10.005")) == Decimal("10.01")


def test_irrigation_unit_conversions_and_rejected_units() -> None:
    assert compute_irrigation_mm(Decimal("250"), "m3", Decimal("1.0")) == Decimal("25.00")
    assert compute_irrigation_mm(Decimal("100000"), "l", Decimal("2.0")) == Decimal("5.00")
    assert compute_irrigation_mm(Decimal("18.5"), "mm", Decimal("2.5")) == Decimal("18.50")

    for unsupported in ("kg", "g", "ml", "bag", "unit"):
        with pytest.raises(ValueError, match="Unsupported irrigation unit"):
            compute_irrigation_mm(Decimal("100"), unsupported, Decimal("1.0"))


def test_applied_npk_conversion_and_non_mass_graceful_skip() -> None:
    urea = compute_applied_npk_kg_ha(
        quantity_total=Decimal("100"),
        unit="kg",
        area_treated_ha=Decimal("2.0"),
        n_pct=Decimal("46.00"),
        p2o5_pct=Decimal("0.00"),
        k2o_pct=None,
    )
    assert urea == {
        "n_kg_ha": Decimal("23.0000"),
        "p2o5_kg_ha": Decimal("0.0000"),
        "k2o_kg_ha": Decimal("0.0000"),
    }

    # Gram unit conversion (50,000 g = 50 kg over 1 ha of 18-46-0 DAP)
    dap_g = compute_applied_npk_kg_ha(
        quantity_total=Decimal("50000"),
        unit="g",
        area_treated_ha=Decimal("1.0"),
        n_pct=Decimal("18.00"),
        p2o5_pct=Decimal("46.00"),
        k2o_pct=None,
    )
    assert dap_g == {
        "n_kg_ha": Decimal("9.0000"),
        "p2o5_kg_ha": Decimal("23.0000"),
        "k2o_kg_ha": Decimal("0.0000"),
    }

    # Non-mass unit skips cleanly returning zeros
    non_mass = compute_applied_npk_kg_ha(
        quantity_total=Decimal("4"),
        unit="bag",
        area_treated_ha=Decimal("2.0"),
        n_pct=Decimal("46.00"),
        p2o5_pct=None,
        k2o_pct=None,
    )
    assert non_mass["n_kg_ha"] == Decimal("0.0000")


def test_moisture_adjusted_weight() -> None:
    # 10,000 kg at 18% moisture adjusted to 14% standard: 10000 * 82 / 86 = 9534.8837 -> 9534.88
    adjusted = compute_moisture_adjusted_weight(
        gross_kg=Decimal("10000"),
        moisture_pct=Decimal("18"),
        standard_moisture_pct=Decimal("14"),
    )
    assert adjusted == Decimal("9534.88")
    assert compute_moisture_adjusted_weight(Decimal("10000"), None, Decimal("14")) is None


def test_safety_intervals_and_mixed_currency_isolation() -> None:
    applied_at = datetime(2026, 6, 1, 14, 30, tzinfo=UTC)
    applied_local = date(2026, 6, 1)
    res = compute_safety_intervals(applied_at, applied_local, phi_days=14, rei_hours=24)
    assert res.earliest_safe_harvest_date == date(2026, 6, 15)
    assert res.earliest_reentry_at == datetime(2026, 6, 2, 14, 30, tzinfo=UTC)
    assert res.disclaimer == SAFETY_INTERVAL_DISCLAIMER

    # Mixed currency ledger MUST produce 2 separate breakdowns, never summed
    costs = [
        CostLedgerInput(category="fertilizer", amount=Decimal("400.00"), currency_code="USD"),
        CostLedgerInput(category="labor", amount=Decimal("12000.00"), currency_code="INR"),
    ]
    harvests = [
        HarvestLedgerInput(
            harvested_area_ha=Decimal("2.0"),
            effective_quantity_kg=Decimal("10000.00"),
            sale_price_per_kg=Decimal("0.30"),
            gross_revenue=Decimal("3000.00"),
            currency_code="USD",
        )
    ]
    breakdowns = compute_currency_economics_summary(costs, harvests, Decimal("2.0"))
    assert [b.currency_code for b in breakdowns] == ["INR", "USD"]

    inr, usd = breakdowns[0], breakdowns[1]
    assert inr.status == "insufficient_inputs"
    assert inr.total_cost == Decimal("12000.00")
    assert inr.total_gross_revenue is None
    assert "harvest_records.sale_price_per_kg" in inr.missing_inputs

    assert usd.status == "computed"
    assert usd.total_cost == Decimal("400.00")
    assert usd.cost_per_ha == Decimal("200.00")
    assert usd.total_gross_revenue == Decimal("3000.00")
    assert usd.net_margin == Decimal("2600.00")
    assert usd.margin_per_ha == Decimal("1300.00")
    assert usd.total_harvested_t == Decimal("10.0000")
    assert usd.weighted_yield_t_ha == Decimal("5.0000")
    # Breakeven yield = cost_per_ha ($200/ha) / price_per_t ($300/t) = 0.6667 t/ha
    assert usd.breakeven_yield_t_ha == Decimal("0.6667")


def test_moisture_bounds_and_zero_division_guards() -> None:
    # standard_moisture_pct == 100 or > 95 must raise ValueError cleanly (never ZeroDivisionError)
    for bad_std in (Decimal("100"), Decimal("95.01"), Decimal("-1")):
        with pytest.raises(ValueError, match="standard_moisture_pct"):
            compute_moisture_adjusted_weight(Decimal("1000"), Decimal("14"), bad_std)
    with pytest.raises(ValueError, match="moisture_pct"):
        compute_moisture_adjusted_weight(Decimal("1000"), Decimal("96"), Decimal("14"))

    # Zero area, zero harvested mass, and zero sale price return None cleanly without DivisionByZero
    costs = [
        CostLedgerInput(category="fertilizer", amount=Decimal("100.00"), currency_code="USD", is_overhead=False),
        CostLedgerInput(category="land_lease", amount=Decimal("50.00"), currency_code="USD", is_overhead=True),
    ]
    zero_price_harvests = [
        HarvestLedgerInput(
            harvested_area_ha=Decimal("2.0"),
            effective_quantity_kg=Decimal("0.00"),
            sale_price_per_kg=Decimal("0.00"),
            gross_revenue=Decimal("0.00"),
            currency_code="USD",
        )
    ]
    zero_area_breakdowns = compute_currency_economics_summary(
        costs, zero_price_harvests, Decimal("0.0000")
    )
    assert len(zero_area_breakdowns) == 1
    b = zero_area_breakdowns[0]
    assert b.status == "insufficient_inputs"
    assert b.direct_parcel_cost == Decimal("100.00")
    assert b.farm_overhead_cost == Decimal("50.00")
    assert b.total_cost == Decimal("150.00")
    assert b.cost_per_ha is None
    assert b.margin_per_ha is None
    assert b.weighted_yield_t_ha is None
    assert b.breakeven_yield_t_ha is None
    assert "parcel.area_ha" in b.missing_inputs
    assert "harvest_records.effective_quantity_kg" in b.missing_inputs
    assert "harvest_records.sale_price_per_kg" in b.missing_inputs
