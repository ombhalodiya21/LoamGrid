# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from loamgrid_core.benchmarks.quartiles import (
    BENCHMARK_METHOD_VERSION,
    MIN_COHORT_FARMS,
    coarsen_calibrated_fraction,
    compute_decimal_quartiles,
    metric_consent_category,
    metric_unit,
    normalize_crop_slug,
    normalize_region_code,
)
from loamgrid_core.models.benchmarks import (
    BenchmarkMetricCode,
    BenchmarkOptIn,
    CooperativeBenchmark,
)
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    MeasurementUnit,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.weather import WaterBalance, WaterBalanceStatus

_QUANT_4 = Decimal("0.0001")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_THOUSAND = Decimal("1000")
_TEN = Decimal("10")


def _dec(val: Decimal | int | float | str) -> Decimal:
    return val if isinstance(val, Decimal) else Decimal(str(val))


def _q4(val: Decimal) -> Decimal:
    return val.quantize(_QUANT_4, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class FarmCohortContribution:
    """Single area-weighted farm observation for one (crop_slug, season_year, metric, currency)."""

    farm_id: uuid.UUID
    crop_slug: str
    season_year: int
    metric_code: BenchmarkMetricCode
    currency_code: str
    unit: str
    value: Decimal
    parcel_count: int
    is_calibrated: bool


@dataclass(frozen=True, slots=True)
class RecomputeBenchmarksResult:
    """Sanitized summary returned by cohort recomputation."""

    cohorts_published: int
    cohorts_suppressed_under_k5: int
    cohorts_pruned: int
    opted_in_farms_evaluated: int
    computed_at: datetime


def _is_consent_enabled(opt_in: BenchmarkOptIn, metric_code: BenchmarkMetricCode) -> bool:
    cat = metric_consent_category(metric_code)
    if cat == "yield":
        return bool(opt_in.share_yield)
    if cat == "water_efficiency":
        return bool(opt_in.share_water_efficiency)
    if cat == "nutrients":
        return bool(opt_in.share_nutrients)
    if cat == "economics":
        return bool(opt_in.share_economics)
    return False


def compute_farm_season_metrics(
    db: Session,
    farm_id: uuid.UUID,
    *,
    crop_slug: str | None = None,
    season_year: int | None = None,
) -> list[FarmCohortContribution]:
    """Aggregate non-archived parcel records into one area-weighted observation per crop-season."""
    target_slug = normalize_crop_slug(crop_slug) if crop_slug is not None else None

    parcels = list(
        db.execute(
            select(Parcel).where(
                Parcel.farm_id == farm_id,
                Parcel.archived_at.is_(None),
                Parcel.status != ParcelStatus.ARCHIVED,
            )
        )
        .scalars()
        .all()
    )
    if not parcels:
        return []
    parcel_by_id = {p.id: p for p in parcels}
    active_parcel_ids = set(parcel_by_id.keys())

    seasons_query = select(Season).where(
        Season.farm_id == farm_id,
        Season.archived_at.is_(None),
        Season.status != SeasonStatus.ARCHIVED,
        Season.parcel_id.in_(active_parcel_ids),
    )
    if season_year is not None:
        seasons_query = seasons_query.where(Season.season_year == season_year)
    seasons = list(db.execute(seasons_query).scalars().all())
    if not seasons:
        return []

    preset_ids = {s.crop_preset_id for s in seasons if s.crop_preset_id is not None}
    preset_slug_by_id: dict[uuid.UUID, str] = {}
    if preset_ids:
        for preset in db.execute(select(CropPreset).where(CropPreset.id.in_(preset_ids))).scalars():
            preset_slug_by_id[preset.id] = normalize_crop_slug(preset.slug)

    season_by_id: dict[uuid.UUID, Season] = {}
    season_slug_by_id: dict[uuid.UUID, str] = {}
    # Group seasons by (crop_slug, season_year)
    seasons_by_group: dict[tuple[str, int], list[Season]] = defaultdict(list)
    parcel_year_seasons: dict[tuple[uuid.UUID, int], list[Season]] = defaultdict(list)

    for s in seasons:
        if s.crop_preset_id is not None and s.crop_preset_id in preset_slug_by_id:
            s_slug = preset_slug_by_id[s.crop_preset_id]
        else:
            s_slug = normalize_crop_slug(s.crop_name)
        if target_slug is not None and s_slug != target_slug:
            continue
        season_by_id[s.id] = s
        season_slug_by_id[s.id] = s_slug
        seasons_by_group[(s_slug, int(s.season_year))].append(s)
        parcel_year_seasons[(s.parcel_id, int(s.season_year))].append(s)

    if not seasons_by_group:
        return []

    # Active parcel or season calibrations
    calibrations = list(
        db.execute(
            select(ParcelCalibration).where(
                ParcelCalibration.farm_id == farm_id,
                ParcelCalibration.archived_at.is_(None),
                ParcelCalibration.is_active.is_(True),
                ParcelCalibration.parcel_id.in_(active_parcel_ids),
            )
        )
        .scalars()
        .all()
    )
    calibrated_season_ids = {c.season_id for c in calibrations if c.season_id is not None}
    calibrated_parcel_wide_ids = {c.parcel_id for c in calibrations if c.season_id is None}

    # Harvest records (non-archived, on active parcels)
    harvests = list(
        db.execute(
            select(HarvestRecord).where(
                HarvestRecord.farm_id == farm_id,
                HarvestRecord.archived_at.is_(None),
                HarvestRecord.parcel_id.in_(active_parcel_ids),
            )
        )
        .scalars()
        .all()
    )

    # Direct parcel-linked cost entries (non-archived, non-overhead, active parcels only)
    costs = list(
        db.execute(
            select(CostEntry).where(
                CostEntry.farm_id == farm_id,
                CostEntry.archived_at.is_(None),
                CostEntry.parcel_id.is_not(None),
                CostEntry.parcel_id.in_(active_parcel_ids),
            )
        )
        .scalars()
        .all()
    )

    # Application logs + input catalog items
    app_rows = list(
        db.execute(
            select(ApplicationLog, InputCatalogItem)
            .outerjoin(InputCatalogItem, ApplicationLog.input_item_id == InputCatalogItem.id)
            .where(
                ApplicationLog.farm_id == farm_id,
                ApplicationLog.archived_at.is_(None),
                ApplicationLog.parcel_id.in_(active_parcel_ids),
            )
        ).all()
    )

    # Computed water balances (strictly status == COMPUTED)
    relevant_season_ids = set(season_by_id.keys())
    wb_rows = list(
        db.execute(
            select(WaterBalance).where(
                WaterBalance.farm_id == farm_id,
                WaterBalance.season_id.in_(relevant_season_ids),
                WaterBalance.status == WaterBalanceStatus.COMPUTED,
            )
        )
        .scalars()
        .all()
    )

    # Group harvests by (crop_slug, season_year)
    harvests_by_group: dict[tuple[str, int], list[HarvestRecord]] = defaultdict(list)
    for h in harvests:
        if h.season_id is not None and h.season_id in season_by_id:
            s = season_by_id[h.season_id]
            key = (season_slug_by_id[s.id], int(s.season_year))
            harvests_by_group[key].append(h)
        elif h.season_id is None:
            # Unlinked harvest on active parcel: match unambiguous single season in same year & crop
            h_slug = normalize_crop_slug(h.crop_name)
            candidates = [
                s
                for s in parcel_year_seasons.get((h.parcel_id, int(h.harvested_at.year)), [])
                if season_slug_by_id[s.id] == h_slug
            ]
            if len(candidates) == 1:
                s = candidates[0]
                key = (h_slug, int(s.season_year))
                harvests_by_group[key].append(h)

    # Group direct parcel-linked costs by (crop_slug, season_year)
    costs_by_group: dict[tuple[str, int], list[CostEntry]] = defaultdict(list)
    for c in costs:
        if c.parcel_id is None or c.parcel_id not in active_parcel_ids:
            continue
        if c.season_id is not None and c.season_id in season_by_id:
            s = season_by_id[c.season_id]
            if c.parcel_id == s.parcel_id:
                costs_by_group[(season_slug_by_id[s.id], int(s.season_year))].append(c)
        elif c.season_id is None:
            candidates = parcel_year_seasons.get((c.parcel_id, int(c.incurred_on.year)), [])
            if len(candidates) == 1:
                s = candidates[0]
                costs_by_group[(season_slug_by_id[s.id], int(s.season_year))].append(c)

    # Group application logs by (crop_slug, season_year)
    apps_by_group: dict[tuple[str, int], list[tuple[ApplicationLog, InputCatalogItem | None]]] = (
        defaultdict(list)
    )
    for app_log, catalog_item in app_rows:
        if app_log.season_id is not None and app_log.season_id in season_by_id:
            s = season_by_id[app_log.season_id]
            apps_by_group[(season_slug_by_id[s.id], int(s.season_year))].append(
                (app_log, catalog_item)
            )
        elif app_log.season_id is None:
            candidates = parcel_year_seasons.get(
                (app_log.parcel_id, int(app_log.applied_local_date.year)), []
            )
            if len(candidates) == 1:
                s = candidates[0]
                apps_by_group[(season_slug_by_id[s.id], int(s.season_year))].append(
                    (app_log, catalog_item)
                )

    # Group water balances by (parcel_id, season_id)
    wb_totals_by_season: dict[uuid.UUID, tuple[Decimal, Decimal]] = {}
    wb_eff_accum: dict[uuid.UUID, Decimal] = defaultdict(lambda: _ZERO)
    wb_irrig_accum: dict[uuid.UUID, Decimal] = defaultdict(lambda: _ZERO)
    wb_seasons_present: set[uuid.UUID] = set()
    for wb in wb_rows:
        wb_seasons_present.add(wb.season_id)
        if wb.effective_precip_mm is not None:
            wb_eff_accum[wb.season_id] += _dec(wb.effective_precip_mm)
        wb_irrig_accum[wb.season_id] += _dec(wb.irrigation_mm)
    for sid in wb_seasons_present:
        wb_totals_by_season[sid] = (wb_eff_accum[sid], wb_irrig_accum[sid])

    contributions: list[FarmCohortContribution] = []

    for group_key in sorted(seasons_by_group.keys()):
        g_slug, g_year = group_key
        group_seasons = seasons_by_group[group_key]
        group_parcel_ids = {s.parcel_id for s in group_seasons}
        parcel_count = len(group_parcel_ids)
        if parcel_count == 0:
            continue

        total_crop_area_ha = sum(
            (_dec(parcel_by_id[pid].area_ha) for pid in group_parcel_ids),
            _ZERO,
        )
        if total_crop_area_ha <= _ZERO:
            continue

        is_calibrated = any(
            (s.id in calibrated_season_ids or s.parcel_id in calibrated_parcel_wide_ids)
            for s in group_seasons
        )

        # 1. Yield (t/ha)
        g_harvests = harvests_by_group.get(group_key, [])
        if g_harvests:
            total_harvest_kg = sum(
                (
                    _dec(h.dry_quantity_kg if h.dry_quantity_kg is not None else h.gross_quantity_kg)
                    for h in g_harvests
                ),
                _ZERO,
            )
            total_harvest_area_ha = sum((_dec(h.harvested_area_ha) for h in g_harvests), _ZERO)
            if total_harvest_kg > _ZERO and total_harvest_area_ha > _ZERO:
                yield_t_ha = _q4((total_harvest_kg / _THOUSAND) / total_harvest_area_ha)
                contributions.append(
                    FarmCohortContribution(
                        farm_id=farm_id,
                        crop_slug=g_slug,
                        season_year=g_year,
                        metric_code=BenchmarkMetricCode.YIELD_T_HA,
                        currency_code="N/A",
                        unit=metric_unit(BenchmarkMetricCode.YIELD_T_HA),
                        value=yield_t_ha,
                        parcel_count=len({h.parcel_id for h in g_harvests}),
                        is_calibrated=is_calibrated,
                    )
                )

        # 2. Seasonal irrigation depth & Water Use Efficiency (only on computed water_balances)
        wb_area_sum = _ZERO
        weighted_irrig_sum = _ZERO
        wb_parcel_ids: set[uuid.UUID] = set()
        water_m3_by_parcel: dict[uuid.UUID, Decimal] = {}

        for s in group_seasons:
            if s.id not in wb_totals_by_season:
                continue
            p_area = _dec(parcel_by_id[s.parcel_id].area_ha)
            if p_area <= _ZERO:
                continue
            eff_mm, irrig_mm = wb_totals_by_season[s.id]
            wb_parcel_ids.add(s.parcel_id)
            wb_area_sum += p_area
            weighted_irrig_sum += irrig_mm * p_area
            total_depth_mm = eff_mm + irrig_mm
            if total_depth_mm > _ZERO:
                water_m3_by_parcel[s.parcel_id] = (
                    water_m3_by_parcel.get(s.parcel_id, _ZERO)
                    + (total_depth_mm * _TEN * p_area)
                )

        if wb_area_sum > _ZERO:
            mean_irrig_mm = _q4(weighted_irrig_sum / wb_area_sum)
            contributions.append(
                FarmCohortContribution(
                    farm_id=farm_id,
                    crop_slug=g_slug,
                    season_year=g_year,
                    metric_code=BenchmarkMetricCode.IRRIGATION_MM_SEASON,
                    currency_code="N/A",
                    unit=metric_unit(BenchmarkMetricCode.IRRIGATION_MM_SEASON),
                    value=mean_irrig_mm,
                    parcel_count=len(wb_parcel_ids),
                    is_calibrated=is_calibrated,
                )
            )

        if g_harvests and water_m3_by_parcel:
            # Pair parcels that have both positive harvest and positive computed water input
            harvest_kg_by_parcel: dict[uuid.UUID, Decimal] = defaultdict(lambda: _ZERO)
            for h in g_harvests:
                eff_kg = _dec(
                    h.dry_quantity_kg if h.dry_quantity_kg is not None else h.gross_quantity_kg
                )
                harvest_kg_by_parcel[h.parcel_id] += eff_kg
            paired_pids = set(harvest_kg_by_parcel.keys()) & set(water_m3_by_parcel.keys())
            if paired_pids:
                paired_kg = sum((harvest_kg_by_parcel[pid] for pid in paired_pids), _ZERO)
                paired_m3 = sum((water_m3_by_parcel[pid] for pid in paired_pids), _ZERO)
                if paired_kg > _ZERO and paired_m3 > _ZERO:
                    wue = _q4(paired_kg / paired_m3)
                    contributions.append(
                        FarmCohortContribution(
                            farm_id=farm_id,
                            crop_slug=g_slug,
                            season_year=g_year,
                            metric_code=BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3,
                            currency_code="N/A",
                            unit=metric_unit(BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3),
                            value=wue,
                            parcel_count=len(paired_pids),
                            is_calibrated=is_calibrated,
                        )
                    )

        # 3. Applied N, P2O5, K2O (kg/ha)
        g_apps = apps_by_group.get(group_key, [])
        n_total_kg = _ZERO
        p_total_kg = _ZERO
        k_total_kg = _ZERO
        has_n = False
        has_p = False
        has_k = False
        nutrient_parcel_ids: set[uuid.UUID] = set()

        for app_log, cat_item in g_apps:
            if (
                cat_item is None
                or app_log.quantity_total is None
                or app_log.unit not in (MeasurementUnit.KG, MeasurementUnit.G)
            ):
                continue
            qty = _dec(app_log.quantity_total)
            if qty <= _ZERO:
                continue
            mass_kg = qty if app_log.unit == MeasurementUnit.KG else (qty / _THOUSAND)
            if cat_item.n_pct is not None:
                has_n = True
                n_total_kg += mass_kg * (_dec(cat_item.n_pct) / _HUNDRED)
                nutrient_parcel_ids.add(app_log.parcel_id)
            if cat_item.p2o5_pct is not None:
                has_p = True
                p_total_kg += mass_kg * (_dec(cat_item.p2o5_pct) / _HUNDRED)
                nutrient_parcel_ids.add(app_log.parcel_id)
            if cat_item.k2o_pct is not None:
                has_k = True
                k_total_kg += mass_kg * (_dec(cat_item.k2o_pct) / _HUNDRED)
                nutrient_parcel_ids.add(app_log.parcel_id)

        n_parcels = len(nutrient_parcel_ids) or parcel_count
        if has_n:
            contributions.append(
                FarmCohortContribution(
                    farm_id=farm_id,
                    crop_slug=g_slug,
                    season_year=g_year,
                    metric_code=BenchmarkMetricCode.APPLIED_N_KG_HA,
                    currency_code="N/A",
                    unit=metric_unit(BenchmarkMetricCode.APPLIED_N_KG_HA),
                    value=_q4(n_total_kg / total_crop_area_ha),
                    parcel_count=n_parcels,
                    is_calibrated=is_calibrated,
                )
            )
        if has_p:
            contributions.append(
                FarmCohortContribution(
                    farm_id=farm_id,
                    crop_slug=g_slug,
                    season_year=g_year,
                    metric_code=BenchmarkMetricCode.APPLIED_P2O5_KG_HA,
                    currency_code="N/A",
                    unit=metric_unit(BenchmarkMetricCode.APPLIED_P2O5_KG_HA),
                    value=_q4(p_total_kg / total_crop_area_ha),
                    parcel_count=n_parcels,
                    is_calibrated=is_calibrated,
                )
            )
        if has_k:
            contributions.append(
                FarmCohortContribution(
                    farm_id=farm_id,
                    crop_slug=g_slug,
                    season_year=g_year,
                    metric_code=BenchmarkMetricCode.APPLIED_K2O_KG_HA,
                    currency_code="N/A",
                    unit=metric_unit(BenchmarkMetricCode.APPLIED_K2O_KG_HA),
                    value=_q4(k_total_kg / total_crop_area_ha),
                    parcel_count=n_parcels,
                    is_calibrated=is_calibrated,
                )
            )

        # 4. Direct parcel-linked economics strictly grouped by ISO-4217 currency_code (NEVER blended)
        g_costs = [
            c
            for c in costs_by_group.get(group_key, [])
            if c.parcel_id is not None and c.parcel_id in group_parcel_ids
        ]
        costs_by_currency: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        cost_currencies_present: set[str] = set()
        for c in g_costs:
            ccy = c.currency_code.strip().upper()
            if not ccy or ccy == "N/A":
                continue
            cost_currencies_present.add(ccy)
            costs_by_currency[ccy] += _dec(c.amount)

        rev_by_currency: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        rev_currencies_present: set[str] = set()
        for h in g_harvests:
            if h.gross_revenue is None or not h.currency_code:
                continue
            ccy = h.currency_code.strip().upper()
            if not ccy or ccy == "N/A":
                continue
            rev_currencies_present.add(ccy)
            rev_by_currency[ccy] += _dec(h.gross_revenue)

        for ccy in sorted(cost_currencies_present | rev_currencies_present):
            has_cost = ccy in cost_currencies_present
            has_rev = ccy in rev_currencies_present
            if has_cost:
                cost_per_ha = _q4(costs_by_currency[ccy] / total_crop_area_ha)
                contributions.append(
                    FarmCohortContribution(
                        farm_id=farm_id,
                        crop_slug=g_slug,
                        season_year=g_year,
                        metric_code=BenchmarkMetricCode.COST_PER_HA,
                        currency_code=ccy,
                        unit=metric_unit(BenchmarkMetricCode.COST_PER_HA, ccy),
                        value=cost_per_ha,
                        parcel_count=parcel_count,
                        is_calibrated=is_calibrated,
                    )
                )
            if has_rev:
                rev_per_ha = _q4(rev_by_currency[ccy] / total_crop_area_ha)
                contributions.append(
                    FarmCohortContribution(
                        farm_id=farm_id,
                        crop_slug=g_slug,
                        season_year=g_year,
                        metric_code=BenchmarkMetricCode.GROSS_REVENUE_PER_HA,
                        currency_code=ccy,
                        unit=metric_unit(BenchmarkMetricCode.GROSS_REVENUE_PER_HA, ccy),
                        value=rev_per_ha,
                        parcel_count=parcel_count,
                        is_calibrated=is_calibrated,
                    )
                )
            if has_cost and has_rev:
                net_per_ha = _q4(
                    (rev_by_currency[ccy] - costs_by_currency[ccy]) / total_crop_area_ha
                )
                contributions.append(
                    FarmCohortContribution(
                        farm_id=farm_id,
                        crop_slug=g_slug,
                        season_year=g_year,
                        metric_code=BenchmarkMetricCode.NET_MARGIN_PER_HA,
                        currency_code=ccy,
                        unit=metric_unit(BenchmarkMetricCode.NET_MARGIN_PER_HA, ccy),
                        value=net_per_ha,
                        parcel_count=parcel_count,
                        is_calibrated=is_calibrated,
                    )
                )

    return contributions


CohortKey = tuple[str, str, str, int, BenchmarkMetricCode, str]
MetricGroupKey = tuple[str, str, int, BenchmarkMetricCode, str]


def _acquire_advisory_locks(
    db: Session,
    countries_filter: set[str] | None,
) -> None:
    """Acquire deterministic per-country Postgres advisory locks inside the active transaction."""
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    if countries_filter is not None:
        lock_countries = sorted(countries_filter)
    else:
        farm_cc = set(db.execute(select(Farm.country_code).distinct()).scalars().all())
        bench_cc = set(
            db.execute(select(CooperativeBenchmark.country_code).distinct()).scalars().all()
        )
        lock_countries = sorted(
            {str(c).strip().upper() for c in (farm_cc | bench_cc) if c and str(c).strip()}
        )
    for country_code in lock_countries:
        lock_key = f"coop_benchmarks:{country_code}"
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": lock_key},
        )


