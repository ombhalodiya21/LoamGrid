# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, func, select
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
from loamgrid_core.models.research import ParcelCalibration, ResearchExperiment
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
from loamgrid_core.operations.calibration_bridge import (
    ActiveCalibrationConfig,
    calibration_row_to_config,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)

COMPARE_METHOD_VERSION = "research-compare-v1.0"
DEFAULT_COMPARE_WINDOW_DAYS = 180
MAX_COMPARE_WINDOW_DAYS = 730
_MM_QUANT = Decimal("0.01")


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _resolve_bounded_window(
    start_date: date | None,
    end_date: date | None,
    *,
    today_local: date,
) -> tuple[date, date]:
    if start_date is None and end_date is None:
        return today_local - timedelta(days=DEFAULT_COMPARE_WINDOW_DAYS), today_local
    if start_date is not None and end_date is None:
        eff_end = max(today_local, start_date)
        if (eff_end - start_date).days > MAX_COMPARE_WINDOW_DAYS:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Comparison date window cannot exceed {MAX_COMPARE_WINDOW_DAYS} days.",
            )
        return start_date, eff_end
    if start_date is None and end_date is not None:
        return end_date - timedelta(days=DEFAULT_COMPARE_WINDOW_DAYS), end_date

    assert start_date is not None and end_date is not None
    if end_date < start_date:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="end_date must be on or after start_date.",
        )
    if (end_date - start_date).days > MAX_COMPARE_WINDOW_DAYS:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=f"Comparison date window cannot exceed {MAX_COMPARE_WINDOW_DAYS} days.",
        )
    return start_date, end_date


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


def _resolve_active_calibrations_batch(
    rows: list[ParcelCalibration],
    *,
    season_by_parcel: dict[uuid.UUID, Season | None],
) -> dict[uuid.UUID, ActiveCalibrationConfig | None]:
    by_parcel: dict[uuid.UUID, list[ParcelCalibration]] = defaultdict(list)
    for row in rows:
        by_parcel[row.parcel_id].append(row)

    resolved: dict[uuid.UUID, ActiveCalibrationConfig | None] = {}
    for pid, p_rows in by_parcel.items():
        season = season_by_parcel.get(pid)
        target_season_id = season.id if season is not None else None
        chosen: ParcelCalibration | None = None
        if target_season_id is not None:
            chosen = next((r for r in p_rows if r.season_id == target_season_id), None)
        if chosen is None:
            chosen = next((r for r in p_rows if r.season_id is None), None)
        resolved[pid] = calibration_row_to_config(chosen) if chosen is not None else None
    return resolved


