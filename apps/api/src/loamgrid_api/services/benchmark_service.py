# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.benchmarks import (
    BenchmarkCohortOptionItem,
    BenchmarkCohortsListResponse,
    BenchmarkCompareData,
    BenchmarkCompareResponse,
    BenchmarkMetricComparisonItem,
    BenchmarkOptInMutationResponse,
    BenchmarkOptInResponse,
    RefreshBenchmarksResponse,
    RevokeBenchmarkOptInResponse,
    UpdateBenchmarkOptInRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.benchmarks.aggregator import (
    FarmCohortContribution,
    compute_farm_season_metrics,
    recompute_cooperative_benchmarks,
)
from loamgrid_core.benchmarks.quartiles import (
    BENCHMARK_METHOD_VERSION,
    CONSENT_VERSION,
    classify_quartile_band,
    coarsen_fraction_to_tenth,
    format_cohort_size_band,
    is_monetary_metric,
    metric_consent_category,
    metric_unit,
    normalize_crop_slug,
    normalize_region_code,
)
from loamgrid_core.config import Settings, get_settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.benchmarks import (
    BenchmarkMetricCode,
    BenchmarkOptIn,
    CooperativeBenchmark,
)
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.operations import CostEntry, HarvestRecord
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ProvenanceEnvelope,
    UncertaintySpec,
)

CONSENT_TERMS: tuple[str, ...] = (
    "Minimum k >= 5 distinct opted-in farms required before any quartile cohort is published.",
    (
        "Quartiles only (p25, p50 median, p75, IQR) — individual farm values, IDs, "
        "min, and max are never stored or exposed."
    ),
    (
        "Monetary metrics (cost/ha, revenue/ha, net margin/ha) are strictly isolated "
        "by ISO-4217 currency and require explicit opt-in."
    ),
    (
        "Revocation is synchronous and immediate: your farm's contributions are removed "
        "and any cohort falling below 5 farms is deleted instantly."
    ),
)

_METRIC_LABELS: dict[BenchmarkMetricCode, str] = {
    BenchmarkMetricCode.YIELD_T_HA: "Harvest Yield",
    BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3: "Water Use Efficiency",
    BenchmarkMetricCode.IRRIGATION_MM_SEASON: "Seasonal Irrigation",
    BenchmarkMetricCode.APPLIED_N_KG_HA: "Applied Nitrogen (N)",
    BenchmarkMetricCode.APPLIED_P2O5_KG_HA: "Applied Phosphorus (P2O5)",
    BenchmarkMetricCode.APPLIED_K2O_KG_HA: "Applied Potassium (K2O)",
    BenchmarkMetricCode.COST_PER_HA: "Direct Cost / ha",
    BenchmarkMetricCode.GROSS_REVENUE_PER_HA: "Gross Revenue / ha",
    BenchmarkMetricCode.NET_MARGIN_PER_HA: "Net Margin / ha",
}

_PHYSICAL_METRICS: tuple[BenchmarkMetricCode, ...] = (
    BenchmarkMetricCode.YIELD_T_HA,
    BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3,
    BenchmarkMetricCode.IRRIGATION_MM_SEASON,
    BenchmarkMetricCode.APPLIED_N_KG_HA,
    BenchmarkMetricCode.APPLIED_P2O5_KG_HA,
    BenchmarkMetricCode.APPLIED_K2O_KG_HA,
)

_MONETARY_METRICS: tuple[BenchmarkMetricCode, ...] = (
    BenchmarkMetricCode.COST_PER_HA,
    BenchmarkMetricCode.GROSS_REVENUE_PER_HA,
    BenchmarkMetricCode.NET_MARGIN_PER_HA,
)


def _default_region_for_farm(farm: Farm) -> str:
    return normalize_region_code(farm.country_code or "NATIONAL")


def _crop_label_from_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("_") if part) or slug


