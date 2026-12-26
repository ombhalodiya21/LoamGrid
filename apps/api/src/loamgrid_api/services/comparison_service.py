# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.errors import AppError
from loamgrid_api.schemas.research import (
    ComparisonCurrencyEconomicsItem,
    ComparisonDeficitPoint,
    ComparisonParcelSummary,
    ComparisonSatellitePoint,
    CreateResearchExperimentRequest,
    DeleteResearchExperimentResponse,
    MultiParcelComparisonData,
    MultiParcelComparisonResponse,
    ParcelComparisonRequest,
    ResearchExperimentItem,
    ResearchExperimentListResponse,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_core.agromet.fao56 import (
    DEFAULT_ROOT_ZONE_TAW_MM,
    CropPresetParams,
    DailyWeatherInput,
    compute_water_balance_series,
)
from loamgrid_core.agromet.gdd import compute_gdd_series
from loamgrid_core.agromet.series import select_best_daily_series
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    MeasurementUnit,
    OperationType,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, Season, SeasonStatus
from loamgrid_core.models.research import ResearchExperiment
from loamgrid_core.models.satellite import (
    IndexSummary,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.scouting import FieldEvent
from loamgrid_core.models.soil import (
    SoilAnalyteCode,
    SoilEstimate,
    SoilEstimateStatus,
    SoilLabResult,
    SoilPropertyCode,
    SoilSample,
)
from loamgrid_core.models.telemetry import (
    Device,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.operations.accounting import (
    CostLedgerInput,
    HarvestLedgerInput,
    compute_currency_economics_summary,
    quantize_qty,
)
from loamgrid_core.operations.calibration_bridge import load_active_parcel_calibration
from loamgrid_core.operations.irrigation_bridge import load_parcel_daily_irrigation_mm
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)

COMPARE_METHOD_VERSION = "research-compare-v1.0"


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _validate_farm_parcels(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_ids: list[uuid.UUID],
) -> list[Parcel]:
    rows = list(db.execute(select(Parcel).where(Parcel.id.in_(parcel_ids))).scalars().all())
    by_id = {p.id: p for p in rows}

    ordered: list[Parcel] = []
    for pid in parcel_ids:
        parcel = by_id.get(pid)
        if parcel is not None and parcel.farm_id != farm_id:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="One or more requested parcel_ids do not belong to this farm.",
            )
        if parcel is None or parcel.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="One or more requested parcel_ids were not found or are archived.",
            )
        ordered.append(parcel)
    return ordered