def compare_farm_parcels(
    db: Session,
    *,
    farm: Farm,
    payload: ParcelComparisonRequest,
) -> MultiParcelComparisonResponse:
    """Compute side-by-side multi-parcel comparison metrics via constant batched SQL queries."""
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    today_local = now_utc.astimezone(tz).date()

    eff_start_date, eff_end_date = _resolve_bounded_window(
        payload.start_date,
        payload.end_date,
        today_local=today_local,
    )
    start_dt = datetime(
        eff_start_date.year, eff_start_date.month, eff_start_date.day, tzinfo=UTC
    )
    end_dt_exclusive = datetime(
        eff_end_date.year, eff_end_date.month, eff_end_date.day, tzinfo=UTC
    ) + timedelta(days=1)

    native_res_m = 20 if payload.index_code in ("ndmi", "ndre") else 10
    target_index_enum = SpectralIndexCode(payload.index_code)
    parcel_ids = list(payload.parcel_ids)

    # Query 1: Validate parcels + scalar subqueries for scouting count & latest moisture readings
    fe_count_subq = (
        select(func.count(FieldEvent.id))
        .where(
            FieldEvent.parcel_id == Parcel.id,
            FieldEvent.archived_at.is_(None),
            FieldEvent.observed_at >= start_dt,
            FieldEvent.observed_at < end_dt_exclusive,
        )
        .correlate(Parcel)
        .scalar_subquery()
    )
    obs_moisture_subq = (
        select(SensorReading.value)
        .join(Device, Device.id == SensorReading.device_id)
        .where(
            SensorReading.parcel_id == Parcel.id,
            SensorReading.data_kind == SensorDataKind.OBSERVED,
            SensorReading.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT,
            Device.is_virtual.is_(False),
            Device.archived_at.is_(None),
            SensorReading.observed_at >= start_dt,
            SensorReading.observed_at < end_dt_exclusive,
        )
        .order_by(SensorReading.observed_at.desc())
        .limit(1)
        .correlate(Parcel)
        .scalar_subquery()
    )
    sim_moisture_expr: Any = (
        select(SensorReading.value)
        .join(Device, Device.id == SensorReading.device_id)
        .where(
            SensorReading.parcel_id == Parcel.id,
            SensorReading.data_kind == SensorDataKind.SIMULATED,
            SensorReading.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT,
            Device.is_virtual.is_(True),
            Device.archived_at.is_(None),
            SensorReading.observed_at >= start_dt,
            SensorReading.observed_at < end_dt_exclusive,
        )
        .order_by(SensorReading.observed_at.desc())
        .limit(1)
        .correlate(Parcel)
        .scalar_subquery()
        if payload.include_simulated_telemetry
        else None
    )

    if sim_moisture_expr is not None:
        parcel_rows_raw: list[Any] = list(
            db.execute(
                select(
                    Parcel,
                    fe_count_subq.label("scouting_count"),
                    obs_moisture_subq.label("latest_obs"),
                    sim_moisture_expr.label("latest_sim"),
                ).where(Parcel.id.in_(parcel_ids))
            ).all()
        )
    else:
        parcel_rows_raw = [
            (r[0], r[1], r[2], None)
            for r in db.execute(
                select(
                    Parcel,
                    fe_count_subq.label("scouting_count"),
                    obs_moisture_subq.label("latest_obs"),
                ).where(Parcel.id.in_(parcel_ids))
            ).all()
        ]

    parcel_by_id: dict[uuid.UUID, Parcel] = {}
    scouting_count_by_parcel: dict[uuid.UUID, int] = {}
    obs_moisture_by_parcel: dict[uuid.UUID, float | None] = {}
    sim_moisture_by_parcel: dict[uuid.UUID, float | None] = {}
    for raw_tuple in parcel_rows_raw:
        p_row = cast(Parcel, raw_tuple[0])
        fe_cnt = raw_tuple[1]
        obs_val = raw_tuple[2]
        sim_val = raw_tuple[3]
        parcel_by_id[p_row.id] = p_row
        scouting_count_by_parcel[p_row.id] = int(fe_cnt or 0)
        obs_moisture_by_parcel[p_row.id] = float(obs_val) if obs_val is not None else None
        sim_moisture_by_parcel[p_row.id] = float(sim_val) if sim_val is not None else None

    parcels: list[Parcel] = []
    for pid in parcel_ids:
        parcel = parcel_by_id.get(pid)
        if parcel is not None and parcel.farm_id != farm.id:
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
        parcels.append(parcel)

    # Query 2: Active or latest season + crop preset per parcel
    season_rows = list(
        db.execute(
            select(Season, CropPreset)
            .outerjoin(CropPreset, CropPreset.id == Season.crop_preset_id)
            .where(
                Season.parcel_id.in_(parcel_ids),
                Season.archived_at.is_(None),
            )
            .order_by(Season.season_year.desc(), Season.created_at.desc())
        ).all()
    )
    seasons_by_parcel: dict[uuid.UUID, list[tuple[Season, CropPreset | None]]] = defaultdict(list)
    for s_row, cp_row in season_rows:
        seasons_by_parcel[s_row.parcel_id].append((s_row, cp_row))

    season_by_parcel: dict[uuid.UUID, Season | None] = {}
    preset_by_parcel: dict[uuid.UUID, CropPreset | None] = {}
    active_season_ids: list[uuid.UUID] = []
    for pid in parcel_ids:
        candidates = seasons_by_parcel.get(pid, [])
        active_pair = next((pair for pair in candidates if pair[0].status == SeasonStatus.ACTIVE), None)
        chosen_pair = active_pair or (candidates[0] if candidates else (None, None))
        season_by_parcel[pid] = chosen_pair[0]
        preset_by_parcel[pid] = chosen_pair[1]
        if chosen_pair[0] is not None:
            active_season_ids.append(chosen_pair[0].id)

    # Query 3: Active calibrations across all selected parcels (3-tier precedence)
    cal_rows = list(
        db.execute(
            select(ParcelCalibration)
            .where(
                ParcelCalibration.parcel_id.in_(parcel_ids),
                ParcelCalibration.is_active.is_(True),
                ParcelCalibration.archived_at.is_(None),
            )
            .order_by(ParcelCalibration.created_at.desc())
        )
        .scalars()
        .all()
    )
    cal_by_parcel = _resolve_active_calibrations_batch(
        cal_rows,
        season_by_parcel=season_by_parcel,
    )

    # Query 4: Daily weather records
    weather_rows = list(
        db.execute(
            select(WeatherRecord)
            .where(
                WeatherRecord.parcel_id.in_(parcel_ids),
                WeatherRecord.granularity == WeatherGranularity.DAILY,
                WeatherRecord.local_date >= eff_start_date,
                WeatherRecord.local_date <= eff_end_date,
            )
            .order_by(WeatherRecord.local_date.asc(), WeatherRecord.retrieved_at.desc())
        )
        .scalars()
        .all()
    )
    weather_by_parcel: dict[uuid.UUID, list[WeatherRecord]] = defaultdict(list)
    for wr in weather_rows:
        weather_by_parcel[wr.parcel_id].append(wr)

    # Query 5: Application logs + input catalog items (irrigation + NPK in 1 query)
    app_rows = list(
        db.execute(
            select(ApplicationLog, InputCatalogItem)
            .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
            .where(
                ApplicationLog.parcel_id.in_(parcel_ids),
                ApplicationLog.archived_at.is_(None),
                ApplicationLog.applied_local_date >= eff_start_date,
                ApplicationLog.applied_local_date <= eff_end_date,
            )
        ).all()
    )
    irrigation_dec_by_parcel_date: dict[uuid.UUID, dict[date, Decimal]] = defaultdict(
        lambda: defaultdict(lambda: Decimal("0"))
    )
    apps_by_parcel: dict[uuid.UUID, list[tuple[ApplicationLog, InputCatalogItem | None]]] = defaultdict(
        list
    )
    for app_entry, item_entry in app_rows:
        apps_by_parcel[app_entry.parcel_id].append((app_entry, item_entry))
        if (
            app_entry.operation_type == OperationType.IRRIGATION
            and app_entry.irrigation_mm is not None
        ):
            irrigation_dec_by_parcel_date[app_entry.parcel_id][app_entry.applied_local_date] += (
                Decimal(str(app_entry.irrigation_mm))
            )

    irrigation_by_parcel: dict[uuid.UUID, dict[date, float]] = {}
    for pid in parcel_ids:
        raw_map = irrigation_dec_by_parcel_date.get(pid, {})
        irrigation_by_parcel[pid] = {
            d: float(val.quantize(_MM_QUANT, rounding=ROUND_HALF_UP))
            for d, val in sorted(raw_map.items())
        }

    # Query 6: Stored WaterBalance rows
    wb_by_parcel_season: dict[tuple[uuid.UUID, uuid.UUID], list[WaterBalance]] = defaultdict(list)
    if active_season_ids:
        wb_rows = list(
            db.execute(
                select(WaterBalance)
                .where(
                    WaterBalance.parcel_id.in_(parcel_ids),
                    WaterBalance.season_id.in_(active_season_ids),
                    WaterBalance.balance_date >= eff_start_date,
                    WaterBalance.balance_date <= eff_end_date,
                )
                .order_by(WaterBalance.balance_date.asc())
            )
            .scalars()
            .all()
        )
        for wb in wb_rows:
            wb_by_parcel_season[(wb.parcel_id, wb.season_id)].append(wb)

    # Query 7: Satellite scenes + target IndexSummary
    sat_rows = list(
        db.execute(
            select(SatelliteScene, IndexSummary)
            .outerjoin(
                IndexSummary,
                and_(
                    IndexSummary.scene_id == SatelliteScene.id,
                    IndexSummary.index_code == target_index_enum,
                ),
            )
            .where(
                SatelliteScene.parcel_id.in_(parcel_ids),
                SatelliteScene.acquired_at >= start_dt,
                SatelliteScene.acquired_at < end_dt_exclusive,
            )
            .order_by(SatelliteScene.acquired_at.asc())
        ).all()
    )
    sat_by_parcel: dict[uuid.UUID, list[tuple[SatelliteScene, IndexSummary | None]]] = defaultdict(
        list
    )
    seen_scenes: set[uuid.UUID] = set()
    for sc_row, idx_row in sat_rows:
        if sc_row.id in seen_scenes:
            continue
        seen_scenes.add(sc_row.id)
        sat_by_parcel[sc_row.parcel_id].append((sc_row, idx_row))

    # Query 8: SoilGrids 250 m modeled topsoil estimates
    est_rows = list(
        db.execute(
            select(SoilEstimate).where(
                SoilEstimate.parcel_id.in_(parcel_ids),
                SoilEstimate.depth_top_cm == 0,
                SoilEstimate.status == SoilEstimateStatus.AVAILABLE,
                SoilEstimate.property_code.in_([SoilPropertyCode.PHH2O, SoilPropertyCode.SOC]),
            )
        )
        .scalars()
        .all()
    )
    est_by_parcel: dict[uuid.UUID, list[SoilEstimate]] = defaultdict(list)
    for se in est_rows:
        est_by_parcel[se.parcel_id].append(se)

    # Query 9: Physical laboratory soil samples + results
    lab_rows = list(
        db.execute(
            select(SoilSample, SoilLabResult)
            .outerjoin(
                SoilLabResult,
                and_(
                    SoilLabResult.sample_id == SoilSample.id,
                    SoilLabResult.analyte_code.in_(
                        [SoilAnalyteCode.PH, SoilAnalyteCode.ORGANIC_CARBON_PCT]
                    ),
                ),
            )
            .where(
                SoilSample.parcel_id.in_(parcel_ids),
                SoilSample.archived_at.is_(None),
                SoilSample.sampled_at >= eff_start_date,
                SoilSample.sampled_at <= eff_end_date,
            )
        ).all()
    )
    sample_ids_by_parcel: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    lab_ph_by_parcel: dict[uuid.UUID, list[float]] = defaultdict(list)
    lab_oc_by_parcel: dict[uuid.UUID, list[float]] = defaultdict(list)
    for smp_row, res_row in lab_rows:
        sample_ids_by_parcel[smp_row.parcel_id].add(smp_row.id)
        if res_row is not None:
            if res_row.analyte_code == SoilAnalyteCode.PH:
                lab_ph_by_parcel[smp_row.parcel_id].append(float(res_row.measured_value))
            elif res_row.analyte_code == SoilAnalyteCode.ORGANIC_CARBON_PCT:
                lab_oc_by_parcel[smp_row.parcel_id].append(float(res_row.measured_value))

    # Query 10: Direct cost entries
    cost_rows = list(
        db.execute(
            select(CostEntry).where(
                CostEntry.parcel_id.in_(parcel_ids),
                CostEntry.archived_at.is_(None),
                CostEntry.incurred_on >= eff_start_date,
                CostEntry.incurred_on <= eff_end_date,
            )
        )
        .scalars()
        .all()
    )
    costs_by_parcel: dict[uuid.UUID, list[CostEntry]] = defaultdict(list)
    for c_row in cost_rows:
        if c_row.parcel_id is not None:
            costs_by_parcel[c_row.parcel_id].append(c_row)

    # Query 11: Harvest records
    hr_rows = list(
        db.execute(
            select(HarvestRecord).where(
                HarvestRecord.parcel_id.in_(parcel_ids),
                HarvestRecord.archived_at.is_(None),
                HarvestRecord.harvested_at >= eff_start_date,
                HarvestRecord.harvested_at <= eff_end_date,
            )
        )
        .scalars()
        .all()
    )
    harvests_by_parcel: dict[uuid.UUID, list[HarvestRecord]] = defaultdict(list)
    for h_row in hr_rows:
        harvests_by_parcel[h_row.parcel_id].append(h_row)

    # Assemble strictly separated per-parcel comparison summaries in Python
    all_sat_dates: set[date] = set()
    all_wb_dates: set[date] = set()
    parcel_summaries: list[ComparisonParcelSummary] = []

    for parcel in parcels:
        season = season_by_parcel.get(parcel.id)
        preset = preset_by_parcel.get(parcel.id)
        active_cal = cal_by_parcel.get(parcel.id)
        taw_mm = (
            float(active_cal.taw_mm)
            if active_cal is not None and active_cal.taw_mm is not None
            else DEFAULT_ROOT_ZONE_TAW_MM
        )
        taw_source = active_cal.taw_source if active_cal is not None else "default_uncalibrated"

        best_weather = select_best_daily_series(weather_by_parcel.get(parcel.id, []))
        precip_vals = [float(w.precip_mm) for w in best_weather if w.precip_mm is not None]
        total_precip_mm = round(sum(precip_vals), 2) if precip_vals else None

        p_irrigation_map = irrigation_by_parcel.get(parcel.id, {})
        total_irrigation_mm = round(sum(p_irrigation_map.values()), 2)

        deficit_series: list[ComparisonDeficitPoint] = []
        total_et0_mm: float | None = None
        total_etc_mm: float | None = None
        latest_deficit_mm: float | None = None
        total_gdd: float | None = None
        wb_status = "insufficient_inputs"

        if season is not None and season.sowing_date is not None and season.sowing_date > today_local:
            wb_status = "pre_sowing"
        elif season is not None and season.sowing_date is not None and preset is not None:
            stored_wb = wb_by_parcel_season.get((parcel.id, season.id), [])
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
                    stage_days_json={
                        str(k): int(v) for k, v in (preset.stage_days_json or {}).items()
                    },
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
                    irrigation_by_date=p_irrigation_map,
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
                    if not (eff_start_date <= row.balance_date <= eff_end_date):
                        continue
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

        ready_scene_count = 0
        cloudy_scene_count = 0
        latest_sat_mean: float | None = None
        latest_valid_px: float | None = None
        sat_series: list[ComparisonSatellitePoint] = []

        for sc, matched_summary in sat_by_parcel.get(parcel.id, []):
            acq_date = _ensure_utc(sc.acquired_at).astimezone(tz).date()
            all_sat_dates.add(acq_date)
            if sc.status == SatelliteSceneStatus.READY:
                ready_scene_count += 1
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

        p_est_rows = est_by_parcel.get(parcel.id, [])
        sg_ph = next(
            (
                round(float(r.mean_value), 2)
                for r in p_est_rows
                if r.property_code == SoilPropertyCode.PHH2O and r.mean_value is not None
            ),
            None,
        )
        sg_soc = next(
            (
                round(float(r.mean_value), 2)
                for r in p_est_rows
                if r.property_code == SoilPropertyCode.SOC and r.mean_value is not None
            ),
            None,
        )

        lab_sample_count = len(sample_ids_by_parcel.get(parcel.id, ()))
        ph_vals = lab_ph_by_parcel.get(parcel.id, [])
        oc_vals = lab_oc_by_parcel.get(parcel.id, [])
        lab_mean_ph = round(sum(ph_vals) / len(ph_vals), 2) if ph_vals else None
        lab_mean_oc = round(sum(oc_vals) / len(oc_vals), 2) if oc_vals else None

        parcel_area_dec = quantize_qty(Decimal(str(parcel.area_ha)))
        total_n_kg = Decimal("0")
        total_p_kg = Decimal("0")
        total_k_kg = Decimal("0")
        for app_row, item_row in apps_by_parcel.get(parcel.id, []):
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

        p_costs = costs_by_parcel.get(parcel.id, [])
        p_harvests = harvests_by_parcel.get(parcel.id, [])
        harvest_yield_t_ha: float | None = None
        if p_harvests:
            total_t = sum(
                (Decimal(str(h.dry_quantity_kg or h.gross_quantity_kg)) / Decimal("1000"))
                for h in p_harvests
            )
            total_h_area = sum((Decimal(str(h.harvested_area_ha)) for h in p_harvests), Decimal("0"))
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
                for c in p_costs
            ],
            [
                HarvestLedgerInput(
                    harvested_area_ha=h.harvested_area_ha,
                    effective_quantity_kg=h.dry_quantity_kg or h.gross_quantity_kg,
                    sale_price_per_kg=h.sale_price_per_kg,
                    gross_revenue=h.gross_revenue,
                    currency_code=h.currency_code,
                )
                for h in p_harvests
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

        latest_obs_val = obs_moisture_by_parcel.get(parcel.id)
        latest_sim_val = sim_moisture_by_parcel.get(parcel.id)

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
                scouting_event_count=scouting_count_by_parcel.get(parcel.id, 0),
                harvest_yield_t_ha=harvest_yield_t_ha,
                economics_by_currency=econ_items,
                latest_observed_moisture_pct=(
                    round(latest_obs_val, 2) if latest_obs_val is not None else None
                ),
                latest_simulated_moisture_pct=(
                    round(latest_sim_val, 2)
                    if payload.include_simulated_telemetry and latest_sim_val is not None
                    else None
                ),
            )
        )

    aligned_sat = sorted(all_sat_dates)
    aligned_wb = sorted(all_wb_dates)
    obs_start = datetime(
        eff_start_date.year, eff_start_date.month, eff_start_date.day, tzinfo=UTC
    )
    obs_end = datetime(
        eff_end_date.year, eff_end_date.month, eff_end_date.day, tzinfo=UTC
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
            start_date=eff_start_date,
            end_date=eff_end_date,
            include_simulated_telemetry=payload.include_simulated_telemetry,
            aligned_satellite_dates=aligned_sat,
            aligned_water_dates=aligned_wb,
            parcels=parcel_summaries,
        ),
        provenance=provenance,
    )