def _persist_cohort_row(
    db: Session,
    *,
    key: CohortKey,
    farm_map: dict[uuid.UUID, Decimal],
    parcel_map: dict[uuid.UUID, int],
    calibrated_map: dict[uuid.UUID, bool],
    unit: str,
    existing_row: CooperativeBenchmark | None,
    now: datetime,
) -> tuple[bool, bool]:
    """Persist or prune one cohort row; returns (published, pruned)."""
    quartiles = compute_decimal_quartiles(farm_map, min_k=MIN_COHORT_FARMS)
    if quartiles is None:
        if existing_row is not None:
            db.delete(existing_row)
            return False, True
        return False, False

    total_parcels = sum(parcel_map.values())
    calibrated_count = sum(1 for cal in calibrated_map.values() if cal)
    cal_fraction = coarsen_calibrated_fraction(calibrated_count, quartiles.cohort_farm_count)

    country, reg, c_slug, s_year, m_code, ccy = key
    if existing_row is not None:
        existing_row.cohort_farm_count = quartiles.cohort_farm_count
        existing_row.cohort_parcel_count = max(total_parcels, quartiles.cohort_farm_count)
        existing_row.calibrated_farm_fraction = cal_fraction
        existing_row.unit = unit
        existing_row.p25_value = quartiles.p25
        existing_row.p50_value = quartiles.p50
        existing_row.p75_value = quartiles.p75
        existing_row.iqr_value = quartiles.iqr
        existing_row.method_version = BENCHMARK_METHOD_VERSION
        existing_row.computed_at = now
    else:
        db.add(
            CooperativeBenchmark(
                country_code=country,
                region_code=reg,
                crop_slug=c_slug,
                season_year=s_year,
                metric_code=m_code,
                currency_code=ccy,
                cohort_farm_count=quartiles.cohort_farm_count,
                cohort_parcel_count=max(total_parcels, quartiles.cohort_farm_count),
                calibrated_farm_fraction=cal_fraction,
                unit=unit,
                p25_value=quartiles.p25,
                p50_value=quartiles.p50,
                p75_value=quartiles.p75,
                iqr_value=quartiles.iqr,
                method_version=BENCHMARK_METHOD_VERSION,
                computed_at=now,
            )
        )
    return True, False