def _resolve_active_or_latest_season(
    db: Session,
    *,
    parcel_id: uuid.UUID,
) -> tuple[Season | None, CropPreset | None]:
    season = (
        db.execute(
            select(Season)
            .where(
                Season.parcel_id == parcel_id,
                Season.archived_at.is_(None),
                Season.status == SeasonStatus.ACTIVE,
            )
            .order_by(Season.season_year.desc(), Season.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if season is None:
        season = (
            db.execute(
                select(Season)
                .where(Season.parcel_id == parcel_id, Season.archived_at.is_(None))
                .order_by(Season.season_year.desc(), Season.created_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
    preset = (
        db.get(CropPreset, season.crop_preset_id)
        if season is not None and season.crop_preset_id is not None
        else None
    )
    return season, preset


def compare_farm_parcels(
    db: Session,
    *,
    farm: Farm,
    payload: ParcelComparisonRequest,
) -> MultiParcelComparisonResponse:
    """Compute side-by-side multi-parcel comparison metrics without blending epistemic sources."""
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    today_local = now_utc.astimezone(tz).date()

    parcels = _validate_farm_parcels(
        db,
        farm_id=farm.id,
        parcel_ids=payload.parcel_ids,
    )
    native_res_m = 20 if payload.index_code in ("ndmi", "ndre") else 10
    target_index_enum = SpectralIndexCode(payload.index_code)

    start_dt = (
        datetime(payload.start_date.year, payload.start_date.month, payload.start_date.day, tzinfo=UTC)
        if payload.start_date is not None
        else None
    )
    end_dt_exclusive = (
        datetime(payload.end_date.year, payload.end_date.month, payload.end_date.day, tzinfo=UTC)
        + timedelta(days=1)
        if payload.end_date is not None
        else None
    )

    all_sat_dates: set[date] = set()
    all_wb_dates: set[date] = set()
    parcel_summaries: list[ComparisonParcelSummary] = []

    for parcel in parcels:
        season, preset = _resolve_active_or_latest_season(db, parcel_id=parcel.id)
        active_cal = load_active_parcel_calibration(
            db,
            parcel.id,
            season_id=season.id if season is not None else None,
        )
        taw_mm = (
            float(active_cal.taw_mm)
            if active_cal is not None and active_cal.taw_mm is not None
            else DEFAULT_ROOT_ZONE_TAW_MM
        )
        taw_source = active_cal.taw_source if active_cal is not None else "default_uncalibrated"

        # 1. Weather & FAO-56 Water Balance
        w_stmt = (
            select(WeatherRecord)
            .where(
                WeatherRecord.parcel_id == parcel.id,
                WeatherRecord.granularity == WeatherGranularity.DAILY,
            )
            .order_by(WeatherRecord.local_date.asc(), WeatherRecord.retrieved_at.desc())
        )
        if payload.start_date is not None:
            w_stmt = w_stmt.where(WeatherRecord.local_date >= payload.start_date)
        if payload.end_date is not None:
            w_stmt = w_stmt.where(WeatherRecord.local_date <= payload.end_date)
        best_weather = select_best_daily_series(list(db.execute(w_stmt).scalars().all()))
        precip_vals = [float(w.precip_mm) for w in best_weather if w.precip_mm is not None]
        total_precip_mm = round(sum(precip_vals), 2) if precip_vals else None

        irrigation_by_date = load_parcel_daily_irrigation_mm(
            db,
            parcel.id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        total_irrigation_mm = round(sum(irrigation_by_date.values()), 2)

        deficit_series: list[ComparisonDeficitPoint] = []
        total_et0_mm: float | None = None
        total_etc_mm: float | None = None
        latest_deficit_mm: float | None = None
        total_gdd: float | None = None
        wb_status = "insufficient_inputs"

        if season is not None and season.sowing_date is not None and season.sowing_date > today_local:
            wb_status = "pre_sowing"
        elif season is not None and season.sowing_date is not None and preset is not None:
            wb_stmt = (
                select(WaterBalance)
                .where(
                    WaterBalance.parcel_id == parcel.id,
                    WaterBalance.season_id == season.id,
                )
                .order_by(WaterBalance.balance_date.asc())
            )
            if payload.start_date is not None:
                wb_stmt = wb_stmt.where(WaterBalance.balance_date >= payload.start_date)
            if payload.end_date is not None:
                wb_stmt = wb_stmt.where(WaterBalance.balance_date <= payload.end_date)
            stored_wb = list(db.execute(wb_stmt).scalars().all())

            if stored_wb:
                computed_wb = [r for r in stored_wb if r.status == WaterBalanceStatus.COMPUTED]
                wb_status = "computed" if computed_wb else "insufficient_inputs"
                et0_list = [float(r.et0_mm) for r in stored_wb if r.et0_mm is not None]
                etc_list = [float(r.etc_mm) for r in stored_wb if r.etc_mm is not None]
                total_et0_mm = round(sum(et0_list), 2) if et0_list else None
                total_etc_mm = round(sum(etc_list), 2) if etc_list else None
                latest_deficit_mm = next(
                    (
                        round(float(r.cumulative_deficit_mm), 2)
                        for r in reversed(stored_wb)
                        if r.cumulative_deficit_mm is not None
                    ),
                    None,
                )
                total_gdd = next(
                    (
                        round(float(r.gdd_cumulative), 2)
                        for r in reversed(stored_wb)
                        if r.gdd_cumulative is not None
                    ),
                    None,
                )
                for r in stored_wb:
                    all_wb_dates.add(r.balance_date)
                    deficit_series.append(
                        ComparisonDeficitPoint(
                            balance_date=r.balance_date,
                            cumulative_deficit_mm=(
                                round(float(r.cumulative_deficit_mm), 2)
                                if r.cumulative_deficit_mm is not None
                                else None
                            ),
                            et0_mm=round(float(r.et0_mm), 2) if r.et0_mm is not None else None,
                            etc_mm=round(float(r.etc_mm), 2) if r.etc_mm is not None else None,
                            status=r.status.value,
                        )
                    )
            elif best_weather:
                centroid_pt = parse_point_element(parcel.centroid)
                lat = centroid_pt.lat if centroid_pt is not None else None
                daily_inputs = [
                    DailyWeatherInput(
                        local_date=w.local_date,
                        tmin_c=w.tmin_c,
                        tmax_c=w.tmax_c,
                        rh_mean_pct=w.rh_pct,
                        rh_min_pct=w.rh_min_pct,
                        rh_max_pct=w.rh_max_pct,
                        wind_2m_ms=w.wind_2m_ms,
                        solar_rad_mj_m2=w.solar_rad_mj_m2,
                        precip_mm=w.precip_mm,
                        latitude_deg=lat,
                        elevation_m=w.elevation_m if w.elevation_m is not None else 0.0,
                        irrigation_mm=0.0,
                        provider=w.provider,
                        data_kind=w.data_kind.value,
                    )
                    for w in best_weather
                ]
                preset_params = CropPresetParams(
                    slug=preset.slug,
                    name=preset.name,
                    base_temp_c=float(preset.base_temp_c),
                    upper_temp_c=float(preset.upper_temp_c),
                    kc_ini=float(preset.kc_ini),
                    kc_mid=float(preset.kc_mid),
                    kc_end=float(preset.kc_end),
                    stage_days_json={str(k): int(v) for k, v in (preset.stage_days_json or {}).items()},
                )
                wb_res = compute_water_balance_series(
                    daily_inputs,
                    season.sowing_date,
                    preset_params,
                    taw_mm=active_cal.taw_mm if active_cal else None,
                    taw_source=taw_source,
                    kc_overrides=active_cal.kc_overrides if active_cal else None,
                    calibration_id=str(active_cal.calibration_id) if active_cal else None,
                    as_of_date=today_local,
                    expected_harvest_date=season.expected_harvest_date,
                    irrigation_by_date=irrigation_by_date,
                )
                gdd_res = compute_gdd_series(
                    daily_inputs,
                    sowing_date=season.sowing_date,
                    base_temp_c=preset_params.base_temp_c,
                    upper_temp_c=preset_params.upper_temp_c,
                    as_of_date=today_local,
                    expected_harvest_date=season.expected_harvest_date,
                )
                wb_status = wb_res.status
                total_et0_mm = (
                    round(wb_res.total_et0_mm, 2) if wb_res.total_et0_mm is not None else None
                )
                total_etc_mm = (
                    round(wb_res.total_etc_mm, 2) if wb_res.total_etc_mm is not None else None
                )
                latest_deficit_mm = (
                    round(wb_res.latest_cumulative_deficit_mm, 2)
                    if wb_res.latest_cumulative_deficit_mm is not None
                    else None
                )
                total_gdd = round(gdd_res.total_gdd, 2) if gdd_res.total_gdd is not None else None
                for row in wb_res.rows:
                    all_wb_dates.add(row.balance_date)
                    deficit_series.append(
                        ComparisonDeficitPoint(
                            balance_date=row.balance_date,
                            cumulative_deficit_mm=(
                                round(row.cumulative_deficit_mm, 2)
                                if row.cumulative_deficit_mm is not None
                                else None
                            ),
                            et0_mm=round(row.et0_mm, 2) if row.et0_mm is not None else None,
                            etc_mm=round(row.etc_mm, 2) if row.etc_mm is not None else None,
                            status=row.status,
                        )
                    )
            else:
                wb_status = "unavailable"

        # 2. Satellite Index Series (null preserved on unavailable_cloudy)
        sat_stmt = (
            select(SatelliteScene)
            .where(SatelliteScene.parcel_id == parcel.id)
            .order_by(SatelliteScene.acquired_at.asc())
        )
        if start_dt is not None:
            sat_stmt = sat_stmt.where(SatelliteScene.acquired_at >= start_dt)
        if end_dt_exclusive is not None:
            sat_stmt = sat_stmt.where(SatelliteScene.acquired_at < end_dt_exclusive)
        scenes = list(db.execute(sat_stmt).scalars().all())
        scene_ids = [sc.id for sc in scenes]
        summary_by_scene: dict[uuid.UUID, IndexSummary] = {}
        if scene_ids:
            for idx_summary in (
                db.execute(
                    select(IndexSummary).where(
                        IndexSummary.scene_id.in_(scene_ids),
                        IndexSummary.index_code == target_index_enum,
                    )
                )
                .scalars()
                .all()
            ):
                summary_by_scene[idx_summary.scene_id] = idx_summary

        ready_scene_count = 0
        cloudy_scene_count = 0
        latest_sat_mean: float | None = None
        latest_valid_px: float | None = None
        sat_series: list[ComparisonSatellitePoint] = []

        for sc in scenes:
            acq_date = _ensure_utc(sc.acquired_at).astimezone(tz).date()
            all_sat_dates.add(acq_date)
            if sc.status == SatelliteSceneStatus.READY:
                ready_scene_count += 1
                matched_summary = summary_by_scene.get(sc.id)
                mean_val = (
                    round(float(matched_summary.mean_value), 4)
                    if matched_summary and matched_summary.mean_value is not None
                    else None
                )
                if mean_val is not None:
                    latest_sat_mean = mean_val
                    latest_valid_px = round(float(sc.valid_pixel_fraction), 4)
                sat_series.append(
                    ComparisonSatellitePoint(
                        acquired_date=acq_date,
                        mean_value=mean_val,
                        valid_pixel_fraction=round(float(sc.valid_pixel_fraction), 4),
                        status=sc.status.value,
                    )
                )
            else:
                if sc.status == SatelliteSceneStatus.UNAVAILABLE_CLOUDY:
                    cloudy_scene_count += 1
                sat_series.append(
                    ComparisonSatellitePoint(
                        acquired_date=acq_date,
                        mean_value=None,
                        valid_pixel_fraction=round(float(sc.valid_pixel_fraction), 4),
                        status=sc.status.value,
                    )
                )

        # 3. Soil (strictly separated ESTIMATED SoilGrids vs MEASURED Lab)
        est_rows = list(
            db.execute(
                select(SoilEstimate).where(
                    SoilEstimate.parcel_id == parcel.id,
                    SoilEstimate.depth_top_cm == 0,
                    SoilEstimate.status == SoilEstimateStatus.AVAILABLE,
                    SoilEstimate.property_code.in_([SoilPropertyCode.PHH2O, SoilPropertyCode.SOC]),
                )
            )
            .scalars()
            .all()
        )
        sg_ph = next(
            (
                round(float(r.mean_value), 2)
                for r in est_rows
                if r.property_code == SoilPropertyCode.PHH2O and r.mean_value is not None
            ),
            None,
        )
        sg_soc = next(
            (
                round(float(r.mean_value), 2)
                for r in est_rows
                if r.property_code == SoilPropertyCode.SOC and r.mean_value is not None
            ),
            None,
        )

        smp_stmt = select(SoilSample).where(
            SoilSample.parcel_id == parcel.id,
            SoilSample.archived_at.is_(None),
        )
        if payload.start_date is not None:
            smp_stmt = smp_stmt.where(SoilSample.sampled_at >= payload.start_date)
        if payload.end_date is not None:
            smp_stmt = smp_stmt.where(SoilSample.sampled_at <= payload.end_date)
        samples = list(db.execute(smp_stmt).scalars().all())
        lab_sample_count = len(samples)
        lab_mean_ph: float | None = None
        lab_mean_oc: float | None = None
        if samples:
            sample_ids = [s.id for s in samples]
            lab_res_rows = list(
                db.execute(
                    select(SoilLabResult).where(
                        SoilLabResult.sample_id.in_(sample_ids),
                        SoilLabResult.analyte_code.in_(
                            [SoilAnalyteCode.PH, SoilAnalyteCode.ORGANIC_CARBON_PCT]
                        ),
                    )
                )
                .scalars()
                .all()
            )
            ph_vals = [
                float(r.measured_value)
                for r in lab_res_rows
                if r.analyte_code == SoilAnalyteCode.PH
            ]
            oc_vals = [
                float(r.measured_value)
                for r in lab_res_rows
                if r.analyte_code == SoilAnalyteCode.ORGANIC_CARBON_PCT
            ]
            if ph_vals:
                lab_mean_ph = round(sum(ph_vals) / len(ph_vals), 2)
            if oc_vals:
                lab_mean_oc = round(sum(oc_vals) / len(oc_vals), 2)

        # 4. Operations, Nutrients, Scouting & Currency-Isolated Economics
        app_stmt = (
            select(ApplicationLog, InputCatalogItem)
            .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
            .where(
                ApplicationLog.parcel_id == parcel.id,
                ApplicationLog.archived_at.is_(None),
            )
        )
        if payload.start_date is not None:
            app_stmt = app_stmt.where(ApplicationLog.applied_local_date >= payload.start_date)
        if payload.end_date is not None:
            app_stmt = app_stmt.where(ApplicationLog.applied_local_date <= payload.end_date)

        parcel_area_dec = quantize_qty(Decimal(str(parcel.area_ha)))
        total_n_kg = Decimal("0")
        total_p_kg = Decimal("0")
        total_k_kg = Decimal("0")
        for app_row, item_row in db.execute(app_stmt).all():
            is_fert = app_row.operation_type in (
                OperationType.FERTILIZATION,
                OperationType.AMENDMENT,
            )
            has_npk = item_row is not None and (
                item_row.n_pct is not None
                or item_row.p2o5_pct is not None
                or item_row.k2o_pct is not None
            )
            if (
                (not is_fert and not has_npk)
                or item_row is None
                or app_row.quantity_total is None
                or app_row.unit not in (MeasurementUnit.KG, MeasurementUnit.G)
            ):
                continue
            mass_kg = (
                app_row.quantity_total
                if app_row.unit == MeasurementUnit.KG
                else (app_row.quantity_total / Decimal("1000"))
            )
            if item_row.n_pct is not None and item_row.n_pct > Decimal("0"):
                total_n_kg += mass_kg * (item_row.n_pct / Decimal("100"))
            if item_row.p2o5_pct is not None and item_row.p2o5_pct > Decimal("0"):
                total_p_kg += mass_kg * (item_row.p2o5_pct / Decimal("100"))
            if item_row.k2o_pct is not None and item_row.k2o_pct > Decimal("0"):
                total_k_kg += mass_kg * (item_row.k2o_pct / Decimal("100"))

        applied_n = (
            float(round(total_n_kg / parcel_area_dec, 2))
            if parcel_area_dec > Decimal("0")
            else 0.0
        )
        applied_p = (
            float(round(total_p_kg / parcel_area_dec, 2))
            if parcel_area_dec > Decimal("0")
            else 0.0
        )
        applied_k = (
            float(round(total_k_kg / parcel_area_dec, 2))
            if parcel_area_dec > Decimal("0")
            else 0.0
        )

        fe_stmt = select(func.count(FieldEvent.id)).where(
            FieldEvent.parcel_id == parcel.id,
            FieldEvent.archived_at.is_(None),
        )
        if start_dt is not None:
            fe_stmt = fe_stmt.where(FieldEvent.observed_at >= start_dt)
        if end_dt_exclusive is not None:
            fe_stmt = fe_stmt.where(FieldEvent.observed_at < end_dt_exclusive)
        scouting_count = int(db.execute(fe_stmt).scalar_one() or 0)

        cost_stmt = select(CostEntry).where(
            CostEntry.parcel_id == parcel.id,
            CostEntry.archived_at.is_(None),
        )
        if payload.start_date is not None:
            cost_stmt = cost_stmt.where(CostEntry.incurred_on >= payload.start_date)
        if payload.end_date is not None:
            cost_stmt = cost_stmt.where(CostEntry.incurred_on <= payload.end_date)
        cost_rows = list(db.execute(cost_stmt).scalars().all())

        hr_stmt = select(HarvestRecord).where(
            HarvestRecord.parcel_id == parcel.id,
            HarvestRecord.archived_at.is_(None),
        )
        if payload.start_date is not None:
            hr_stmt = hr_stmt.where(HarvestRecord.harvested_at >= payload.start_date)
        if payload.end_date is not None:
            hr_stmt = hr_stmt.where(HarvestRecord.harvested_at <= payload.end_date)
        hr_rows = list(db.execute(hr_stmt).scalars().all())

        harvest_yield_t_ha: float | None = None
        if hr_rows:
            total_t = sum(
                (Decimal(str(h.dry_quantity_kg or h.gross_quantity_kg)) / Decimal("1000"))
                for h in hr_rows
            )
            total_h_area = sum((Decimal(str(h.harvested_area_ha)) for h in hr_rows), Decimal("0"))
            if total_h_area > Decimal("0"):
                harvest_yield_t_ha = float(round(total_t / total_h_area, 3))

        econ_breakdowns = compute_currency_economics_summary(
            [
                CostLedgerInput(
                    category=c.category.value,
                    amount=c.amount,
                    currency_code=c.currency_code,
                    is_overhead=False,
                )
                for c in cost_rows
            ],
            [
                HarvestLedgerInput(
                    harvested_area_ha=h.harvested_area_ha,
                    effective_quantity_kg=h.dry_quantity_kg or h.gross_quantity_kg,
                    sale_price_per_kg=h.sale_price_per_kg,
                    gross_revenue=h.gross_revenue,
                    currency_code=h.currency_code,
                )
                for h in hr_rows
            ],
            parcel_area_dec,
        )
        econ_items = [
            ComparisonCurrencyEconomicsItem(
                currency_code=b.currency_code,
                total_cost=b.total_cost,
                cost_per_ha=b.cost_per_ha,
                gross_revenue=b.total_gross_revenue,
                net_margin_per_ha=b.margin_per_ha,
            )
            for b in econ_breakdowns
        ]

        # 5. Telemetry (observed MEASURED always separated from opt-in simulated SYNTHETIC)
        obs_stmt = (
            select(SensorReading.value)
            .join(Device, Device.id == SensorReading.device_id)
            .where(
                SensorReading.parcel_id == parcel.id,
                SensorReading.data_kind == SensorDataKind.OBSERVED,
                SensorReading.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT,
                Device.is_virtual.is_(False),
                Device.archived_at.is_(None),
            )
            .order_by(SensorReading.observed_at.desc())
            .limit(1)
        )
        if start_dt is not None:
            obs_stmt = obs_stmt.where(SensorReading.observed_at >= start_dt)
        if end_dt_exclusive is not None:
            obs_stmt = obs_stmt.where(SensorReading.observed_at < end_dt_exclusive)
        latest_obs_val = db.execute(obs_stmt).scalar_one_or_none()

        latest_sim_val: float | None = None
        if payload.include_simulated_telemetry:
            sim_stmt = (
                select(SensorReading.value)
                .join(Device, Device.id == SensorReading.device_id)
                .where(
                    SensorReading.parcel_id == parcel.id,
                    SensorReading.data_kind == SensorDataKind.SIMULATED,
                    SensorReading.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT,
                    Device.is_virtual.is_(True),
                    Device.archived_at.is_(None),
                )
                .order_by(SensorReading.observed_at.desc())
                .limit(1)
            )
            if start_dt is not None:
                sim_stmt = sim_stmt.where(SensorReading.observed_at >= start_dt)
            if end_dt_exclusive is not None:
                sim_stmt = sim_stmt.where(SensorReading.observed_at < end_dt_exclusive)
            latest_sim_val = db.execute(sim_stmt).scalar_one_or_none()

        parcel_summaries.append(
            ComparisonParcelSummary(
                parcel_id=parcel.id,
                parcel_code=parcel.parcel_code,
                name=parcel.name,
                area_ha=round(float(parcel.area_ha), 4),
                active_crop_name=season.crop_name if season is not None else None,
                taw_source=taw_source,
                taw_mm=round(taw_mm, 2),
                total_precip_mm=total_precip_mm,
                total_irrigation_mm=total_irrigation_mm,
                total_et0_mm=total_et0_mm,
                total_etc_mm=total_etc_mm,
                latest_deficit_mm=latest_deficit_mm,
                total_gdd=total_gdd,
                water_balance_status=wb_status,
                deficit_series=deficit_series,
                latest_satellite_mean=latest_sat_mean,
                latest_valid_pixel_fraction=latest_valid_px,
                native_resolution_m=native_res_m,
                ready_scene_count=ready_scene_count,
                cloudy_scene_count=cloudy_scene_count,
                satellite_series=sat_series,
                soilgrids_topsoil_ph=sg_ph,
                soilgrids_topsoil_soc_g_kg=sg_soc,
                lab_sample_count=lab_sample_count,
                lab_mean_ph=lab_mean_ph,
                lab_mean_oc_pct=lab_mean_oc,
                applied_n_kg_ha=applied_n,
                applied_p2o5_kg_ha=applied_p,
                applied_k2o_kg_ha=applied_k,
                scouting_event_count=scouting_count,
                harvest_yield_t_ha=harvest_yield_t_ha,
                economics_by_currency=econ_items,
                latest_observed_moisture_pct=(
                    round(float(latest_obs_val), 2) if latest_obs_val is not None else None
                ),
                latest_simulated_moisture_pct=(
                    round(float(latest_sim_val), 2)
                    if payload.include_simulated_telemetry and latest_sim_val is not None
                    else None
                ),
            )
        )

    aligned_sat = sorted(all_sat_dates)
    aligned_wb = sorted(all_wb_dates)
    obs_start = (
        datetime(payload.start_date.year, payload.start_date.month, payload.start_date.day, tzinfo=UTC)
        if payload.start_date is not None
        else now_utc
    )
    obs_end = (
        datetime(payload.end_date.year, payload.end_date.month, payload.end_date.day, tzinfo=UTC)
        if payload.end_date is not None
        else now_utc
    )

    provenance = ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        source_name="LoamGrid Multi-Parcel Comparison Engine",
        source_identifier=f"farm:{farm.id}:compare:{','.join(p.parcel_code for p in parcels)}",
        source_citation=(
            "Contains modified Copernicus Sentinel data [2026]; Open-Meteo / NASA POWER; "
            "ISRIC SoilGrids v2.0 (CC BY 4.0); farm field assays & operations ledger."
        ),
        retrieved_at=now_utc,
        observed_at=(
            obs_start if obs_start == obs_end else ObservedTimeRange(start=obs_start, end=obs_end)
        ),
        method_name="Aligned Multi-Parcel Agronomic, Spectral, Soil & Currency-Isolated Comparison",
        method_version=COMPARE_METHOD_VERSION,
        spatial_resolution_m=float(native_res_m),
        resampling_method="bilinear" if native_res_m == 20 else None,
        uncertainty=UncertaintySpec(
            metric="compared_parcels",
            value=len(parcel_summaries),
            unit="parcels",
            notes=(
                "SoilGrids 250 m estimates (ESTIMATED) and lab assays (MEASURED) remain strictly "
                "separated; cloudy Sentinel-2 scenes preserve null values; currencies are never blended."
            ),
        ),
        assumptions=[
            "Satellite index trajectories preserve null on unavailable_cloudy scenes without interpolation.",
            "SoilGrids 250 m (ESTIMATED) and physical lab assays (MEASURED) are never averaged together.",
            "Economics summaries group strictly by currency_code without cross-currency conversion.",
            (
                "Simulated telemetry (SYNTHETIC) included in dedicated column only by explicit opt-in."
                if payload.include_simulated_telemetry
                else "Simulated virtual telemetry (SYNTHETIC) excluded."
            ),
        ],
        missing_inputs=[],
        advisory_boundary_note=(
            "Cross-parcel comparisons highlight differences to inspect or verify in-field; "
            "modeled water balance, SoilGrids, and spectral metrics are not direct measurements."
        ),
    )

    return MultiParcelComparisonResponse(
        data=MultiParcelComparisonData(
            farm_id=farm.id,
            index_code=payload.index_code,
            native_resolution_m=native_res_m,
            start_date=payload.start_date,
            end_date=payload.end_date,
            include_simulated_telemetry=payload.include_simulated_telemetry,
            aligned_satellite_dates=aligned_sat,
            aligned_water_dates=aligned_wb,
            parcels=parcel_summaries,
        ),
        provenance=provenance,
    )


def _experiment_to_item(row: ResearchExperiment) -> ResearchExperimentItem:
    return ResearchExperimentItem(
        id=row.id,
        farm_id=row.farm_id,
        title=row.title,
        hypothesis_notes=row.hypothesis_notes,
        parcel_ids=[uuid.UUID(str(pid)) for pid in (row.parcel_ids_json or [])],
        start_date=row.start_date,
        end_date=row.end_date,
        metrics=[str(m) for m in (row.metrics_json or [])],
        include_simulated_telemetry=bool(row.include_simulated_telemetry),
        created_by_user_id=row.created_by_user_id,
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


def list_research_experiments(
    db: Session,
    *,
    farm_id: uuid.UUID,
) -> ResearchExperimentListResponse:
    rows = list(
        db.execute(
            select(ResearchExperiment)
            .where(
                ResearchExperiment.farm_id == farm_id,
                ResearchExperiment.archived_at.is_(None),
            )
            .order_by(ResearchExperiment.created_at.desc(), ResearchExperiment.id.asc())
        )
        .scalars()
        .all()
    )
    items = [_experiment_to_item(r) for r in rows]
    return ResearchExperimentListResponse(items=items, total=len(items))


def create_research_experiment(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateResearchExperimentRequest,
    request_id: str,
    ip_address: str,
) -> ResearchExperimentItem:
    parcels = _validate_farm_parcels(
        db,
        farm_id=farm.id,
        parcel_ids=payload.parcel_ids,
    )
    row = ResearchExperiment(
        farm_id=farm.id,
        title=payload.title,
        hypothesis_notes=payload.hypothesis_notes,
        parcel_ids_json=[str(p.id) for p in parcels],
        start_date=payload.start_date,
        end_date=payload.end_date,
        metrics_json=[str(m) for m in payload.metrics],
        include_simulated_telemetry=payload.include_simulated_telemetry,
        created_by_user_id=actor.id,
    )
    db.add(row)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="research_experiment.create",
        resource_type="research_experiment",
        resource_id=str(row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "title": row.title,
            "parcel_count": len(parcels),
            "metrics": row.metrics_json,
        },
    )
    db.commit()
    db.refresh(row)
    return _experiment_to_item(row)


def delete_research_experiment(
    db: Session,
    *,
    experiment: ResearchExperiment,
    actor: User,
    membership: FarmMembership,
    request_id: str,
    ip_address: str,
) -> DeleteResearchExperimentResponse:
    if experiment.created_by_user_id != actor.id:
        authorize_farm_access(db, actor.id, experiment.farm_id, FarmPermission.FARM_MANAGE)

    _ = membership
    experiment.archived_at = datetime.now(UTC)
    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=experiment.farm_id,
        action="research_experiment.delete",
        resource_type="research_experiment",
        resource_id=str(experiment.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"title": experiment.title},
    )
    db.commit()
    return DeleteResearchExperimentResponse(
        id=experiment.id,
        farm_id=experiment.farm_id,
    )