def _opt_in_to_response(farm: Farm, opt_in: BenchmarkOptIn | None) -> BenchmarkOptInResponse:
    if opt_in is None:
        return BenchmarkOptInResponse(
            farm_id=farm.id,
            country_code=farm.country_code.upper(),
            is_opted_in=False,
            region_code=_default_region_for_farm(farm),
            share_yield=True,
            share_water_efficiency=True,
            share_nutrients=True,
            share_economics=False,
            consent_version=CONSENT_VERSION,
            opted_in_by_user_id=None,
            opted_in_at=None,
            revoked_by_user_id=None,
            revoked_at=None,
            consent_terms=list(CONSENT_TERMS),
        )
    return BenchmarkOptInResponse(
        farm_id=farm.id,
        country_code=farm.country_code.upper(),
        is_opted_in=bool(opt_in.is_opted_in),
        region_code=normalize_region_code(opt_in.region_code),
        share_yield=bool(opt_in.share_yield),
        share_water_efficiency=bool(opt_in.share_water_efficiency),
        share_nutrients=bool(opt_in.share_nutrients),
        share_economics=bool(opt_in.share_economics),
        consent_version=opt_in.consent_version,
        opted_in_by_user_id=opt_in.opted_in_by_user_id,
        opted_in_at=opt_in.opted_in_at,
        revoked_by_user_id=opt_in.revoked_by_user_id,
        revoked_at=opt_in.revoked_at,
        consent_terms=list(CONSENT_TERMS),
    )


def get_benchmark_opt_in(db: Session, *, farm: Farm) -> BenchmarkOptInResponse:
    """Return farm's cooperative benchmarking opt-in record or strict opt-out defaults."""
    opt_in = db.execute(
        select(BenchmarkOptIn).where(BenchmarkOptIn.farm_id == farm.id)
    ).scalar_one_or_none()
    return _opt_in_to_response(farm, opt_in)


