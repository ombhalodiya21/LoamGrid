# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.analytics import (
    CropOptionItem,
    CropRotationMatrixData,
    CropRotationMatrixResponse,
    MultiSeasonAnalyticsData,
    MultiSeasonAnalyticsResponse,
    ParcelRotationRow,
    ParcelRotationSummarySchema,
    ParcelSeasonRollupItem,
    RefreshAnalyticsRequest,
    RefreshAnalyticsResponse,
    RollupCurrencyEconomicsItem,
    RotationCellItem,
    RotationStreakItem,
    YearlyCurrencySeriesItem,
    YearlyFarmSeriesPoint,
    YoyDeltaItem,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.analytics.rollups import (
    MULTI_SEASON_METHOD_VERSION,
    RotationSeasonPoint,
    analyze_parcel_crop_rotation,
    compute_yoy_delta,
    normalize_crop_slug,
    recompute_season_rollups,
)
from loamgrid_core.models.analytics import RollupCalibrationStatus, SeasonRollup
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.parcels import Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.operations.accounting import quantize_mm, quantize_money, quantize_qty, to_decimal
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)

_ZERO = Decimal("0")
_TEN = Decimal("10")
_THOUSAND = Decimal("1000")

ANALYTICS_ADVISORY_NOTE = (
    "Multi-season rollups summarize operator-recorded yields, costs, irrigation logs, "
    "FAO-56 water-balance estimates, and Sentinel-2 spectral indices. Compare calibrated vs. "
    "uncalibrated seasons carefully and verify field conditions before changing management."
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _ensure_fresh_rollups(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
    farm_timezone: str | None = None,
) -> None:
    """Ensure missing or stale rollups for active seasons are materialized seamlessly."""
    parcel_stmt = select(Parcel.id).where(
        Parcel.farm_id == farm_id,
        Parcel.archived_at.is_(None),
        Parcel.status != ParcelStatus.ARCHIVED,
    )
    if parcel_id is not None:
        parcel_stmt = parcel_stmt.where(Parcel.id == parcel_id)
    active_parcel_ids = list(db.execute(parcel_stmt).scalars().all())

    if not active_parcel_ids:
        existing_orphan = db.execute(
            select(SeasonRollup.id).where(SeasonRollup.farm_id == farm_id).limit(1)
        ).scalar_one_or_none()
        if existing_orphan is not None:
            recompute_season_rollups(
                db,
                farm_id,
                parcel_id=parcel_id,
                stale_only=True,
                farm_timezone=farm_timezone,
            )
            db.commit()
        return

    active_season_ids = list(
        db.execute(
            select(Season.id).where(
                Season.farm_id == farm_id,
                Season.archived_at.is_(None),
                Season.status != SeasonStatus.ARCHIVED,
                Season.parcel_id.in_(active_parcel_ids),
            )
        )
        .scalars()
        .all()
    )

    rollup_stmt = select(SeasonRollup.season_id, SeasonRollup.is_stale).where(
        SeasonRollup.farm_id == farm_id
    )
    if parcel_id is not None:
        rollup_stmt = rollup_stmt.where(SeasonRollup.parcel_id == parcel_id)
    existing_rollups = db.execute(rollup_stmt).all()
    existing_map = {sid: bool(stale) for sid, stale in existing_rollups}

    active_set = set(active_season_ids)
    has_missing = any(sid not in existing_map for sid in active_set)
    has_stale = any(stale for stale in existing_map.values())
    has_orphan = any(sid not in active_set for sid in existing_map)

    if has_missing or has_stale or has_orphan:
        recompute_season_rollups(
            db,
            farm_id,
            parcel_id=parcel_id,
            stale_only=True,
            farm_timezone=farm_timezone,
        )
        db.commit()


def _to_rollup_item(
    r: SeasonRollup,
    parcel: Parcel,
) -> ParcelSeasonRollupItem:
    econ_items = [
        RollupCurrencyEconomicsItem.model_validate(item)
        for item in (r.economics_by_currency_json or [])
    ]
    return ParcelSeasonRollupItem(
        id=r.id,
        farm_id=r.farm_id,
        parcel_id=r.parcel_id,
        parcel_code=parcel.parcel_code,
        parcel_name=parcel.name,
        season_id=r.season_id,
        season_year=int(r.season_year),
        crop_name=r.crop_name,
        crop_slug=r.crop_slug,
        crop_family=r.crop_family,
        sowing_date=r.sowing_date,
        harvest_date=r.harvest_date,
        parcel_area_ha=str(r.parcel_area_ha),
        harvest_count=int(r.harvest_count),
        total_harvest_kg=str(r.total_harvest_kg) if r.total_harvest_kg is not None else None,
        yield_t_ha=str(r.yield_t_ha) if r.yield_t_ha is not None else None,
        phi_warning_count=int(r.phi_warning_count),
        water_balance_status=r.water_balance_status,
        water_balance_days_computed=int(r.water_balance_days_computed),
        total_precip_mm=str(r.total_precip_mm) if r.total_precip_mm is not None else None,
        effective_precip_mm=(
            str(r.effective_precip_mm) if r.effective_precip_mm is not None else None
        ),
        irrigation_mm=str(r.irrigation_mm) if r.irrigation_mm is not None else None,
        total_et0_mm=str(r.total_et0_mm) if r.total_et0_mm is not None else None,
        total_etc_mm=str(r.total_etc_mm) if r.total_etc_mm is not None else None,
        peak_deficit_mm=str(r.peak_deficit_mm) if r.peak_deficit_mm is not None else None,
        total_gdd=str(r.total_gdd) if r.total_gdd is not None else None,
        water_use_efficiency_kg_m3=(
            str(r.water_use_efficiency_kg_m3)
            if r.water_use_efficiency_kg_m3 is not None
            else None
        ),
        calibration_status=r.calibration_status,
        calibration_source=r.calibration_source,
        taw_mm_used=float(r.taw_mm_used),
        ready_scene_count=int(r.ready_scene_count),
        cloudy_scene_count=int(r.cloudy_scene_count),
        peak_ndvi=r.peak_ndvi,
        peak_ndvi_date=r.peak_ndvi_date,
        mean_ndvi=r.mean_ndvi,
        integrated_ndvi=r.integrated_ndvi,
        peak_ndmi=r.peak_ndmi,
        mean_ndmi=r.mean_ndmi,
        spectral_20m_disclosed=bool(r.spectral_20m_disclosed),
        applied_n_kg_ha=str(r.applied_n_kg_ha),
        applied_p2o5_kg_ha=str(r.applied_p2o5_kg_ha),
        applied_k2o_kg_ha=str(r.applied_k2o_kg_ha),
        application_count=int(r.application_count),
        scouting_event_count=int(r.scouting_event_count),
        economics_by_currency=econ_items,
        is_stale=bool(r.is_stale),
        method_version=r.method_version,
        computed_at=_ensure_utc(r.computed_at),
    )


def _to_yoy_schema(delta: dict[str, Decimal | None] | None) -> YoyDeltaItem | None:
    if delta is None or delta["absolute_delta"] is None:
        return None
    return YoyDeltaItem(
        absolute_delta=str(delta["absolute_delta"]),
        pct_delta=str(delta["pct_delta"]) if delta["pct_delta"] is not None else None,
    )


def _build_analytics_provenance(
    *,
    scope_id: str,
    rollups: list[SeasonRollup],
    years: list[int],
    method_name: str,
) -> ProvenanceEnvelope:
    now_utc = datetime.now(UTC)
    has_spectral = any((r.ready_scene_count > 0 or r.cloudy_scene_count > 0) for r in rollups)
    has_20m = any(r.spectral_20m_disclosed for r in rollups)
    has_rollups = len(rollups) > 0

    citations = [
        "Operator-recorded harvests, applications, and direct costs (LoamGrid)",
        "FAO Irrigation and Drainage Paper No. 56 (Allen et al., 1998)",
    ]
    if has_spectral:
        citations.append(
            "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs."
        )

    if years:
        obs_at: datetime | ObservedTimeRange = ObservedTimeRange(
            start=datetime(min(years), 1, 1, tzinfo=UTC),
            end=datetime(max(years), 12, 31, 23, 59, 59, tzinfo=UTC),
        )
    else:
        obs_at = now_utc

    retrieved_at = (
        max(_ensure_utc(r.computed_at) for r in rollups) if rollups else now_utc
    )

    assumptions = [
        (
            "Calibrated seasons (local TAW/Kc overrides) and uncalibrated default (100 mm TAW) "
            "seasons are explicitly marked and never blurred into a single unflagged baseline."
        ),
        (
            "FAO crop water productivity (kg/m3) uses total effective harvested kg over "
            "((effective_precip_mm + irrigation_mm) * 10 * area_ha)."
        ),
        (
            "Missing or fallow years emit explicit null values with connectNulls=false; "
            "distinct ISO-4217 currencies are strictly isolated."
        ),
    ]
    if has_20m:
        assumptions.append(
            "NDMI (B11 SWIR) and NDRE (B05 red-edge) retain 20 m native Sentinel-2 resolution; "
            "bilinear resampling to 10 m does not create 10 m spatial detail."
        )

    return ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED if has_spectral else DataKind.OBSERVED,
        epistemic_badge=(
            EpistemicBadge.ESTIMATED if has_rollups else EpistemicBadge.INSUFFICIENT_INPUTS
        ),
        source_name="LoamGrid Multi-Season Analytics & Rollup Ledger",
        source_identifier=scope_id,
        source_citation=" | ".join(citations),
        retrieved_at=retrieved_at,
        observed_at=obs_at,
        method_name=method_name,
        method_version=MULTI_SEASON_METHOD_VERSION,
        spatial_resolution_m=20.0 if has_20m else (10.0 if has_spectral else None),
        resampling_method="bilinear" if has_20m else None,
        uncertainty=UncertaintySpec(
            metric="season_rollup_count",
            value=len(rollups),
            unit="parcel_seasons",
            notes=(
                "Combines MEASURED farm ledger outputs with ESTIMATED FAO-56 water-balance and "
                "Sentinel-2 spectral metrics; check per-season calibration_status and missing inputs."
            ),
        ),
        assumptions=assumptions,
        missing_inputs=[] if has_rollups else ["seasons"],
        advisory_boundary_note=ANALYTICS_ADVISORY_NOTE,
    )


