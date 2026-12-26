# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

ECONOMICS_METHOD_VERSION = "farm-economics-v1.0"

_MONEY_Q = Decimal("0.01")
_QTY_Q = Decimal("0.0001")
_MM_Q = Decimal("0.01")
_HUNDRED = Decimal("100")
_THOUSAND = Decimal("1000")
_TEN = Decimal("10")
_TEN_THOUSAND = Decimal("10000")
_ZERO = Decimal("0")


def to_decimal(value: Decimal | int | float | str) -> Decimal:
    """Convert numeric inputs safely via string representation to avoid binary float drift."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def quantize_money(val: Decimal) -> Decimal:
    """Round currency amounts deterministically to 2 decimal places (ROUND_HALF_UP)."""
    return to_decimal(val).quantize(_MONEY_Q, rounding=ROUND_HALF_UP)


def quantize_qty(val: Decimal) -> Decimal:
    """Round physical quantities and yields deterministically to 4 decimal places."""
    return to_decimal(val).quantize(_QTY_Q, rounding=ROUND_HALF_UP)


def quantize_mm(val: Decimal) -> Decimal:
    """Round irrigation water depth in millimeters to 2 decimal places."""
    return to_decimal(val).quantize(_MM_Q, rounding=ROUND_HALF_UP)


def compute_irrigation_mm(
    quantity_total: Decimal,
    unit: str,
    area_treated_ha: Decimal,
) -> Decimal:
    """Convert irrigation volume or depth over treated area into millimeters (mm).

    1 mm over 1 ha = 10 m3 = 10,000 L.
    """
    qty = to_decimal(quantity_total)
    area = to_decimal(area_treated_ha)
    if qty <= _ZERO:
        raise ValueError("Irrigation quantity_total must be positive.")
    if area <= _ZERO:
        raise ValueError("Irrigation area_treated_ha must be positive.")

    normalized_unit = unit.strip().lower()
    if normalized_unit == "mm":
        return quantize_mm(qty)
    if normalized_unit == "m3":
        return quantize_mm(qty / (area * _TEN))
    if normalized_unit == "l":
        return quantize_mm(qty / (area * _TEN_THOUSAND))
    raise ValueError(
        f"Unsupported irrigation unit '{unit}'. Use 'mm', 'm3', or 'l'."
    )


def compute_applied_npk_kg_ha(
    quantity_total: Decimal,
    unit: str,
    area_treated_ha: Decimal,
    n_pct: Decimal | None,
    p2o5_pct: Decimal | None,
    k2o_pct: Decimal | None,
) -> dict[str, Decimal]:
    """Compute applied N, P2O5, and K2O in kg/ha from mass applications and grade percentages."""
    qty = to_decimal(quantity_total)
    area = to_decimal(area_treated_ha)
    if qty <= _ZERO or area <= _ZERO:
        return {
            "n_kg_ha": Decimal("0.0000"),
            "p2o5_kg_ha": Decimal("0.0000"),
            "k2o_kg_ha": Decimal("0.0000"),
        }

    normalized_unit = unit.strip().lower()
    if normalized_unit == "kg":
        total_kg = qty
    elif normalized_unit == "g":
        total_kg = qty / _THOUSAND
    else:
        return {
            "n_kg_ha": Decimal("0.0000"),
            "p2o5_kg_ha": Decimal("0.0000"),
            "k2o_kg_ha": Decimal("0.0000"),
        }

    def _nutrient_rate(pct: Decimal | None) -> Decimal:
        if pct is None:
            return Decimal("0.0000")
        p = to_decimal(pct)
        if p <= _ZERO:
            return Decimal("0.0000")
        return quantize_qty((total_kg * (p / _HUNDRED)) / area)

    return {
        "n_kg_ha": _nutrient_rate(n_pct),
        "p2o5_kg_ha": _nutrient_rate(p2o5_pct),
        "k2o_kg_ha": _nutrient_rate(k2o_pct),
    }


def compute_moisture_adjusted_weight(
    gross_kg: Decimal,
    moisture_pct: Decimal | None,
    standard_moisture_pct: Decimal | None,
) -> Decimal | None:
    """Adjust gross harvested mass to standard moisture percentage when both are provided."""
    if moisture_pct is None or standard_moisture_pct is None:
        return None
    gross = to_decimal(gross_kg)
    m_actual = to_decimal(moisture_pct)
    m_std = to_decimal(standard_moisture_pct)
    if gross <= _ZERO:
        raise ValueError("gross_kg must be positive.")
    if m_actual < _ZERO or m_actual > Decimal("95"):
        raise ValueError("moisture_pct must be within [0, 95].")
    if m_std < _ZERO or m_std > Decimal("95"):
        raise ValueError("standard_moisture_pct must be within [0, 95].")
    return quantize_money(gross * (_HUNDRED - m_actual) / (_HUNDRED - m_std))


@dataclass(frozen=True, slots=True)
class CostLedgerInput:
    """Normalized cost record input for currency-isolated economics calculations."""

    category: str
    amount: Decimal
    currency_code: str
    is_overhead: bool = False


@dataclass(frozen=True, slots=True)
class HarvestLedgerInput:
    """Normalized harvest record input for currency-isolated economics calculations."""

    harvested_area_ha: Decimal
    effective_quantity_kg: Decimal
    sale_price_per_kg: Decimal | None
    gross_revenue: Decimal | None
    currency_code: str | None


@dataclass(frozen=True, slots=True)
class CurrencyEconomicsBreakdown:
    """Strict single-currency economic summary with honest insufficient-inputs gating."""

    currency_code: str
    status: str  # "computed" | "insufficient_inputs"
    missing_inputs: list[str] = field(default_factory=list)
    total_cost: Decimal = Decimal("0.00")
    direct_parcel_cost: Decimal = Decimal("0.00")
    farm_overhead_cost: Decimal = Decimal("0.00")
    cost_by_category: dict[str, Decimal] = field(default_factory=dict)
    cost_per_ha: Decimal | None = None
    total_gross_revenue: Decimal | None = None
    net_margin: Decimal | None = None
    margin_per_ha: Decimal | None = None
    total_harvested_t: Decimal | None = None
    weighted_yield_t_ha: Decimal | None = None
    breakeven_yield_t_ha: Decimal | None = None


def compute_currency_economics_summary(
    costs: Sequence[CostLedgerInput],
    harvests: Sequence[HarvestLedgerInput],
    total_area_ha: Decimal,
) -> list[CurrencyEconomicsBreakdown]:
    """Compute exact Decimal economic breakdowns grouped strictly by currency_code.

    Never blends or sums amounts across different currencies.
    """
    area = to_decimal(total_area_ha)
    cost_by_currency: dict[str, list[CostLedgerInput]] = defaultdict(list)
    for c in costs:
        code = c.currency_code.strip().upper()
        cost_by_currency[code].append(c)

    priced_harvests_by_currency: dict[str, list[HarvestLedgerInput]] = defaultdict(list)
    unpriced_harvests: list[HarvestLedgerInput] = []
    for h in harvests:
        if h.gross_revenue is not None and h.currency_code:
            priced_harvests_by_currency[h.currency_code.strip().upper()].append(h)
        else:
            unpriced_harvests.append(h)

    all_currencies = sorted(set(cost_by_currency.keys()) | set(priced_harvests_by_currency.keys()))

    # Physical harvest tonnage across all non-archived harvest records (currency-agnostic physical yield)
    all_harvest_t = quantize_qty(
        sum((to_decimal(h.effective_quantity_kg) / _THOUSAND for h in harvests), _ZERO)
    )
    all_harvest_area = sum((to_decimal(h.harvested_area_ha) for h in harvests), _ZERO)
    overall_yield_t_ha = (
        quantize_qty(all_harvest_t / all_harvest_area)
        if all_harvest_t > _ZERO and all_harvest_area > _ZERO
        else None
    )

    if not all_currencies:
        if harvests:
            # Harvests exist without any costs or sale prices yet -> emit single placeholder or empty?
            # Return empty currency list when zero currency-denominated rows exist; router sets INSUFFICIENT_INPUTS.
            return []
        return []

    breakdowns: list[CurrencyEconomicsBreakdown] = []
    for code in all_currencies:
        cur_costs = cost_by_currency.get(code, [])
        cur_priced_harvests = priced_harvests_by_currency.get(code, [])

        direct_parcel_cost = quantize_money(
            sum((to_decimal(c.amount) for c in cur_costs if not c.is_overhead), _ZERO)
        )
        farm_overhead_cost = quantize_money(
            sum((to_decimal(c.amount) for c in cur_costs if c.is_overhead), _ZERO)
        )
        total_cost = quantize_money(direct_parcel_cost + farm_overhead_cost)
        cat_totals: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        for c in cur_costs:
            cat_totals[c.category] += to_decimal(c.amount)
        cost_by_cat = {
            cat: quantize_money(amt) for cat, amt in sorted(cat_totals.items())
        }
        cost_per_ha = quantize_money(total_cost / area) if area > _ZERO else None

        # Determine harvest metrics relevant to this currency
        if cur_priced_harvests:
            cur_revenue = quantize_money(
                sum((to_decimal(h.gross_revenue or _ZERO) for h in cur_priced_harvests), _ZERO)
            )
            net_margin = quantize_money(cur_revenue - total_cost)
            margin_per_ha = quantize_money(net_margin / area) if area > _ZERO else None

            priced_t = sum(
                (to_decimal(h.effective_quantity_kg) / _THOUSAND for h in cur_priced_harvests),
                _ZERO,
            )
            priced_area = sum(
                (to_decimal(h.harvested_area_ha) for h in cur_priced_harvests),
                _ZERO,
            )
            # Include any unpriced harvests in physical yield summary only when single currency exists
            if len(all_currencies) == 1 and unpriced_harvests:
                display_t: Decimal | None = all_harvest_t if all_harvest_t > _ZERO else None
                display_yield = overall_yield_t_ha
            else:
                display_t = quantize_qty(priced_t) if priced_t > _ZERO else None
                display_yield = (
                    quantize_qty(priced_t / priced_area)
                    if priced_t > _ZERO and priced_area > _ZERO
                    else None
                )

            weighted_price_per_t = (cur_revenue / priced_t) if priced_t > _ZERO else _ZERO
            breakeven_yield = (
                quantize_qty(cost_per_ha / weighted_price_per_t)
                if cost_per_ha is not None and weighted_price_per_t > _ZERO
                else None
            )
            computed_missing: list[str] = []
            if area <= _ZERO:
                computed_missing.append("parcel.area_ha")
            if priced_t <= _ZERO:
                computed_missing.append("harvest_records.effective_quantity_kg")
            if weighted_price_per_t <= _ZERO:
                computed_missing.append("harvest_records.sale_price_per_kg")

            breakdowns.append(
                CurrencyEconomicsBreakdown(
                    currency_code=code,
                    status="insufficient_inputs" if computed_missing else "computed",
                    missing_inputs=computed_missing,
                    total_cost=total_cost,
                    direct_parcel_cost=direct_parcel_cost,
                    farm_overhead_cost=farm_overhead_cost,
                    cost_by_category=cost_by_cat,
                    cost_per_ha=cost_per_ha,
                    total_gross_revenue=cur_revenue,
                    net_margin=net_margin,
                    margin_per_ha=margin_per_ha,
                    total_harvested_t=display_t,
                    weighted_yield_t_ha=display_yield,
                    breakeven_yield_t_ha=breakeven_yield,
                )
            )
        else:
            missing: list[str] = []
            if area <= _ZERO:
                missing.append("parcel.area_ha")
            if not harvests:
                missing.append("harvest_records")
            missing.append("harvest_records.sale_price_per_kg")
            breakdowns.append(
                CurrencyEconomicsBreakdown(
                    currency_code=code,
                    status="insufficient_inputs",
                    missing_inputs=missing,
                    total_cost=total_cost,
                    direct_parcel_cost=direct_parcel_cost,
                    farm_overhead_cost=farm_overhead_cost,
                    cost_by_category=cost_by_cat,
                    cost_per_ha=cost_per_ha,
                    total_gross_revenue=None,
                    net_margin=None,
                    margin_per_ha=None,
                    total_harvested_t=(
                        all_harvest_t if (len(all_currencies) == 1 and all_harvest_t > _ZERO) else None
                    ),
                    weighted_yield_t_ha=(
                        overall_yield_t_ha if (len(all_currencies) == 1 and harvests) else None
                    ),
                    breakeven_yield_t_ha=None,
                )
            )

    return breakdowns
