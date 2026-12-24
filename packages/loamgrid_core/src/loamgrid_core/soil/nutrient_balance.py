# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

NUTRIENT_BALANCE_METHOD_VERSION = "partial-nutrient-balance-v1.0"

NUTRIENT_REMOVAL_CITATION = (
    "IPNI Nutrient Removal Calculator & FAO Fertilizer and Plant Nutrition "
    "Bulletin 16 reference baselines; uncalibrated regional average"
)

NUTRIENT_BALANCE_ADVISORY_NOTE = (
    "Partial input-minus-removal balance using published global crop-removal coefficients. "
    "Does not model leaching, volatilization, biological N fixation, or soil mineralization, "
    "and is not a calibrated fertilizer prescription."
)


@dataclass(frozen=True, slots=True)
class CropRemovalCoeff:
    """Published macronutrient crop-removal coefficients per tonne of harvested product."""

    crop_slug: str
    crop_name: str
    harvested_part: str
    n_kg_per_tonne: float
    p2o5_kg_per_tonne: float
    k2o_kg_per_tonne: float
    nitrogen_fixing: bool
    source_citation: str = NUTRIENT_REMOVAL_CITATION


CROP_NUTRIENT_REMOVAL_TABLE: dict[str, CropRemovalCoeff] = {
    "winter_wheat": CropRemovalCoeff(
        crop_slug="winter_wheat",
        crop_name="Winter Wheat",
        harvested_part="grain",
        n_kg_per_tonne=21.0,
        p2o5_kg_per_tonne=9.0,
        k2o_kg_per_tonne=6.0,
        nitrogen_fixing=False,
    ),
    "maize_grain": CropRemovalCoeff(
        crop_slug="maize_grain",
        crop_name="Maize (Grain)",
        harvested_part="grain",
        n_kg_per_tonne=14.5,
        p2o5_kg_per_tonne=6.3,
        k2o_kg_per_tonne=4.5,
        nitrogen_fixing=False,
    ),
    "soybean": CropRemovalCoeff(
        crop_slug="soybean",
        crop_name="Soybean",
        harvested_part="grain",
        n_kg_per_tonne=60.0,
        p2o5_kg_per_tonne=13.5,
        k2o_kg_per_tonne=21.0,
        nitrogen_fixing=True,
    ),
    "rice_paddy": CropRemovalCoeff(
        crop_slug="rice_paddy",
        crop_name="Rice (Paddy)",
        harvested_part="grain",
        n_kg_per_tonne=14.0,
        p2o5_kg_per_tonne=6.0,
        k2o_kg_per_tonne=4.5,
        nitrogen_fixing=False,
    ),
    "cotton": CropRemovalCoeff(
        crop_slug="cotton",
        crop_name="Cotton",
        harvested_part="seed cotton",
        n_kg_per_tonne=25.0,
        p2o5_kg_per_tonne=11.0,
        k2o_kg_per_tonne=15.0,
        nitrogen_fixing=False,
    ),
    "groundnut": CropRemovalCoeff(
        crop_slug="groundnut",
        crop_name="Groundnut (Peanut)",
        harvested_part="pods",
        n_kg_per_tonne=38.0,
        p2o5_kg_per_tonne=8.0,
        k2o_kg_per_tonne=12.0,
        nitrogen_fixing=True,
    ),
    "sunflower": CropRemovalCoeff(
        crop_slug="sunflower",
        crop_name="Sunflower",
        harvested_part="seed",
        n_kg_per_tonne=28.0,
        p2o5_kg_per_tonne=11.5,
        k2o_kg_per_tonne=10.5,
        nitrogen_fixing=False,
    ),
    "tomato_field": CropRemovalCoeff(
        crop_slug="tomato_field",
        crop_name="Tomato (Field)",
        harvested_part="fresh fruit",
        n_kg_per_tonne=2.6,
        p2o5_kg_per_tonne=0.9,
        k2o_kg_per_tonne=3.6,
        nitrogen_fixing=False,
    ),
}


@dataclass(frozen=True, slots=True)
class NutrientBalanceLine:
    """Single-macronutrient removal and applied balance per hectare and whole parcel."""

    nutrient: Literal["N", "P2O5", "K2O"]
    removal_coeff_kg_per_tonne: float
    crop_removal_kg_ha: float
    crop_removal_parcel_kg: float
    applied_kg_ha: float | None
    applied_parcel_kg: float | None
    net_balance_kg_ha: float | None
    net_balance_parcel_kg: float | None


@dataclass(frozen=True, slots=True)
class NutrientBalanceResult:
    """Partial nutrient balance output with explicit missing-input and boundary tracking."""

    status: Literal["computed", "insufficient_inputs"]
    crop_slug: str | None
    crop_name: str | None
    harvested_part: str | None
    nitrogen_fixing: bool
    target_yield_t_ha: float | None
    area_ha: float
    source_citation: str
    lines: list[NutrientBalanceLine]
    missing_inputs: list[str]
    assumptions: list[str]
    advisory_boundary_note: str


def _valid_positive(val: float | None) -> bool:
    return val is not None and math.isfinite(val) and val > 0.0


def _valid_non_negative(val: float | None) -> bool:
    return val is not None and math.isfinite(val) and val >= 0.0