def get_multi_season_analytics(
    db: Session,
    *,
    farm: Farm,
    parcel_id: uuid.UUID | None = None,
    crop_slug: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    currency_code: str | None = None,
    auto_compute_missing: bool = True,
) -> MultiSeasonAnalyticsResponse:
    """Return materialized multi-season parcel rollups, continuous yearly series, and YoY deltas."""
    if start_year is not None and end_year is not None and end_year < start_year:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="end_year must be greater than or equal to start_year.",
        )

    if parcel_id is not None:
        target_parcel = db.get(Parcel, parcel_id)
        if target_parcel is None or target_parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        if target_parcel.farm_id != farm.id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Parcel does not belong to this farm.",
            )

    if auto_compute_missing:
        _ensure_fresh_rollups(
            db,
            farm_id=farm.id,
            parcel_id=parcel_id,
            farm_timezone=farm.timezone,
        )

    parcels = list(
        db.execute(
            select(Parcel).where(
                Parcel.farm_id == farm.id,
                Parcel.archived_at.is_(None),
                Parcel.status != ParcelStatus.ARCHIVED,
            )
        )
        .scalars()
        .all()
    )
    parcel_by_id = {p.id: p for p in parcels}

    # Fetch all farm (or parcel-scoped) rollups to populate available filter facets
    facet_stmt = (
        select(SeasonRollup)
        .where(SeasonRollup.farm_id == farm.id)
        .order_by(
            SeasonRollup.season_year.asc(),
            SeasonRollup.sowing_date.asc().nulls_last(),
            SeasonRollup.created_at.asc(),
        )
    )
    if parcel_id is not None:
        facet_stmt = facet_stmt.where(SeasonRollup.parcel_id == parcel_id)
    all_scope_rollups = [
        r for r in db.execute(facet_stmt).scalars().all() if r.parcel_id in parcel_by_id
    ]

    available_years = sorted({int(r.season_year) for r in all_scope_rollups})
    crop_map: dict[str, CropOptionItem] = {}
    all_currencies_set: set[str] = set()
    for r in all_scope_rollups:
        if r.crop_slug not in crop_map:
            crop_map[r.crop_slug] = CropOptionItem(
                crop_slug=r.crop_slug,
                crop_name=r.crop_name,
                crop_family=r.crop_family,
            )
        for econ in r.economics_by_currency_json or []:
            code = str(econ.get("currency_code") or "").strip().upper()
            if code:
                all_currencies_set.add(code)

    available_crops = sorted(crop_map.values(), key=lambda c: c.crop_name.lower())
    available_currencies = sorted(all_currencies_set)

    normalized_crop_filter = normalize_crop_slug(crop_slug) if crop_slug else None
    filtered_rollups = [
        r
        for r in all_scope_rollups
        if (normalized_crop_filter is None or r.crop_slug == normalized_crop_filter)
        and (start_year is None or int(r.season_year) >= start_year)
        and (end_year is None or int(r.season_year) <= end_year)
    ]

    selected_currency: str | None = None
    if currency_code:
        clean_cur = currency_code.strip().upper()
        if len(clean_cur) != 3 or not clean_cur.isalpha():
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="currency_code must be a 3-letter ISO currency code.",
            )
        selected_currency = clean_cur
    elif available_currencies:
        selected_currency = available_currencies[0]

    rollup_items = [_to_rollup_item(r, parcel_by_id[r.parcel_id]) for r in filtered_rollups]

    # Build continuous year axis min_year..max_year (emitting explicit null on fallow/missing years)
    yearly_series: list[YearlyFarmSeriesPoint] = []
    if filtered_rollups or (start_year is not None and end_year is not None):
        if filtered_rollups:
            min_y = start_year if start_year is not None else min(int(r.season_year) for r in filtered_rollups)
            max_y = end_year if end_year is not None else max(int(r.season_year) for r in filtered_rollups)
        else:
            assert start_year is not None and end_year is not None
            min_y, max_y = start_year, end_year

        by_year: dict[int, list[SeasonRollup]] = defaultdict(list)
        for r in filtered_rollups:
            by_year[int(r.season_year)].append(r)

        prev_yield_val: Decimal | None = None
        prev_wue_val: Decimal | None = None
        prev_margin_ha_by_cur: dict[str, Decimal | None] = {}

        for yr in range(min_y, max_y + 1):
            yr_rows = by_year.get(yr, [])
            if not yr_rows:
                yearly_series.append(
                    YearlyFarmSeriesPoint(
                        season_year=yr,
                        has_seasons=False,
                        season_count=0,
                        parcel_count=0,
                        total_area_ha=None,
                        weighted_yield_t_ha=None,
                        weighted_wue_kg_m3=None,
                        mean_irrigation_mm=None,
                        mean_effective_precip_mm=None,
                        mean_peak_ndvi=None,
                        mean_integrated_ndvi=None,
                        calibrated_parcel_count=0,
                        uncalibrated_parcel_count=0,
                        calibration_marker="none",
                        yoy_yield_delta=None,
                        yoy_wue_delta=None,
                        economics_by_currency=[],
                    )
                )
                prev_yield_val = None
                prev_wue_val = None
                prev_margin_ha_by_cur = {}
                continue

            distinct_parcels: dict[uuid.UUID, Decimal] = {}
            cal_parcels: set[uuid.UUID] = set()
            uncal_parcels: set[uuid.UUID] = set()
            for r in yr_rows:
                distinct_parcels[r.parcel_id] = to_decimal(r.parcel_area_ha)
                if r.calibration_status == RollupCalibrationStatus.CALIBRATED:
                    cal_parcels.add(r.parcel_id)
                else:
                    uncal_parcels.add(r.parcel_id)
            uncal_only = uncal_parcels - cal_parcels
            cal_count = len(cal_parcels)
            uncal_count = len(uncal_only)
            cal_marker: Literal["calibrated", "mixed", "default_uncalibrated", "none"]
            if cal_count > 0 and uncal_count > 0:
                cal_marker = "mixed"
            elif cal_count > 0:
                cal_marker = "calibrated"
            else:
                cal_marker = "default_uncalibrated"

            total_area = quantize_qty(sum(distinct_parcels.values(), _ZERO))

            # Area-weighted yield
            harv_kg_sum = _ZERO
            harv_area_sum = _ZERO
            for r in yr_rows:
                if r.total_harvest_kg is not None and r.harvested_area_ha is not None and r.harvested_area_ha > _ZERO:
                    harv_kg_sum += to_decimal(r.total_harvest_kg)
                    harv_area_sum += to_decimal(r.harvested_area_ha)
            weighted_yield = (
                quantize_qty((harv_kg_sum / _THOUSAND) / harv_area_sum)
                if harv_kg_sum > _ZERO and harv_area_sum > _ZERO
                else None
            )

            # Physical area-weighted water productivity (kg / m3)
            wue_kg_sum = _ZERO
            wue_m3_sum = _ZERO
            for r in yr_rows:
                if (
                    r.water_use_efficiency_kg_m3 is not None
                    and r.total_harvest_kg is not None
                    and r.total_harvest_kg > _ZERO
                ):
                    eff_p = to_decimal(r.effective_precip_mm) if r.effective_precip_mm is not None else _ZERO
                    irrig = to_decimal(r.irrigation_mm) if r.irrigation_mm is not None else _ZERO
                    w_m3 = (eff_p + irrig) * _TEN * to_decimal(r.parcel_area_ha)
                    if w_m3 > _ZERO:
                        wue_kg_sum += to_decimal(r.total_harvest_kg)
                        wue_m3_sum += w_m3
            weighted_wue = (
                quantize_qty(wue_kg_sum / wue_m3_sum)
                if wue_kg_sum > _ZERO and wue_m3_sum > _ZERO
                else None
            )

            # Area-weighted irrigation & effective precip
            irrig_num = _ZERO
            irrig_den = _ZERO
            eff_num = _ZERO
            eff_den = _ZERO
            for r in yr_rows:
                area_d = to_decimal(r.parcel_area_ha)
                if r.irrigation_mm is not None and area_d > _ZERO:
                    irrig_num += to_decimal(r.irrigation_mm) * area_d
                    irrig_den += area_d
                if r.effective_precip_mm is not None and area_d > _ZERO:
                    eff_num += to_decimal(r.effective_precip_mm) * area_d
                    eff_den += area_d
            mean_irrig = quantize_mm(irrig_num / irrig_den) if irrig_den > _ZERO else None
            mean_eff = quantize_mm(eff_num / eff_den) if eff_den > _ZERO else None

            peak_ndvis = [float(r.peak_ndvi) for r in yr_rows if r.peak_ndvi is not None]
            int_ndvis = [float(r.integrated_ndvi) for r in yr_rows if r.integrated_ndvi is not None]
            mean_peak_ndvi = (
                round(sum(peak_ndvis) / len(peak_ndvis), 4) if peak_ndvis else None
            )
            mean_int_ndvi = (
                round(sum(int_ndvis) / len(int_ndvis), 3) if int_ndvis else None
            )

            # Currency-isolated yearly financial rollup
            cur_buckets: dict[str, list[tuple[Decimal, dict[str, object]]]] = defaultdict(list)
            for r in yr_rows:
                area_d = to_decimal(r.parcel_area_ha)
                for econ in r.economics_by_currency_json or []:
                    code = str(econ.get("currency_code") or "").strip().upper()
                    if code:
                        cur_buckets[code].append((area_d, econ))

            yr_econ_list: list[YearlyCurrencySeriesItem] = []
            next_margin_ha_map: dict[str, Decimal | None] = {}
            for code in sorted(cur_buckets.keys()):
                entries = cur_buckets[code]
                has_any_cost = any(e.get("direct_cost") is not None for _, e in entries)
                has_any_rev = any(e.get("gross_revenue") is not None for _, e in entries)

                sum_cost = (
                    quantize_money(
                        sum(
                            (to_decimal(str(e["direct_cost"])) for _, e in entries if e.get("direct_cost") is not None),
                            _ZERO,
                        )
                    )
                    if has_any_cost
                    else None
                )
                sum_rev = (
                    quantize_money(
                        sum(
                            (
                                to_decimal(str(e["gross_revenue"]))
                                for _, e in entries
                                if e.get("gross_revenue") is not None
                            ),
                            _ZERO,
                        )
                    )
                    if has_any_rev
                    else None
                )
                cost_area = sum((a for a, e in entries if e.get("direct_cost") is not None), _ZERO)
                rev_area = sum((a for a, e in entries if e.get("gross_revenue") is not None), _ZERO)

                cost_ha = (
                    quantize_money(sum_cost / cost_area)
                    if sum_cost is not None and cost_area > _ZERO
                    else None
                )
                rev_ha = (
                    quantize_money(sum_rev / rev_area)
                    if sum_rev is not None and rev_area > _ZERO
                    else None
                )

                if has_any_cost and has_any_rev and sum_cost is not None and sum_rev is not None:
                    # Only compute net margin across seasons that have BOTH cost & revenue or overall year totals
                    net_m = quantize_money(sum_rev - sum_cost)
                    margin_ha_val = (
                        quantize_money(net_m / total_area) if total_area > _ZERO else None
                    )
                    econ_st: Literal[
                        "computed",
                        "cost_only_missing_revenue",
                        "revenue_only_missing_cost",
                        "insufficient_inputs",
                    ] = "computed"
                elif has_any_cost and not has_any_rev:
                    net_m = None
                    margin_ha_val = None
                    econ_st = "cost_only_missing_revenue"
                elif has_any_rev and not has_any_cost:
                    net_m = None
                    margin_ha_val = None
                    econ_st = "revenue_only_missing_cost"
                else:
                    net_m = None
                    margin_ha_val = None
                    econ_st = "insufficient_inputs"

                margin_delta = _to_yoy_schema(
                    compute_yoy_delta(margin_ha_val, prev_margin_ha_by_cur.get(code))
                )
                next_margin_ha_map[code] = margin_ha_val

                yr_econ_list.append(
                    YearlyCurrencySeriesItem(
                        currency_code=code,
                        direct_cost=str(sum_cost) if sum_cost is not None else None,
                        cost_per_ha=str(cost_ha) if cost_ha is not None else None,
                        gross_revenue=str(sum_rev) if sum_rev is not None else None,
                        revenue_per_ha=str(rev_ha) if rev_ha is not None else None,
                        net_margin=str(net_m) if net_m is not None else None,
                        margin_per_ha=str(margin_ha_val) if margin_ha_val is not None else None,
                        economics_status=econ_st,
                        yoy_margin_per_ha_delta=margin_delta,
                    )
                )

            yoy_yield = _to_yoy_schema(compute_yoy_delta(weighted_yield, prev_yield_val))
            yoy_wue = _to_yoy_schema(compute_yoy_delta(weighted_wue, prev_wue_val))
            prev_yield_val = weighted_yield
            prev_wue_val = weighted_wue
            prev_margin_ha_by_cur = next_margin_ha_map

            yearly_series.append(
                YearlyFarmSeriesPoint(
                    season_year=yr,
                    has_seasons=True,
                    season_count=len(yr_rows),
                    parcel_count=len(distinct_parcels),
                    total_area_ha=str(total_area),
                    weighted_yield_t_ha=str(weighted_yield) if weighted_yield is not None else None,
                    weighted_wue_kg_m3=str(weighted_wue) if weighted_wue is not None else None,
                    mean_irrigation_mm=str(mean_irrig) if mean_irrig is not None else None,
                    mean_effective_precip_mm=str(mean_eff) if mean_eff is not None else None,
                    mean_peak_ndvi=mean_peak_ndvi,
                    mean_integrated_ndvi=mean_int_ndvi,
                    calibrated_parcel_count=cal_count,
                    uncalibrated_parcel_count=uncal_count,
                    calibration_marker=cal_marker,
                    yoy_yield_delta=yoy_yield,
                    yoy_wue_delta=yoy_wue,
                    economics_by_currency=yr_econ_list,
                )
            )

    rotation_summary: ParcelRotationSummarySchema | None = None
    if parcel_id is not None:
        pts = [
            RotationSeasonPoint(
                season_id=r.season_id,
                season_year=int(r.season_year),
                crop_name=r.crop_name,
                crop_slug=r.crop_slug,
                crop_family=r.crop_family,
                sowing_date=r.sowing_date,
                yield_t_ha=r.yield_t_ha,
                calibration_status=r.calibration_status.value,
            )
            for r in all_scope_rollups
        ]
        rot = analyze_parcel_crop_rotation(pts)
        rotation_summary = ParcelRotationSummarySchema(
            parcel_id=parcel_id,
            total_seasons=rot.total_seasons,
            distinct_crops=rot.distinct_crops,
            distinct_families=rot.distinct_families,
            consecutive_same_crop_count=rot.consecutive_same_crop_count,
            streaks=[
                RotationStreakItem(
                    crop_slug=s.crop_slug,
                    crop_name=s.crop_name,
                    start_year=s.start_year,
                    end_year=s.end_year,
                    season_count=s.season_count,
                )
                for s in rot.streaks
            ],
            observations=rot.observations,
        )

    scope_id = f"parcel:{parcel_id}" if parcel_id is not None else f"farm:{farm.id}"
    return MultiSeasonAnalyticsResponse(
        data=MultiSeasonAnalyticsData(
            farm_id=farm.id,
            parcel_id=parcel_id,
            selected_currency_code=selected_currency,
            available_years=available_years,
            available_crops=available_crops,
            available_currencies=available_currencies,
            parcel_rollups=rollup_items,
            yearly_farm_series=yearly_series,
            rotation_summary=rotation_summary,
        ),
        provenance=_build_analytics_provenance(
            scope_id=scope_id,
            rollups=filtered_rollups,
            years=[p.season_year for p in yearly_series] if yearly_series else available_years,
            method_name=(
                "Parcel multi-season rollup, FAO crop water productivity, and rotation history"
                if parcel_id is not None
                else "Farm multi-season analytics, area-weighted YoY trends, and currency-isolated margins"
            ),
        ),
    )