def recompute_cooperative_benchmarks(
    db: Session,
    *,
    scope_country_codes: Sequence[str] | None = None,
    scope_crop_slugs: Sequence[str] | None = None,
    scope_season_years: Sequence[int] | None = None,
) -> RecomputeBenchmarksResult:
    """Recompute materialized k >= 5 cooperative benchmarks and immediately prune cohorts < 5."""
    now = datetime.now(UTC)

    countries_filter = (
        {c.strip().upper() for c in scope_country_codes if c.strip()}
        if scope_country_codes
        else None
    )
    crops_filter = (
        {normalize_crop_slug(c) for c in scope_crop_slugs if c.strip()}
        if scope_crop_slugs
        else None
    )
    years_filter = (
        {int(y) for y in scope_season_years}
        if scope_season_years
        else None
    )

    _acquire_advisory_locks(db, countries_filter)

    farm_stmt = (
        select(Farm, BenchmarkOptIn)
        .join(BenchmarkOptIn, BenchmarkOptIn.farm_id == Farm.id)
        .where(
            Farm.archived_at.is_(None),
            BenchmarkOptIn.is_opted_in.is_(True),
        )
    )
    if countries_filter is not None:
        farm_stmt = farm_stmt.where(Farm.country_code.in_(countries_filter))

    opted_farms = list(db.execute(farm_stmt).all())

    cohort_values: dict[CohortKey, dict[uuid.UUID, Decimal]] = defaultdict(dict)
    cohort_parcels: dict[CohortKey, dict[uuid.UUID, int]] = defaultdict(dict)
    cohort_calibrated: dict[CohortKey, dict[uuid.UUID, bool]] = defaultdict(dict)
    cohort_units: dict[CohortKey, str] = {}

    for farm, opt_in in opted_farms:
        country = farm.country_code.strip().upper()
        region = normalize_region_code(opt_in.region_code)

        # Single crop / year filters only passed when length == 1 to avoid missing multiple
        single_crop = next(iter(crops_filter)) if crops_filter and len(crops_filter) == 1 else None
        single_year = next(iter(years_filter)) if years_filter and len(years_filter) == 1 else None

        contributions = compute_farm_season_metrics(
            db,
            farm.id,
            crop_slug=single_crop,
            season_year=single_year,
        )
        for item in contributions:
            if crops_filter is not None and item.crop_slug not in crops_filter:
                continue
            if years_filter is not None and item.season_year not in years_filter:
                continue
            if not _is_consent_enabled(opt_in, item.metric_code):
                continue

            regions_for_item = [region]
            if region != "NATIONAL":
                regions_for_item.append("NATIONAL")

            for reg in regions_for_item:
                key: CohortKey = (
                    country,
                    reg,
                    item.crop_slug,
                    item.season_year,
                    item.metric_code,
                    item.currency_code,
                )
                cohort_values[key][farm.id] = item.value
                cohort_parcels[key][farm.id] = max(
                    item.parcel_count,
                    cohort_parcels[key].get(farm.id, 0),
                )
                cohort_calibrated[key][farm.id] = item.is_calibrated
                cohort_units[key] = item.unit

    # Load existing CooperativeBenchmark rows within the exact scope so sub-5 cohorts are pruned
    existing_stmt = select(CooperativeBenchmark)
    if countries_filter is not None:
        existing_stmt = existing_stmt.where(CooperativeBenchmark.country_code.in_(countries_filter))
    if crops_filter is not None:
        existing_stmt = existing_stmt.where(CooperativeBenchmark.crop_slug.in_(crops_filter))
    if years_filter is not None:
        existing_stmt = existing_stmt.where(CooperativeBenchmark.season_year.in_(years_filter))

    existing_rows = list(db.execute(existing_stmt).scalars().all())
    existing_by_key: dict[CohortKey, CooperativeBenchmark] = {
        (
            row.country_code.upper(),
            row.region_code.upper(),
            row.crop_slug,
            int(row.season_year),
            row.metric_code,
            row.currency_code.upper(),
        ): row
        for row in existing_rows
    }

    # Group by (country, crop_slug, season_year, metric_code, currency_code) for
    # complementary Regional-vs-National differencing protection.
    grouped_keys: dict[MetricGroupKey, list[CohortKey]] = defaultdict(list)
    for key in cohort_values:
        country, _reg, c_slug, s_year, m_code, ccy = key
        grouped_keys[(country, c_slug, s_year, m_code, ccy)].append(key)

    cohorts_published = 0
    cohorts_suppressed_under_k5 = 0
    cohorts_pruned = 0

    for group_key in sorted(grouped_keys.keys(), key=lambda g: (g[0], g[1], g[2], g[3].value, g[4])):
        keys_in_group = grouped_keys[group_key]
        regional_keys = sorted((k for k in keys_in_group if k[1] != "NATIONAL"), key=lambda k: k[1])
        national_key = next((k for k in keys_in_group if k[1] == "NATIONAL"), None)

        published_regional_farm_ids: set[uuid.UUID] = set()
        for key in regional_keys:
            existing_row = existing_by_key.pop(key, None)
            published, pruned = _persist_cohort_row(
                db,
                key=key,
                farm_map=cohort_values[key],
                parcel_map=cohort_parcels[key],
                calibrated_map=cohort_calibrated[key],
                unit=cohort_units[key],
                existing_row=existing_row,
                now=now,
            )
            if published:
                cohorts_published += 1
                published_regional_farm_ids.update(cohort_values[key].keys())
            else:
                cohorts_suppressed_under_k5 += 1
                if pruned:
                    cohorts_pruned += 1

        if national_key is not None:
            existing_row = existing_by_key.pop(national_key, None)
            nat_farm_map = cohort_values[national_key]
            remainder_farm_ids = set(nat_farm_map.keys()) - published_regional_farm_ids
            # Suppress NATIONAL whenever 1..4 farms sit outside published regional cohorts
            # so Regional vs National subtraction can never isolate those 1..4 farms.
            if 0 < len(remainder_farm_ids) < MIN_COHORT_FARMS:
                cohorts_suppressed_under_k5 += 1
                if existing_row is not None:
                    db.delete(existing_row)
                    cohorts_pruned += 1
            else:
                published, pruned = _persist_cohort_row(
                    db,
                    key=national_key,
                    farm_map=nat_farm_map,
                    parcel_map=cohort_parcels[national_key],
                    calibrated_map=cohort_calibrated[national_key],
                    unit=cohort_units[national_key],
                    existing_row=existing_row,
                    now=now,
                )
                if published:
                    cohorts_published += 1
                else:
                    cohorts_suppressed_under_k5 += 1
                    if pruned:
                        cohorts_pruned += 1

    # Delete any previously materialized rows in scope that now have 0 contributors
    for stale_row in existing_by_key.values():
        db.delete(stale_row)
        cohorts_pruned += 1

    db.flush()

    return RecomputeBenchmarksResult(
        cohorts_published=cohorts_published,
        cohorts_suppressed_under_k5=cohorts_suppressed_under_k5,
        cohorts_pruned=cohorts_pruned,
        opted_in_farms_evaluated=len(opted_farms),
        computed_at=now,
    )
