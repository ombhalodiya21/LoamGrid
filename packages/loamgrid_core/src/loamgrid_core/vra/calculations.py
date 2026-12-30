# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from loamgrid_core.models.vra import VraRateUnit

VRA_METHOD_VERSION = "vra-export-v1.0"
VRA_ADVISORY_BOUNDARY_NOTE = (
    "Variable-rate prescriptions contain operator-assigned rates derived from planning zones. "
    "LoamGrid never auto-prescribes application rates. Verify all rates against physical product "
    "labels, calibrated machinery limits, and local agricultural regulations before field use."
)

_QTY_Q = Decimal("0.0001")
_MONEY_Q = Decimal("0.01")
_ZERO = Decimal("0")
_INT32_MAX = 2_147_483_647


def to_decimal(value: Decimal | int | float | str) -> Decimal:
    """Convert numeric inputs safely via string representation to avoid binary float drift."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def quantize_qty(val: Decimal) -> Decimal:
    """Round quantities and rates deterministically to 4 decimal places (ROUND_HALF_UP)."""
    return to_decimal(val).quantize(_QTY_Q, rounding=ROUND_HALF_UP)


def quantize_money(val: Decimal) -> Decimal:
    """Round currency amounts deterministically to 2 decimal places (ROUND_HALF_UP)."""
    return to_decimal(val).quantize(_MONEY_Q, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class RateUnitSpec:
    """Unit conversion and ISO 11783-10 DDI specification for a VRA rate unit."""

    rate_unit: VraRateUnit
    total_unit: str
    display_label: str
    iso_ddi_hex: str
    iso_base_unit: str
    iso_resolution: Decimal
    pdv_multiplier: Decimal
    vpn_display_scale: Decimal


RATE_UNIT_SPECS: dict[VraRateUnit, RateUnitSpec] = {
    VraRateUnit.KG_HA: RateUnitSpec(
        rate_unit=VraRateUnit.KG_HA,
        total_unit="kg",
        display_label="kg/ha",
        iso_ddi_hex="0006",
        iso_base_unit="mg/m2",
        iso_resolution=Decimal("1"),
        pdv_multiplier=Decimal("100"),
        vpn_display_scale=Decimal("0.01"),
    ),
    VraRateUnit.G_HA: RateUnitSpec(
        rate_unit=VraRateUnit.G_HA,
        total_unit="g",
        display_label="g/ha",
        iso_ddi_hex="0006",
        iso_base_unit="mg/m2",
        iso_resolution=Decimal("1"),
        pdv_multiplier=Decimal("0.1"),
        vpn_display_scale=Decimal("10"),
    ),
    VraRateUnit.L_HA: RateUnitSpec(
        rate_unit=VraRateUnit.L_HA,
        total_unit="l",
        display_label="L/ha",
        iso_ddi_hex="0001",
        iso_base_unit="0.01 mm3/m2",
        iso_resolution=Decimal("0.01"),
        pdv_multiplier=Decimal("10000"),
        vpn_display_scale=Decimal("0.0001"),
    ),
    VraRateUnit.ML_HA: RateUnitSpec(
        rate_unit=VraRateUnit.ML_HA,
        total_unit="ml",
        display_label="mL/ha",
        iso_ddi_hex="0001",
        iso_base_unit="0.01 mm3/m2",
        iso_resolution=Decimal("0.01"),
        pdv_multiplier=Decimal("10"),
        vpn_display_scale=Decimal("0.1"),
    ),
    VraRateUnit.SEEDS_HA: RateUnitSpec(
        rate_unit=VraRateUnit.SEEDS_HA,
        total_unit="unit",
        display_label="seeds/ha",
        iso_ddi_hex="000B",
        iso_base_unit="0.001 /m2",
        iso_resolution=Decimal("0.001"),
        pdv_multiplier=Decimal("0.1"),
        vpn_display_scale=Decimal("10"),
    ),
    VraRateUnit.UNITS_HA: RateUnitSpec(
        rate_unit=VraRateUnit.UNITS_HA,
        total_unit="unit",
        display_label="units/ha",
        iso_ddi_hex="000B",
        iso_base_unit="0.001 /m2",
        iso_resolution=Decimal("0.001"),
        pdv_multiplier=Decimal("0.1"),
        vpn_display_scale=Decimal("10"),
    ),
}


def compute_iso_pdv_value(rate_per_ha: Decimal | int | float | str, rate_unit: VraRateUnit | str) -> int:
    """Convert an application rate to a validated ISO 11783-10 32-bit signed integer PDV value."""
    unit_enum = rate_unit if isinstance(rate_unit, VraRateUnit) else VraRateUnit(str(rate_unit))
    spec = RATE_UNIT_SPECS[unit_enum]
    rate_dec = to_decimal(rate_per_ha)
    if rate_dec < _ZERO:
        raise ValueError("Application rate must be non-negative for ISOXML PDV encoding.")
    scaled = (rate_dec * spec.pdv_multiplier).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    int_val = int(scaled)
    if int_val < 0 or int_val > _INT32_MAX:
        raise ValueError(
            f"Scaled ISOXML PDV value {int_val} for rate {rate_dec} {spec.display_label} "
            f"exceeds ISO 11783-10 int32 bounds [0, {_INT32_MAX}]."
        )
    return int_val


@dataclass(frozen=True, slots=True)
class VraTotalsResult:
    """Exact Decimal per-zone and prescription-wide product requirement totals."""

    total_area_ha: Decimal
    total_product_unit: str
    total_product_quantity: Decimal | None
    weighted_avg_rate: Decimal | None
    zone_total_quantities: list[Decimal | None]


def compute_prescription_totals(
    zone_areas_and_rates: Sequence[tuple[Decimal | int | float | str, Decimal | int | float | str | None]],
    rate_unit: VraRateUnit | str,
) -> VraTotalsResult:
    """Calculate exact Decimal zone quantities, total product required, and weighted average rate.

    Leaves total_product_quantity and weighted_avg_rate strictly None if any zone rate is None.
    """
    unit_enum = rate_unit if isinstance(rate_unit, VraRateUnit) else VraRateUnit(str(rate_unit))
    spec = RATE_UNIT_SPECS[unit_enum]

    total_area = _ZERO
    zone_totals: list[Decimal | None] = []
    all_assigned = len(zone_areas_and_rates) > 0
    total_qty = _ZERO

    for raw_area, raw_rate in zone_areas_and_rates:
        area_dec = quantize_qty(to_decimal(raw_area))
        if area_dec < _ZERO:
            raise ValueError("Zone area_ha cannot be negative.")
        total_area += area_dec

        if raw_rate is None:
            all_assigned = False
            zone_totals.append(None)
        else:
            rate_dec = to_decimal(raw_rate)
            if rate_dec < _ZERO:
                raise ValueError("Target rate per ha cannot be negative.")
            z_qty = quantize_qty(rate_dec * area_dec)
            zone_totals.append(z_qty)
            total_qty += z_qty

    quantized_area = quantize_qty(total_area)
    if not all_assigned:
        return VraTotalsResult(
            total_area_ha=quantized_area,
            total_product_unit=spec.total_unit,
            total_product_quantity=None,
            weighted_avg_rate=None,
            zone_total_quantities=zone_totals,
        )

    quantized_total = quantize_qty(total_qty)
    weighted_avg = (
        quantize_qty(quantized_total / quantized_area)
        if quantized_area > _ZERO
        else None
    )
    return VraTotalsResult(
        total_area_ha=quantized_area,
        total_product_unit=spec.total_unit,
        total_product_quantity=quantized_total,
        weighted_avg_rate=weighted_avg,
        zone_total_quantities=zone_totals,
    )


@dataclass(frozen=True, slots=True)
class InventoryLotInput:
    """Normalized inventory lot snapshot used for pure-Python VRA stock sanity math."""

    lot_id: str
    batch_code: str
    quantity_remaining: Decimal
    unit_cost: Decimal | None
    currency_code: str
    purchased_at: date
    expires_at: date | None
    archived: bool = False


@dataclass(frozen=True, slots=True)
class CurrencyEstimatedCost:
    """Single-currency FIFO cost estimate without cross-currency blending."""

    currency_code: str
    estimated_cost: Decimal
    covered_quantity: Decimal
    unit: str


@dataclass(frozen=True, slots=True)
class InventorySanityResult:
    """Live Phase 13 inventory comparison result for a VRA prescription."""

    status: str  # sufficient | deficit | no_stock_recorded | unlinked_input | unit_incompatible | incomplete_rates
    required_quantity: Decimal | None
    available_quantity: Decimal | None
    shortfall_quantity: Decimal | None
    unit: str
    catalog_item_unit: str | None
    active_lot_count: int
    expiring_soon_lot_count: int
    unpriced_lot_count: int = 0
    estimated_costs_by_currency: list[CurrencyEstimatedCost] = field(default_factory=list)
    note: str = ""


_MASS_FACTORS_TO_G: dict[str, Decimal] = {
    "g": Decimal("1"),
    "kg": Decimal("1000"),
}

_VOLUME_FACTORS_TO_ML: dict[str, Decimal] = {
    "ml": Decimal("1"),
    "l": Decimal("1000"),
}


def _unit_conversion_factor(from_unit: str, to_unit: str) -> Decimal | None:
    """Return exact Decimal multiplier converting from_unit -> to_unit, or None if incompatible."""
    src = from_unit.strip().lower()
    dst = to_unit.strip().lower()
    if src == dst:
        return Decimal("1")
    if src in _MASS_FACTORS_TO_G and dst in _MASS_FACTORS_TO_G:
        return _MASS_FACTORS_TO_G[src] / _MASS_FACTORS_TO_G[dst]
    if src in _VOLUME_FACTORS_TO_ML and dst in _VOLUME_FACTORS_TO_ML:
        return _VOLUME_FACTORS_TO_ML[src] / _VOLUME_FACTORS_TO_ML[dst]
    return None


def evaluate_inventory_sanity(
    required_quantity: Decimal | int | float | str | None,
    total_unit: str,
    catalog_item_unit: str | None,
    active_lots: Sequence[InventoryLotInput],
    today_local: date,
) -> InventorySanityResult:
    """Compare required VRA product quantity against non-expired Phase 13 inventory lots."""
    target_unit = total_unit.strip().lower()
    req_dec = (
        quantize_qty(to_decimal(required_quantity))
        if required_quantity is not None
        else None
    )

    if catalog_item_unit is None:
        return InventorySanityResult(
            status="unlinked_input",
            required_quantity=req_dec,
            available_quantity=None,
            shortfall_quantity=None,
            unit=target_unit,
            catalog_item_unit=None,
            active_lot_count=0,
            expiring_soon_lot_count=0,
            estimated_costs_by_currency=[],
            note="No farm input catalog item linked; stock availability cannot be checked.",
        )

    src_unit = catalog_item_unit.strip().lower()
    factor_to_target = _unit_conversion_factor(src_unit, target_unit)
    if factor_to_target is None:
        return InventorySanityResult(
            status="unit_incompatible",
            required_quantity=req_dec,
            available_quantity=None,
            shortfall_quantity=None,
            unit=target_unit,
            catalog_item_unit=src_unit,
            active_lot_count=0,
            expiring_soon_lot_count=0,
            estimated_costs_by_currency=[],
            note=(
                f"Catalog unit '{src_unit}' cannot be converted automatically to "
                f"prescription total unit '{target_unit}'."
            ),
        )

    eligible_lots = [
        lot
        for lot in active_lots
        if not lot.archived
        and (lot.expires_at is None or lot.expires_at >= today_local)
        and to_decimal(lot.quantity_remaining) > _ZERO
    ]
    eligible_lots.sort(key=lambda lot: (lot.purchased_at, lot.batch_code, lot.lot_id))

    expiring_cutoff = today_local + timedelta(days=14)
    expiring_soon_count = sum(
        1
        for lot in eligible_lots
        if lot.expires_at is not None and lot.expires_at <= expiring_cutoff
    )
    unpriced_lot_count = sum(1 for lot in eligible_lots if lot.unit_cost is None)

    available_total = _ZERO
    for lot in eligible_lots:
        available_total += to_decimal(lot.quantity_remaining) * factor_to_target
    quantized_available = quantize_qty(available_total)

    if req_dec is None:
        return InventorySanityResult(
            status="incomplete_rates",
            required_quantity=None,
            available_quantity=quantized_available,
            shortfall_quantity=None,
            unit=target_unit,
            catalog_item_unit=src_unit,
            active_lot_count=len(eligible_lots),
            expiring_soon_lot_count=expiring_soon_count,
            unpriced_lot_count=unpriced_lot_count,
            estimated_costs_by_currency=[],
            note="Assign target rates to every zone to compute total demand and stock balance.",
        )

    if not eligible_lots:
        return InventorySanityResult(
            status="no_stock_recorded",
            required_quantity=req_dec,
            available_quantity=quantize_qty(_ZERO),
            shortfall_quantity=req_dec,
            unit=target_unit,
            catalog_item_unit=src_unit,
            active_lot_count=0,
            expiring_soon_lot_count=0,
            unpriced_lot_count=0,
            estimated_costs_by_currency=[],
            note="No active, non-expired inventory lots with remaining stock found for this input.",
        )

    # Compute FIFO cost grouped strictly by currency_code (omitting lots with null unit_cost).
    remaining_to_cover = req_dec
    cost_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    covered_totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))

    for lot in eligible_lots:
        if remaining_to_cover <= _ZERO:
            break
        lot_qty_target = to_decimal(lot.quantity_remaining) * factor_to_target
        take_target = min(remaining_to_cover, lot_qty_target)
        remaining_to_cover -= take_target
        if lot.unit_cost is not None:
            take_src = take_target / factor_to_target
            currency = lot.currency_code.strip().upper()
            cost_totals[currency] += take_src * to_decimal(lot.unit_cost)
            covered_totals[currency] += take_target

    currency_costs = [
        CurrencyEstimatedCost(
            currency_code=currency,
            estimated_cost=quantize_money(amount),
            covered_quantity=quantize_qty(covered_totals[currency]),
            unit=target_unit,
        )
        for currency, amount in sorted(cost_totals.items())
    ]

    if quantized_available >= req_dec:
        return InventorySanityResult(
            status="sufficient",
            required_quantity=req_dec,
            available_quantity=quantized_available,
            shortfall_quantity=quantize_qty(_ZERO),
            unit=target_unit,
            catalog_item_unit=src_unit,
            active_lot_count=len(eligible_lots),
            expiring_soon_lot_count=expiring_soon_count,
            unpriced_lot_count=unpriced_lot_count,
            estimated_costs_by_currency=currency_costs,
            note="On-hand non-expired stock covers the prescription requirement.",
        )

    shortfall = quantize_qty(req_dec - quantized_available)
    return InventorySanityResult(
        status="deficit",
        required_quantity=req_dec,
        available_quantity=quantized_available,
        shortfall_quantity=shortfall,
        unit=target_unit,
        catalog_item_unit=src_unit,
        active_lot_count=len(eligible_lots),
        expiring_soon_lot_count=expiring_soon_count,
        unpriced_lot_count=unpriced_lot_count,
        estimated_costs_by_currency=currency_costs,
        note=(
            f"Stock shortfall of {shortfall} {target_unit} across "
            f"{len(eligible_lots)} active non-expired lot(s)."
        ),
    )


def render_prescription_summary_txt(
    *,
    prescription_id: str,
    title: str,
    farm_name: str,
    parcel_name: str,
    zone_map_id: str,
    operation_type: str,
    product_name: str,
    rate_unit: VraRateUnit | str,
    default_out_of_zone_rate: Decimal,
    max_allowed_rate: Decimal | None,
    total_area_ha: Decimal,
    total_product_quantity: Decimal | None,
    weighted_avg_rate: Decimal | None,
    effective_native_resolution_m: int,
    source_scene_count: int,
    zone_rows: Sequence[tuple[str, str, Decimal, Decimal | None, Decimal | None, str | None]],
    approved_at_utc: str | None = None,
    notes: str | None = None,
) -> str:
    """Render a deterministic pre-flight check sheet included in Shapefile & ISOXML ZIPs."""
    unit_enum = rate_unit if isinstance(rate_unit, VraRateUnit) else VraRateUnit(str(rate_unit))
    spec = RATE_UNIT_SPECS[unit_enum]

    lines: list[str] = [
        "LoamGrid Variable-Rate Application (VRA) Prescription Pre-Flight Summary",
        "========================================================================",
        f"Prescription ID:   {prescription_id}",
        f"Title:             {title}",
        f"Farm / Parcel:     {farm_name} / {parcel_name}",
        f"Source Zone Map:   {zone_map_id} ({source_scene_count} S2 scenes)",
        f"Operation Type:    {operation_type}",
        f"Product Name:      {product_name}",
        f"Rate Unit:         {spec.display_label} (Total unit: {spec.total_unit})",
        f"ISO 11783-10 DDI:  0x{spec.iso_ddi_hex} ({spec.iso_base_unit}, VPN scale {spec.vpn_display_scale})",
        f"Out-of-Zone Rate:  {quantize_qty(default_out_of_zone_rate)} {spec.display_label}",
        f"Max Allowed Rate:  {quantize_qty(max_allowed_rate) if max_allowed_rate is not None else 'Not set'}",
        f"Total Area (ha):   {quantize_qty(total_area_ha)} ha",
        (
            f"Total Product:     {quantize_qty(total_product_quantity)} {spec.total_unit}"
            if total_product_quantity is not None
            else "Total Product:     INCOMPLETE"
        ),
        (
            f"Weighted Avg Rate: {quantize_qty(weighted_avg_rate)} {spec.display_label}"
            if weighted_avg_rate is not None
            else "Weighted Avg Rate: INCOMPLETE"
        ),
        f"Approved UTC:      {approved_at_utc or 'Pending'}",
        "",
        "NATIVE SPATIAL RESOLUTION DISCLOSURE",
        "-----------------------------------",
    ]
    if effective_native_resolution_m == 20:
        lines.append(
            "Source management zones include 20 m native Sentinel-2 SWIR/red-edge bands "
            "(NDMI/NDRE) bilinearly resampled to 10 m; resampling does not add 10 m detail."
        )
    else:
        lines.append(
            f"Source management zones derived at {effective_native_resolution_m} m native "
            "Sentinel-2 resolution."
        )

    lines.extend(
        [
            "",
            "PER-ZONE TARGET RATES",
            "---------------------",
        ]
    )
    quantization_notes: list[str] = []
    default_pdv = compute_iso_pdv_value(default_out_of_zone_rate, unit_enum)
    default_quantized = quantize_qty(Decimal(default_pdv) * spec.vpn_display_scale)
    default_target = quantize_qty(default_out_of_zone_rate)
    if default_quantized != default_target:
        delta = quantize_qty(default_quantized - default_target)
        quantization_notes.append(
            f"- Out-of-zone default: requested {default_target} {spec.display_label} -> "
            f"ISOXML PDV B={default_pdv} ({default_quantized} {spec.display_label}, delta {delta:+})"
        )

    for z_code, z_label, z_area, z_rate, z_total, z_rationale in zone_rows:
        rate_str = (
            f"{quantize_qty(z_rate)} {spec.display_label}"
            if z_rate is not None
            else "UNASSIGNED"
        )
        tot_str = (
            f"{quantize_qty(z_total)} {spec.total_unit}"
            if z_total is not None
            else "UNASSIGNED"
        )
        line = f"- {z_code} | {z_label} | {quantize_qty(z_area)} ha | {rate_str} | Total: {tot_str}"
        if z_rate is not None:
            z_pdv = compute_iso_pdv_value(z_rate, unit_enum)
            z_quantized = quantize_qty(Decimal(z_pdv) * spec.vpn_display_scale)
            z_target = quantize_qty(z_rate)
            if z_quantized != z_target:
                delta = quantize_qty(z_quantized - z_target)
                note_msg = (
                    f"{z_code}: requested {z_target} {spec.display_label} -> "
                    f"ISOXML PDV B={z_pdv} ({z_quantized} {spec.display_label}, delta {delta:+})"
                )
                quantization_notes.append(f"- {note_msg}")
                line += f" | ISOXML quantized: {z_quantized} {spec.display_label} (PDV B={z_pdv})"
        if z_rationale:
            line += f" | Note: {z_rationale}"
        lines.append(line)

    if quantization_notes:
        lines.extend(
            [
                "",
                "ISOXML INTEGER PDV QUANTIZATION NOTES",
                "-------------------------------------",
                *quantization_notes,
            ]
        )

    if notes:
        lines.extend(["", "OPERATOR NOTES", "--------------", notes.strip()])

    lines.extend(
        [
            "",
            "OPERATOR SAFETY & NON-REGULATORY DISCLAIMER",
            "-------------------------------------------",
            VRA_ADVISORY_BOUNDARY_NOTE,
            "",
        ]
    )
    return "\n".join(lines)