def update_benchmark_opt_in(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: UpdateBenchmarkOptInRequest,
    request_id: str,
    ip_address: str,
    settings: Settings | None = None,
) -> BenchmarkOptInMutationResponse:
    """Create or update consent and synchronously recompute affected country cohorts."""
    now = datetime.now(UTC)
    resolved_settings = settings or get_settings()
    region = normalize_region_code(payload.region_code)

    # Lock parent Farm row and BenchmarkOptIn row to serialize concurrent consent flips
    db.execute(
        select(Farm.id)
        .where(Farm.id == farm.id, Farm.archived_at.is_(None))
        .with_for_update()
    ).scalar_one_or_none()
    opt_in = db.execute(
        select(BenchmarkOptIn)
        .where(BenchmarkOptIn.farm_id == farm.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if (
        payload.is_opted_in
        and opt_in is not None
        and not opt_in.is_opted_in
        and opt_in.revoked_at is not None
    ):
        cooldown_hours = resolved_settings.BENCHMARK_REOPTIN_COOLDOWN_HOURS
        if cooldown_hours > 0:
            revoked_at = (
                opt_in.revoked_at
                if opt_in.revoked_at.tzinfo is not None
                else opt_in.revoked_at.replace(tzinfo=UTC)
            )
            cooldown_delta = timedelta(hours=cooldown_hours)
            elapsed = now - revoked_at
            if elapsed < cooldown_delta:
                retry_after = max(1, int((cooldown_delta - elapsed).total_seconds()) + 1)
                raise AppError(
                    status_code=429,
                    code="rate_limited",
                    message=(
                        f"Cooperative benchmarking re-opt-in is limited for {cooldown_hours} hours "
                        "after revocation to prevent cohort probing."
                    ),
                    details={
                        "reason": "benchmark_reoptin_cooldown",
                        "cooldown_hours": cooldown_hours,
                        "retry_after_seconds": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )

    if opt_in is None:
        opt_in = BenchmarkOptIn(
            farm_id=farm.id,
            is_opted_in=payload.is_opted_in,
            region_code=region,
            share_yield=payload.share_yield,
            share_water_efficiency=payload.share_water_efficiency,
            share_nutrients=payload.share_nutrients,
            share_economics=payload.share_economics if payload.is_opted_in else False,
            consent_version=CONSENT_VERSION,
            opted_in_by_user_id=actor.id if payload.is_opted_in else None,
            opted_in_at=now if payload.is_opted_in else None,
            revoked_by_user_id=None if payload.is_opted_in else actor.id,
            revoked_at=None if payload.is_opted_in else now,
        )
        db.add(opt_in)
    else:
        opt_in.region_code = region
        opt_in.share_yield = payload.share_yield
        opt_in.share_water_efficiency = payload.share_water_efficiency
        opt_in.share_nutrients = payload.share_nutrients
        opt_in.share_economics = payload.share_economics
        opt_in.consent_version = CONSENT_VERSION

        if payload.is_opted_in:
            if not opt_in.is_opted_in:
                opt_in.opted_in_at = now
                opt_in.opted_in_by_user_id = actor.id
            opt_in.is_opted_in = True
            opt_in.revoked_at = None
            opt_in.revoked_by_user_id = None
        else:
            opt_in.is_opted_in = False
            opt_in.share_economics = False
            opt_in.revoked_at = now
            opt_in.revoked_by_user_id = actor.id

    opt_in.updated_at = now
    db.flush()

    recompute_res = recompute_cooperative_benchmarks(
        db,
        scope_country_codes=[farm.country_code],
    )

    record_audit_event(
        db,
        action="benchmark_opt_in.update",
        resource_type="benchmark_opt_in",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(opt_in.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "is_opted_in": opt_in.is_opted_in,
            "region_code": opt_in.region_code,
            "share_yield": opt_in.share_yield,
            "share_water_efficiency": opt_in.share_water_efficiency,
            "share_nutrients": opt_in.share_nutrients,
            "share_economics": opt_in.share_economics,
            "cohorts_published": recompute_res.cohorts_published,
            "cohorts_pruned": recompute_res.cohorts_pruned,
        },
    )
    db.commit()
    db.refresh(opt_in)

    base = _opt_in_to_response(farm, opt_in)
    return BenchmarkOptInMutationResponse(
        **base.model_dump(),
        cohorts_recomputed=recompute_res.cohorts_published,
        cohorts_pruned_under_k5=recompute_res.cohorts_pruned,
        recomputed_synchronously=True,
    )


def revoke_benchmark_opt_in(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
) -> RevokeBenchmarkOptInResponse:
    """Immediately revoke cooperative participation and purge/recompute country cohorts."""
    now = datetime.now(UTC)
    db.execute(
        select(Farm.id)
        .where(Farm.id == farm.id, Farm.archived_at.is_(None))
        .with_for_update()
    ).scalar_one_or_none()
    opt_in = db.execute(
        select(BenchmarkOptIn)
        .where(BenchmarkOptIn.farm_id == farm.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if opt_in is None:
        opt_in = BenchmarkOptIn(
            farm_id=farm.id,
            is_opted_in=False,
            region_code=_default_region_for_farm(farm),
            share_yield=True,
            share_water_efficiency=True,
            share_nutrients=True,
            share_economics=False,
            consent_version=CONSENT_VERSION,
            revoked_by_user_id=actor.id,
            revoked_at=now,
        )
        db.add(opt_in)
    else:
        opt_in.is_opted_in = False
        opt_in.share_economics = False
        opt_in.revoked_by_user_id = actor.id
        opt_in.revoked_at = now
        opt_in.updated_at = now

    db.flush()

    recompute_res = recompute_cooperative_benchmarks(
        db,
        scope_country_codes=[farm.country_code],
    )

    record_audit_event(
        db,
        action="benchmark_opt_in.revoke",
        resource_type="benchmark_opt_in",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(opt_in.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "is_opted_in": False,
            "cohorts_published": recompute_res.cohorts_published,
            "cohorts_pruned": recompute_res.cohorts_pruned,
        },
    )
    db.commit()

    return RevokeBenchmarkOptInResponse(
        farm_id=farm.id,
        is_opted_in=False,
        share_economics=False,
        revoked_at=now,
        revoked_by_user_id=actor.id,
        cohorts_recomputed=recompute_res.cohorts_published,
        cohorts_pruned_under_k5=recompute_res.cohorts_pruned,
    )


def list_benchmark_cohorts(db: Session, *, farm: Farm) -> BenchmarkCohortsListResponse:
    """List crop-season cohorts available for this farm without exposing peer farm identities."""
    country = farm.country_code.strip().upper()
    opt_in = db.execute(
        select(BenchmarkOptIn).where(BenchmarkOptIn.farm_id == farm.id)
    ).scalar_one_or_none()
    is_opted_in = bool(opt_in and opt_in.is_opted_in)
    share_economics = bool(opt_in and opt_in.is_opted_in and opt_in.share_economics)
    default_region = (
        normalize_region_code(opt_in.region_code)
        if opt_in is not None
        else _default_region_for_farm(farm)
    )

    seasons = list(
        db.execute(
            select(Season)
            .join(Parcel, Season.parcel_id == Parcel.id)
            .where(
                Season.farm_id == farm.id,
                Season.archived_at.is_(None),
                Season.status != SeasonStatus.ARCHIVED,
                Parcel.archived_at.is_(None),
                Parcel.status != ParcelStatus.ARCHIVED,
            )
        )
        .scalars()
        .all()
    )
    preset_ids = {s.crop_preset_id for s in seasons if s.crop_preset_id is not None}
    presets = (
        {
            p.id: p
            for p in db.execute(select(CropPreset).where(CropPreset.id.in_(preset_ids))).scalars()
        }
        if preset_ids
        else {}
    )

    crop_labels: dict[str, str] = {}
    farm_pairs: set[tuple[str, int]] = set()
    for s in seasons:
        if s.crop_preset_id and s.crop_preset_id in presets:
            slug = normalize_crop_slug(presets[s.crop_preset_id].slug)
            crop_labels.setdefault(slug, presets[s.crop_preset_id].name)
        else:
            slug = normalize_crop_slug(s.crop_name)
            crop_labels.setdefault(slug, s.crop_name.strip())
        farm_pairs.add((slug, int(s.season_year)))

    # Collect currencies from farm costs & harvests
    farm_currencies: set[str] = set()
    for ccy in db.execute(
        select(CostEntry.currency_code)
        .where(CostEntry.farm_id == farm.id, CostEntry.archived_at.is_(None))
        .distinct()
    ).scalars():
        if ccy and ccy.upper() != "N/A":
            farm_currencies.add(ccy.upper())
    for h_ccy in db.execute(
        select(HarvestRecord.currency_code)
        .where(
            HarvestRecord.farm_id == farm.id,
            HarvestRecord.archived_at.is_(None),
            HarvestRecord.currency_code.is_not(None),
        )
        .distinct()
    ).scalars():
        if h_ccy and h_ccy.upper() != "N/A":
            farm_currencies.add(h_ccy.upper())

    # Materialized k >= 5 cohorts are strictly withheld unless this farm is opted in
    cohort_rows: list[CooperativeBenchmark] = (
        list(
            db.execute(
                select(CooperativeBenchmark).where(CooperativeBenchmark.country_code == country)
            )
            .scalars()
            .all()
        )
        if is_opted_in
        else []
    )

    reg_max_count: dict[tuple[str, int], int] = {}
    nat_max_count: dict[tuple[str, int], int] = {}
    cohort_currencies: dict[tuple[str, int], set[str]] = defaultdict(set)

    for row in cohort_rows:
        pair = (row.crop_slug, int(row.season_year))
        crop_labels.setdefault(row.crop_slug, _crop_label_from_slug(row.crop_slug))
        if row.currency_code and row.currency_code.upper() != "N/A":
            cohort_currencies[pair].add(row.currency_code.upper())
        reg_upper = row.region_code.upper()
        if reg_upper == default_region:
            reg_max_count[pair] = max(reg_max_count.get(pair, 0), int(row.cohort_farm_count))
        if reg_upper == "NATIONAL":
            nat_max_count[pair] = max(nat_max_count.get(pair, 0), int(row.cohort_farm_count))

    all_pairs = sorted(
        farm_pairs | set(reg_max_count.keys()) | set(nat_max_count.keys()),
        key=lambda item: (-item[1], item[0]),
    )

    items: list[BenchmarkCohortOptionItem] = []
    for slug, year in all_pairs:
        reg_cnt = reg_max_count.get((slug, year), 0)
        nat_cnt = nat_max_count.get((slug, year), 0)
        ccys = sorted(
            farm_currencies | (cohort_currencies.get((slug, year), set()) if is_opted_in else set())
        )
        items.append(
            BenchmarkCohortOptionItem(
                crop_slug=slug,
                crop_label=crop_labels.get(slug, _crop_label_from_slug(slug)),
                season_year=year,
                region_code=default_region,
                regional_cohort_available=is_opted_in and reg_cnt >= 5,
                regional_cohort_size_band=(
                    format_cohort_size_band(reg_cnt) if (is_opted_in and reg_cnt >= 5) else None
                ),
                national_cohort_available=is_opted_in and nat_cnt >= 5,
                national_cohort_size_band=(
                    format_cohort_size_band(nat_cnt) if (is_opted_in and nat_cnt >= 5) else None
                ),
                currency_codes=ccys,
            )
        )

    peer_cohorts = (
        [item for item in items if item.regional_cohort_available or item.national_cohort_available]
        if is_opted_in
        else []
    )

    return BenchmarkCohortsListResponse(
        farm_id=farm.id,
        country_code=country,
        default_region_code=default_region,
        is_opted_in=is_opted_in,
        share_economics=share_economics,
        items=items,
        peer_cohorts=peer_cohorts,
    )


def compare_farm_benchmarks(
    db: Session,
    *,
    farm: Farm,
    crop_slug: str,
    season_year: int,
    scope: Literal["regional", "national"] = "regional",
    currency_code: str | None = None,
) -> BenchmarkCompareResponse:
    """Compare farm metrics against anonymous k >= 5 cohort quartiles with strict reciprocity."""
    now = datetime.now(UTC)
    norm_slug = normalize_crop_slug(crop_slug)
    country = farm.country_code.strip().upper()
    opt_in = db.execute(
        select(BenchmarkOptIn).where(BenchmarkOptIn.farm_id == farm.id)
    ).scalar_one_or_none()

    if opt_in is None or not opt_in.is_opted_in:
        default_region = (
            normalize_region_code(opt_in.region_code)
            if opt_in is not None
            else _default_region_for_farm(farm)
        )
        resolved_region = default_region if scope == "regional" else "NATIONAL"
        return BenchmarkCompareResponse(
            data=BenchmarkCompareData(
                farm_id=farm.id,
                status="opt_in_required",
                country_code=country,
                scope=scope,
                resolved_region_code=resolved_region,
                crop_slug=norm_slug,
                season_year=season_year,
                selected_currency_code=None,
                available_currency_codes=[],
                is_opted_in=False,
                share_economics=False,
                metrics=[],
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.OBSERVED,
                epistemic_badge=EpistemicBadge.INSUFFICIENT_INPUTS,
                source_name="LoamGrid Cooperative Benchmarking Engine",
                source_identifier=f"benchmark:{country}:{resolved_region}:{norm_slug}:{season_year}",
                source_citation="Reciprocal opt-in cooperative cohort quartiles (LoamGrid).",
                retrieved_at=now,
                observed_at=now,
                method_name="Privacy-Preserving Cooperative Quartile Benchmarking",
                method_version=BENCHMARK_METHOD_VERSION,
                spatial_resolution_m=None,
                resampling_method=None,
                uncertainty=UncertaintySpec(
                    metric="k_anonymity_threshold",
                    value=5.0,
                    unit="distinct_farms",
                    notes="Reciprocal farm opt-in is required before peer quartile cohorts are visible.",
                ),
                assumptions=[
                    "Reciprocal opt-in gate withholds peer quartiles until a farm administrator opts in.",
                ],
                missing_inputs=["benchmark_opt_ins.is_opted_in"],
                advisory_boundary_note=(
                    "Cooperative quartiles are observational peer summaries, not agronomic prescriptions."
                ),
            ),
        )

    resolved_region = (
        normalize_region_code(opt_in.region_code) if scope == "regional" else "NATIONAL"
    )

    # Farm's own contributions for this crop-season
    farm_contribs = compute_farm_season_metrics(
        db,
        farm.id,
        crop_slug=norm_slug,
        season_year=season_year,
    )
    contrib_map: dict[tuple[BenchmarkMetricCode, str], FarmCohortContribution] = {
        (c.metric_code, c.currency_code.upper()): c for c in farm_contribs
    }

    # Materialized cohorts for requested scope
    scope_rows = list(
        db.execute(
            select(CooperativeBenchmark).where(
                CooperativeBenchmark.country_code == country,
                CooperativeBenchmark.region_code == resolved_region,
                CooperativeBenchmark.crop_slug == norm_slug,
                CooperativeBenchmark.season_year == season_year,
            )
        )
        .scalars()
        .all()
    )
    cohort_by_key: dict[tuple[BenchmarkMetricCode, str], CooperativeBenchmark] = {
        (r.metric_code, r.currency_code.upper()): r for r in scope_rows
    }

    national_keys: set[tuple[BenchmarkMetricCode, str]] = set()
    if scope == "regional" and resolved_region != "NATIONAL":
        nat_rows = db.execute(
            select(CooperativeBenchmark).where(
                CooperativeBenchmark.country_code == country,
                CooperativeBenchmark.region_code == "NATIONAL",
                CooperativeBenchmark.crop_slug == norm_slug,
                CooperativeBenchmark.season_year == season_year,
            )
        ).scalars()
        national_keys = {(r.metric_code, r.currency_code.upper()) for r in nat_rows}

    available_currencies = sorted(
        {
            ccy
            for _, ccy in (set(contrib_map.keys()) | set(cohort_by_key.keys()))
            if ccy != "N/A"
        }
    )

    selected_currency: str | None = None
    if currency_code is not None and currency_code.strip():
        selected_currency = currency_code.strip().upper()
    elif available_currencies:
        selected_currency = available_currencies[0]

    metrics_out: list[BenchmarkMetricComparisonItem] = []
    ready_count = 0
    latest_computed: datetime | None = None

    ordered_specs: list[tuple[BenchmarkMetricCode, str]] = [
        (m, "N/A") for m in _PHYSICAL_METRICS
    ] + [(m, selected_currency or "N/A") for m in _MONETARY_METRICS]

    for m_code, ccy in ordered_specs:
        monetary = is_monetary_metric(m_code)
        unit_label = (
            f"{ccy}/ha"
            if (monetary and ccy != "N/A")
            else ("currency/ha" if monetary else metric_unit(m_code))
        )
        category = metric_consent_category(m_code)

        farm_contrib = contrib_map.get((m_code, ccy))
        farm_val = farm_contrib.value if farm_contrib is not None else None

        is_est_metric = m_code in (
            BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3,
            BenchmarkMetricCode.IRRIGATION_MM_SEASON,
        )
        ready_badge = EpistemicBadge.ESTIMATED if is_est_metric else EpistemicBadge.MEASURED
        ready_kind = DataKind.REANALYSIS if is_est_metric else DataKind.OBSERVED

        if monetary and not opt_in.share_economics:
            metrics_out.append(
                BenchmarkMetricComparisonItem(
                    metric_code=m_code,
                    metric_label=_METRIC_LABELS[m_code],
                    category=category,
                    is_monetary=True,
                    status="economics_opt_in_required",
                    reason="economics_opt_in_required",
                    epistemic_badge=EpistemicBadge.INSUFFICIENT_INPUTS,
                    data_kind=ready_kind,
                    unit=unit_label,
                    currency_code=ccy,
                    farm_value=farm_val,
                    p25=None,
                    p50=None,
                    p75=None,
                    iqr=None,
                    cohort_size_band=None,
                    farm_quartile_band=None,
                    calibrated_farm_fraction=None,
                    national_fallback_available=False,
                    computed_at=None,
                )
            )
            continue

        cohort_row = cohort_by_key.get((m_code, ccy))
        if cohort_row is None:
            nat_available = (m_code, ccy) in national_keys
            metrics_out.append(
                BenchmarkMetricComparisonItem(
                    metric_code=m_code,
                    metric_label=_METRIC_LABELS[m_code],
                    category=category,
                    is_monetary=monetary,
                    status="insufficient_inputs",
                    reason="cohort_too_small",
                    epistemic_badge=EpistemicBadge.INSUFFICIENT_INPUTS,
                    data_kind=ready_kind,
                    unit=unit_label,
                    currency_code=ccy,
                    farm_value=farm_val,
                    p25=None,
                    p50=None,
                    p75=None,
                    iqr=None,
                    cohort_size_band=None,
                    farm_quartile_band=None,
                    calibrated_farm_fraction=None,
                    national_fallback_available=nat_available,
                    computed_at=None,
                )
            )
            continue

        ready_count += 1
        row_computed = cohort_row.computed_at
        if row_computed.tzinfo is None:
            row_computed = row_computed.replace(tzinfo=UTC)
        if latest_computed is None or row_computed > latest_computed:
            latest_computed = row_computed

        band = (
            classify_quartile_band(
                farm_val,
                cohort_row.p25_value,
                cohort_row.p50_value,
                cohort_row.p75_value,
            )
            if farm_val is not None
            else None
        )
        metrics_out.append(
            BenchmarkMetricComparisonItem(
                metric_code=m_code,
                metric_label=_METRIC_LABELS[m_code],
                category=category,
                is_monetary=monetary,
                status="ready",
                reason=None,
                epistemic_badge=ready_badge,
                data_kind=ready_kind,
                unit=cohort_row.unit,
                currency_code=cohort_row.currency_code,
                farm_value=farm_val,
                p25=cohort_row.p25_value,
                p50=cohort_row.p50_value,
                p75=cohort_row.p75_value,
                iqr=cohort_row.iqr_value,
                cohort_size_band=format_cohort_size_band(int(cohort_row.cohort_farm_count)),
                farm_quartile_band=band,
                calibrated_farm_fraction=(
                    coarsen_fraction_to_tenth(cohort_row.calibrated_farm_fraction)
                    if cohort_row.calibrated_farm_fraction is not None
                    else None
                ),
                national_fallback_available=False,
                computed_at=row_computed,
            )
        )

    overall_badge = (
        EpistemicBadge.ESTIMATED if ready_count > 0 else EpistemicBadge.INSUFFICIENT_INPUTS
    )
    missing_list = [] if ready_count > 0 else ["cooperative_benchmarks.min_k5_cohort"]

    return BenchmarkCompareResponse(
        data=BenchmarkCompareData(
            farm_id=farm.id,
            status="ready",
            country_code=country,
            scope=scope,
            resolved_region_code=resolved_region,
            crop_slug=norm_slug,
            season_year=season_year,
            selected_currency_code=selected_currency,
            available_currency_codes=available_currencies,
            is_opted_in=True,
            share_economics=bool(opt_in.share_economics),
            metrics=metrics_out,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.OBSERVED,
            epistemic_badge=overall_badge,
            source_name="LoamGrid Cooperative Benchmarking Engine",
            source_identifier=f"benchmark:{country}:{resolved_region}:{norm_slug}:{season_year}",
            source_citation="Anonymous k >= 5 cooperative cohort quartiles (LoamGrid).",
            retrieved_at=now,
            observed_at=latest_computed or now,
            method_name="Continuous Decimal Cohort Quartiles (PERCENTILE_CONT)",
            method_version=BENCHMARK_METHOD_VERSION,
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="iqr_and_k_anonymity",
                value=5.0,
                unit="min_distinct_farms",
                notes="Cohorts publish p25/p50/p75/IQR only when >= 5 distinct farms contribute; min/max are withheld.",
            ),
            assumptions=[
                "Strict k >= 5 distinct opted-in farms per cohort; multi-parcel farms count as one farm observation.",
                (
                    "Complementary Regional-vs-National suppression blocks National cohorts whenever "
                    "1..4 farms sit in suppressed regions; calibrated_farm_fraction is coarsened to 0.1."
                ),
                (
                    "Crop-specific cost_per_ha uses direct parcel-linked costs (parcel_id IS NOT NULL) "
                    "matching the crop's active parcels, excluding whole-farm overhead entries."
                ),
                (
                    "Monetary metrics are isolated strictly by ISO-4217 currency_code and never blended; "
                    "net_margin_per_ha requires both direct parcel costs and priced harvests in the same currency."
                ),
                "Virtual simulator telemetry (SYNTHETIC) and archived records are excluded.",
            ],
            missing_inputs=missing_list,
            advisory_boundary_note=(
                "Peer quartiles help contextualize farm performance and prioritize inspection; "
                "they do not account for microclimate, soil class, or input price differences."
            ),
        ),
    )


def enqueue_benchmark_refresh(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher,
) -> RefreshBenchmarksResponse:
    """Enqueue a deduplicated benchmarks.recompute_cohorts worker job for farm's country."""
    country = farm.country_code.strip().upper()
    dedupe_key = f"benchmarks:recompute:{country}"
    job, deduplicated = dispatcher.enqueue_unique(
        db,
        job_type="benchmarks.recompute_cohorts",
        dedupe_key=dedupe_key,
        farm_id=farm.id,
        resource_type="cooperative_benchmark",
        resource_id=None,
        provider=None,
        triggered_by_user_id=actor.id,
        stage_label="queued",
        progress_pct=0,
        payload={"country_code": country},
    )
    record_audit_event(
        db,
        action="benchmark_cohorts.refresh_enqueued",
        resource_type="job",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(job.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"country_code": country, "deduplicated": deduplicated},
    )
    db.commit()
    return RefreshBenchmarksResponse(
        job_id=job.id,
        job_type=job.job_type,
        status=job.status,
        deduplicated=deduplicated,
    )