def compute_partial_nutrient_balance(
    *,
    crop_slug: str | None,
    target_yield_t_ha: float | None,
    applied_n_kg_ha: float | None,
    applied_p2o5_kg_ha: float | None,
    applied_k2o_kg_ha: float | None,
    area_ha: float,
) -> NutrientBalanceResult:
    """Compute a partial input-minus-removal N/P2O5/K2O balance without silent zeros."""
    missing: list[str] = []
    norm_slug = crop_slug.strip().lower() if isinstance(crop_slug, str) and crop_slug.strip() else None
    coeff = CROP_NUTRIENT_REMOVAL_TABLE.get(norm_slug) if norm_slug else None

    if norm_slug is None:
        missing.append("crop_slug")
    elif coeff is None:
        missing.append(f"crop_slug (unsupported preset: {norm_slug})")

    if not _valid_positive(target_yield_t_ha):
        missing.append("target_yield_t_ha")
    if not _valid_positive(area_ha):
        missing.append("parcel.area_ha")

    if coeff is None or not _valid_positive(target_yield_t_ha) or not _valid_positive(area_ha):
        if applied_n_kg_ha is None:
            missing.append("applied_n_kg_ha")
        if applied_p2o5_kg_ha is None:
            missing.append("applied_p2o5_kg_ha")
        if applied_k2o_kg_ha is None:
            missing.append("applied_k2o_kg_ha")
        return NutrientBalanceResult(
            status="insufficient_inputs",
            crop_slug=norm_slug,
            crop_name=coeff.crop_name if coeff else None,
            harvested_part=coeff.harvested_part if coeff else None,
            nitrogen_fixing=coeff.nitrogen_fixing if coeff else False,
            target_yield_t_ha=target_yield_t_ha if _valid_positive(target_yield_t_ha) else None,
            area_ha=area_ha if _valid_positive(area_ha) else 0.0,
            source_citation=NUTRIENT_REMOVAL_CITATION,
            lines=[],
            missing_inputs=missing,
            assumptions=[
                "Requires valid crop preset slug and positive target_yield_t_ha before estimating removals.",
                "Missing inputs are reported explicitly without silent zero substitution.",
            ],
            advisory_boundary_note=NUTRIENT_BALANCE_ADVISORY_NOTE,
        )

    assert target_yield_t_ha is not None
    specs: tuple[tuple[Literal["N", "P2O5", "K2O"], float, float | None, str], ...] = (
        ("N", coeff.n_kg_per_tonne, applied_n_kg_ha, "applied_n_kg_ha"),
        ("P2O5", coeff.p2o5_kg_per_tonne, applied_p2o5_kg_ha, "applied_p2o5_kg_ha"),
        ("K2O", coeff.k2o_kg_per_tonne, applied_k2o_kg_ha, "applied_k2o_kg_ha"),
    )

    lines: list[NutrientBalanceLine] = []
    for nutrient, rate, applied, field_name in specs:
        removal_ha = round(target_yield_t_ha * rate, 2)
        removal_parcel = round(removal_ha * area_ha, 2)
        if _valid_non_negative(applied):
            assert applied is not None
            applied_ha = round(applied, 2)
            applied_parcel = round(applied_ha * area_ha, 2)
            net_ha = round(applied_ha - removal_ha, 2)
            net_parcel = round(net_ha * area_ha, 2)
        else:
            applied_ha = None
            applied_parcel = None
            net_ha = None
            net_parcel = None
            missing.append(field_name)

        lines.append(
            NutrientBalanceLine(
                nutrient=nutrient,
                removal_coeff_kg_per_tonne=rate,
                crop_removal_kg_ha=removal_ha,
                crop_removal_parcel_kg=removal_parcel,
                applied_kg_ha=applied_ha,
                applied_parcel_kg=applied_parcel,
                net_balance_kg_ha=net_ha,
                net_balance_parcel_kg=net_parcel,
            )
        )

    assumptions = [
        (
            f"Crop removal estimated for {coeff.crop_name} ({coeff.harvested_part}) "
            f"at {target_yield_t_ha:.2f} t/ha across {area_ha:.2f} ha."
        ),
        "Residue retention/burning, leaching, runoff, and mineralization are excluded.",
        "Unentered applied fertilizer nutrients remain null rather than defaulting to 0 kg/ha.",
    ]
    if coeff.nitrogen_fixing:
        assumptions.append(
            f"{coeff.crop_name} is a nitrogen-fixing legume: biological N2 fixation supplies a "
            "substantial share of total N uptake not credited in this simple input-minus-removal N balance."
        )

    return NutrientBalanceResult(
        status="computed",
        crop_slug=coeff.crop_slug,
        crop_name=coeff.crop_name,
        harvested_part=coeff.harvested_part,
        nitrogen_fixing=coeff.nitrogen_fixing,
        target_yield_t_ha=round(target_yield_t_ha, 3),
        area_ha=round(area_ha, 4),
        source_citation=coeff.source_citation,
        lines=lines,
        missing_inputs=missing,
        assumptions=assumptions,
        advisory_boundary_note=NUTRIENT_BALANCE_ADVISORY_NOTE,
    )