def get_crop_rotation_matrix(
    db: Session,
    *,
    farm: Farm,
) -> CropRotationMatrixResponse:
    """Return parcel x year crop-rotation matrix and non-prescriptive consecutive-crop alerts."""
    _ensure_fresh_rollups(db, farm_id=farm.id, farm_timezone=farm.timezone)

    parcels = list(
        db.execute(
            select(Parcel)
            .where(
                Parcel.farm_id == farm.id,
                Parcel.archived_at.is_(None),
                Parcel.status != ParcelStatus.ARCHIVED,
            )
            .order_by(Parcel.parcel_code.asc(), Parcel.name.asc())
        )
        .scalars()
        .all()
    )
    parcel_ids = {p.id for p in parcels}

    rollups = list(
        db.execute(
            select(SeasonRollup)
            .where(SeasonRollup.farm_id == farm.id)
            .order_by(
                SeasonRollup.season_year.asc(),
                SeasonRollup.sowing_date.asc().nulls_last(),
                SeasonRollup.created_at.asc(),
            )
        )
        .scalars()
        .all()
    )
    rollups_by_parcel: dict[uuid.UUID, list[SeasonRollup]] = defaultdict(list)
    all_years_set: set[int] = set()
    for r in rollups:
        if r.parcel_id in parcel_ids:
            rollups_by_parcel[r.parcel_id].append(r)
            all_years_set.add(int(r.season_year))

    years = (
        list(range(min(all_years_set), max(all_years_set) + 1)) if all_years_set else []
    )
    rows: list[ParcelRotationRow] = []
    streak_parcels = 0

    for p in parcels:
        p_rollups = rollups_by_parcel.get(p.id, [])
        pts = [
            RotationSeasonPoint(
                season_id=r.season_id,
                season_year=int(r.season_year),
                crop_name=r.crop_name,
                crop_slug=r.crop_slug,
                crop_family=r.crop_family,
                sowing_date=r.sowing_date,
                yield_t_ha=r.yield_t_ha,
                calibration_status=r.calibration_status.value,
            )
            for r in p_rollups
        ]
        rot = analyze_parcel_crop_rotation(pts)
        if rot.consecutive_same_crop_count >= 2:
            streak_parcels += 1

        rollup_by_sid = {r.season_id: r for r in p_rollups}
        cells = [
            RotationCellItem(
                season_id=pt.season_id,
                season_year=pt.season_year,
                crop_name=pt.crop_name,
                crop_slug=pt.crop_slug,
                crop_family=pt.crop_family,
                yield_t_ha=str(pt.yield_t_ha) if pt.yield_t_ha is not None else None,
                calibration_status=rollup_by_sid[pt.season_id].calibration_status,
                taw_mm_used=float(rollup_by_sid[pt.season_id].taw_mm_used),
            )
            for pt in rot.ordered_seasons
        ]
        rows.append(
            ParcelRotationRow(
                parcel_id=p.id,
                parcel_code=p.parcel_code,
                parcel_name=p.name,
                area_ha=str(quantize_qty(Decimal(str(p.area_ha)))),
                seasons=cells,
                distinct_crop_count=len(rot.distinct_crops),
                distinct_family_count=len(rot.distinct_families),
                consecutive_same_crop_count=rot.consecutive_same_crop_count,
                streaks=[
                    RotationStreakItem(
                        crop_slug=s.crop_slug,
                        crop_name=s.crop_name,
                        start_year=s.start_year,
                        end_year=s.end_year,
                        season_count=s.season_count,
                    )
                    for s in rot.streaks
                ],
                observations=rot.observations,
            )
        )

    valid_rollups = [r for r in rollups if r.parcel_id in parcel_ids]
    return CropRotationMatrixResponse(
        data=CropRotationMatrixData(
            farm_id=farm.id,
            years=years,
            parcels=rows,
            parcels_with_streak_count=streak_parcels,
        ),
        provenance=_build_analytics_provenance(
            scope_id=f"farm:{farm.id}:rotation",
            rollups=valid_rollups,
            years=years,
            method_name="Chronological parcel crop-rotation family and consecutive-crop analysis",
        ),
    )