def _experiment_to_item(
    row: ResearchExperiment,
    *,
    active_parcel_id_set: set[uuid.UUID] | None = None,
) -> ResearchExperimentItem:
    raw_ids = [uuid.UUID(str(pid)) for pid in (row.parcel_ids_json or [])]
    if active_parcel_id_set is None:
        active_ids = list(raw_ids)
        archived_ids: list[uuid.UUID] = []
    else:
        active_ids = [pid for pid in raw_ids if pid in active_parcel_id_set]
        archived_ids = [pid for pid in raw_ids if pid not in active_parcel_id_set]
    return ResearchExperimentItem(
        id=row.id,
        farm_id=row.farm_id,
        title=row.title,
        hypothesis_notes=row.hypothesis_notes,
        parcel_ids=raw_ids,
        active_parcel_ids=active_ids,
        archived_parcel_ids=archived_ids,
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
    all_parcel_ids: set[uuid.UUID] = set()
    for r in rows:
        for raw_pid in r.parcel_ids_json or []:
            all_parcel_ids.add(uuid.UUID(str(raw_pid)))

    active_parcel_id_set: set[uuid.UUID] = set()
    if all_parcel_ids:
        active_parcel_id_set = set(
            db.execute(
                select(Parcel.id).where(
                    Parcel.farm_id == farm_id,
                    Parcel.id.in_(all_parcel_ids),
                    Parcel.archived_at.is_(None),
                )
            )
            .scalars()
            .all()
        )

    items = [
        _experiment_to_item(r, active_parcel_id_set=active_parcel_id_set)
        for r in rows
    ]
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
    return _experiment_to_item(row, active_parcel_id_set={p.id for p in parcels})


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