def refresh_farm_season_rollups(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: RefreshAnalyticsRequest,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher,
) -> RefreshAnalyticsResponse:
    """Recompute farm season_rollups synchronously or enqueue async worker job."""
    if payload.parcel_id is not None:
        parcel = db.get(Parcel, payload.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        if parcel.farm_id != farm.id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Parcel does not belong to this farm.",
            )

    if payload.async_mode:
        dedupe = f"analytics:{farm.id}:{payload.parcel_id or 'all'}:refresh"
        job, _existed = dispatcher.enqueue_unique(
            db,
            job_type="analytics.refresh_season_rollups",
            dedupe_key=dedupe,
            payload={
                "farm_id": str(farm.id),
                "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
                "stale_only": bool(payload.stale_only),
            },
            farm_id=farm.id,
            resource_type="parcel" if payload.parcel_id else "farm",
            resource_id=payload.parcel_id or farm.id,
            triggered_by_user_id=actor.id,
            stage_label="queued",
        )
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="season_rollups.refresh",
            resource_type="farm",
            resource_id=str(farm.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={
                "async_mode": True,
                "job_id": str(job.id),
                "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
            },
        )
        db.commit()
        dispatcher.dispatch_after_commit(job)
        return RefreshAnalyticsResponse(
            farm_id=farm.id,
            async_mode=True,
            job_id=job.id,
            seasons_computed=0,
            stale_cleared=0,
            orphans_deleted=0,
            computed_at=datetime.now(UTC),
        )

    result = recompute_season_rollups(
        db,
        farm.id,
        parcel_id=payload.parcel_id,
        stale_only=payload.stale_only,
        farm_timezone=farm.timezone,
    )
    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="season_rollups.refresh",
        resource_type="farm",
        resource_id=str(farm.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "async_mode": False,
            "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
            "seasons_computed": result.seasons_computed,
            "stale_cleared": result.stale_cleared,
            "orphans_deleted": result.orphans_deleted,
        },
    )
    db.commit()
    return RefreshAnalyticsResponse(
        farm_id=farm.id,
        async_mode=False,
        job_id=None,
        seasons_computed=result.seasons_computed,
        stale_cleared=result.stale_cleared,
        orphans_deleted=result.orphans_deleted,
        computed_at=result.computed_at,
    )
