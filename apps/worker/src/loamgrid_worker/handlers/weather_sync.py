# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.adapters.jobs import create_job_dispatcher
from loamgrid_core.agromet.fao56 import (
    FAO56_WB_METHOD_VERSION,
    CropPresetParams,
    DailyWeatherInput,
    compute_water_balance_series,
)
from loamgrid_core.agromet.gdd import compute_gdd_series
from loamgrid_core.agromet.series import select_best_daily_series
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import CropPreset, Parcel, Season, SeasonStatus
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.operations.calibration_bridge import load_active_parcel_calibration
from loamgrid_core.operations.irrigation_bridge import load_parcel_daily_irrigation_mm
from loamgrid_core.providers.errors import ProviderUnavailableError
from loamgrid_worker.handlers.enrichment_stubs import _extract_lon_lat
from loamgrid_worker.providers.nasa_power import NasaPowerConnector
from loamgrid_worker.providers.open_meteo import OpenMeteoConnector, ParsedWeatherRow

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def _upsert_weather_rows(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    farm_id: uuid.UUID,
    rows: list[ParsedWeatherRow],
) -> int:
    if not rows:
        return 0

    dialect_name = session.bind.dialect.name if session.bind is not None else "postgresql"
    now_utc = datetime.now(UTC)

    deduped: dict[tuple[str, WeatherDataKind, WeatherGranularity, datetime], ParsedWeatherRow] = {}
    for r in rows:
        deduped[(r.provider, r.data_kind, r.granularity, r.observed_at)] = r

    values = [
        {
            "id": uuid.uuid4(),
            "parcel_id": parcel_id,
            "farm_id": farm_id,
            "provider": r.provider,
            "data_kind": r.data_kind,
            "granularity": r.granularity,
            "observed_at": r.observed_at,
            "local_date": r.local_date,
            "timezone_name": r.timezone_name,
            "elevation_m": r.elevation_m,
            "temp_c": r.temp_c,
            "tmin_c": r.tmin_c,
            "tmax_c": r.tmax_c,
            "rh_pct": r.rh_pct,
            "rh_min_pct": r.rh_min_pct,
            "rh_max_pct": r.rh_max_pct,
            "precip_mm": r.precip_mm,
            "precip_prob_pct": r.precip_prob_pct,
            "wind_10m_ms": r.wind_10m_ms,
            "wind_gust_10m_ms": r.wind_gust_10m_ms,
            "wind_2m_ms": r.wind_2m_ms,
            "solar_rad_mj_m2": r.solar_rad_mj_m2,
            "source_identifier": r.source_identifier,
            "retrieved_at": r.retrieved_at,
            "is_stale_cache": r.is_stale_cache,
            "created_at": now_utc,
            "updated_at": now_utc,
        }
        for r in deduped.values()
    ]

    insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
    stmt = insert_fn(WeatherRecord).values(values)
    update_cols = {
        "timezone_name": stmt.excluded.timezone_name,
        "elevation_m": stmt.excluded.elevation_m,
        "temp_c": stmt.excluded.temp_c,
        "tmin_c": stmt.excluded.tmin_c,
        "tmax_c": stmt.excluded.tmax_c,
        "rh_pct": stmt.excluded.rh_pct,
        "rh_min_pct": stmt.excluded.rh_min_pct,
        "rh_max_pct": stmt.excluded.rh_max_pct,
        "precip_mm": stmt.excluded.precip_mm,
        "precip_prob_pct": stmt.excluded.precip_prob_pct,
        "wind_10m_ms": stmt.excluded.wind_10m_ms,
        "wind_gust_10m_ms": stmt.excluded.wind_gust_10m_ms,
        "wind_2m_ms": stmt.excluded.wind_2m_ms,
        "solar_rad_mj_m2": stmt.excluded.solar_rad_mj_m2,
        "source_identifier": stmt.excluded.source_identifier,
        "retrieved_at": stmt.excluded.retrieved_at,
        "is_stale_cache": stmt.excluded.is_stale_cache,
        "updated_at": now_utc,
    }
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=["parcel_id", "provider", "data_kind", "granularity", "observed_at"],
        set_=update_cols,
    )
    session.execute(upsert_stmt)
    return len(values)


def _prune_old_hourly_forecast_rows(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    cutoff_utc: datetime,
) -> int:
    res = session.execute(
        delete(WeatherRecord).where(
            WeatherRecord.parcel_id == parcel_id,
            WeatherRecord.granularity == WeatherGranularity.HOURLY,
            WeatherRecord.data_kind == WeatherDataKind.FORECAST,
            WeatherRecord.observed_at < cutoff_utc,
        )
    )
    return int(getattr(res, "rowcount", 0) or 0)


def _upsert_water_balance_rows(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    farm_id: uuid.UUID,
    season_id: uuid.UUID,
    wb_rows: list[dict[str, Any]],
) -> int:
    if not wb_rows:
        return 0

    dialect_name = session.bind.dialect.name if session.bind is not None else "postgresql"
    insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
    stmt = insert_fn(WaterBalance).values(wb_rows)
    now_utc = datetime.now(UTC)
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=["parcel_id", "season_id", "balance_date"],
        set_={
            "weather_data_kind": stmt.excluded.weather_data_kind,
            "weather_provider": stmt.excluded.weather_provider,
            "et0_mm": stmt.excluded.et0_mm,
            "kc": stmt.excluded.kc,
            "etc_mm": stmt.excluded.etc_mm,
            "crop_stage": stmt.excluded.crop_stage,
            "precip_mm": stmt.excluded.precip_mm,
            "effective_precip_mm": stmt.excluded.effective_precip_mm,
            "irrigation_mm": stmt.excluded.irrigation_mm,
            "daily_balance_mm": stmt.excluded.daily_balance_mm,
            "cumulative_deficit_mm": stmt.excluded.cumulative_deficit_mm,
            "gdd_daily": stmt.excluded.gdd_daily,
            "gdd_cumulative": stmt.excluded.gdd_cumulative,
            "status": stmt.excluded.status,
            "missing_inputs": stmt.excluded.missing_inputs,
            "method_version": stmt.excluded.method_version,
            "assumptions_json": stmt.excluded.assumptions_json,
            "computed_at": stmt.excluded.computed_at,
            "updated_at": now_utc,
        },
    )
    session.execute(upsert_stmt)
    return len(wb_rows)


def handle_enrichment_weather_sync(
    job: Job,
    ctx: WorkerContext,
    *,
    open_meteo_transport: httpx.BaseTransport | None = None,
    nasa_power_transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Sync Open-Meteo / NASA POWER weather and compute FAO-56 water balance & GDD."""
    from loamgrid_worker.runner import PermanentJobError

    if ctx.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for weather sync.")

    raw_parcel_id = job.resource_id or job.payload.get("parcel_id")
    if raw_parcel_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="Weather sync payload is missing parcel_id.",
        )

    parcel_uuid = (
        raw_parcel_id if isinstance(raw_parcel_id, uuid.UUID) else uuid.UUID(str(raw_parcel_id))
    )
    force_refresh = bool(job.payload.get("force_refresh", False))
    include_nasa_fallback = bool(job.payload.get("include_nasa_fallback", True))

    ctx.update_progress(job.id, progress_pct=15, stage_label="loading_parcel")

    with ctx.session_factory() as session:
        parcel = session.get(Parcel, parcel_uuid)
        if parcel is None or parcel.archived_at is not None:
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Parcel {parcel_uuid} is archived or no longer exists.",
            )
        farm = session.get(Farm, parcel.farm_id)
        farm_id = parcel.farm_id
        timezone_name = farm.timezone if farm is not None and farm.timezone else "UTC"
        lon, lat = _extract_lon_lat(parcel.centroid)

        active_season = (
            session.execute(
                select(Season)
                .where(
                    Season.parcel_id == parcel.id,
                    Season.archived_at.is_(None),
                    Season.status == SeasonStatus.ACTIVE,
                )
                .order_by(Season.season_year.desc(), Season.created_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        preset: CropPreset | None = None
        if active_season is not None and active_season.crop_preset_id is not None:
            preset = session.get(CropPreset, active_season.crop_preset_id)

    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")
        timezone_name = "UTC"

    now_utc = datetime.now(UTC)
    today_local = now_utc.astimezone(tz).date()

    ctx.update_progress(job.id, progress_pct=35, stage_label="fetching_open_meteo")

    daily_rows: list[ParsedWeatherRow] = []
    hourly_rows: list[ParsedWeatherRow] = []
    is_stale_cache = False
    nasa_fallback_used = False
    active_provider = "open_meteo"

    with OpenMeteoConnector(transport=open_meteo_transport) as om_client:
        forecast_bundle = om_client.fetch_forecast(
            ctx.session_factory,
            lat=lat,
            lon=lon,
            timezone_name=timezone_name,
            force_refresh=force_refresh,
        )
        daily_rows.extend(forecast_bundle.daily_rows)
        hourly_rows.extend(forecast_bundle.hourly_rows)
        is_stale_cache = is_stale_cache or forecast_bundle.is_stale_cache

        if (
            active_season is not None
            and active_season.sowing_date is not None
            and active_season.sowing_date < today_local - timedelta(days=7)
        ):
            archive_start = max(
                active_season.sowing_date,
                today_local - timedelta(days=180),
            )
            archive_end = today_local - timedelta(days=1)
            if archive_end >= archive_start:
                ctx.update_progress(job.id, progress_pct=55, stage_label="fetching_archive")
                try:
                    archive_bundle = om_client.fetch_historical_archive(
                        ctx.session_factory,
                        lat=lat,
                        lon=lon,
                        timezone_name=timezone_name,
                        start_date=archive_start,
                        end_date=archive_end,
                        force_refresh=force_refresh,
                    )
                    daily_rows.extend(archive_bundle.daily_rows)
                    is_stale_cache = is_stale_cache or archive_bundle.is_stale_cache
                except ProviderUnavailableError:
                    if not include_nasa_fallback:
                        raise
                    ctx.update_progress(
                        job.id, progress_pct=65, stage_label="nasa_power_fallback"
                    )
                    with NasaPowerConnector(transport=nasa_power_transport) as nasa_client:
                        nasa_bundle = nasa_client.fetch_historical_daily(
                            ctx.session_factory,
                            lat=lat,
                            lon=lon,
                            timezone_name=timezone_name,
                            start_date=archive_start,
                            end_date=archive_end,
                            force_refresh=force_refresh,
                        )
                        daily_rows.extend(nasa_bundle.daily_rows)
                        is_stale_cache = is_stale_cache or nasa_bundle.is_stale_cache
                        nasa_fallback_used = True

    ctx.update_progress(job.id, progress_pct=75, stage_label="persisting_weather")

    with ctx.session_factory() as session:
        daily_upserted = _upsert_weather_rows(
            session,
            parcel_id=parcel_uuid,
            farm_id=parcel.farm_id,
            rows=daily_rows,
        )
        hourly_upserted = _upsert_weather_rows(
            session,
            parcel_id=parcel_uuid,
            farm_id=parcel.farm_id,
            rows=hourly_rows,
        )
        pruned_hourly = _prune_old_hourly_forecast_rows(
            session,
            parcel_id=parcel_uuid,
            cutoff_utc=now_utc - timedelta(days=7),
        )
        session.commit()

    ctx.update_progress(job.id, progress_pct=90, stage_label="computing_water_balance")

    water_balance_days = 0
    missing_inputs: list[str] = []

    if active_season is not None:
        if active_season.sowing_date is None:
            missing_inputs.append("season.sowing_date")
        if preset is None:
            missing_inputs.append("season.crop_preset")

        with ctx.session_factory() as session:
            # Load stored daily records for the parcel in chronological order
            window_start_date = (
                max(active_season.sowing_date, today_local - timedelta(days=180))
                if active_season.sowing_date is not None
                else today_local - timedelta(days=30)
            )
            stored_daily = list(
                session.execute(
                    select(WeatherRecord)
                    .where(
                        WeatherRecord.parcel_id == parcel_uuid,
                        WeatherRecord.granularity == WeatherGranularity.DAILY,
                        WeatherRecord.local_date >= window_start_date,
                    )
                    .order_by(WeatherRecord.local_date.asc(), WeatherRecord.retrieved_at.desc())
                )
                .scalars()
                .all()
            )
            irrigation_by_date = load_parcel_daily_irrigation_mm(
                session,
                parcel_uuid,
                start_date=window_start_date,
            )
            active_cal = load_active_parcel_calibration(
                session,
                parcel_uuid,
                season_id=active_season.id,
            )

        # Pick 1 canonical record per local_date using shared precedence resolver
        ordered_records = select_best_daily_series(stored_daily)
        daily_inputs = [
            DailyWeatherInput(
                local_date=rec.local_date,
                tmin_c=rec.tmin_c,
                tmax_c=rec.tmax_c,
                rh_mean_pct=rec.rh_pct,
                rh_min_pct=rec.rh_min_pct,
                rh_max_pct=rec.rh_max_pct,
                wind_2m_ms=rec.wind_2m_ms,
                solar_rad_mj_m2=rec.solar_rad_mj_m2,
                precip_mm=rec.precip_mm,
                latitude_deg=lat,
                elevation_m=rec.elevation_m if rec.elevation_m is not None else 0.0,
                irrigation_mm=0.0,
                provider=rec.provider,
                data_kind=rec.data_kind.value,
            )
            for rec in ordered_records
        ]

        preset_params = (
            CropPresetParams(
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
            if preset is not None
            else None
        )

        wb_res = compute_water_balance_series(
            daily_inputs,
            active_season.sowing_date,
            preset_params,
            taw_mm=active_cal.taw_mm if active_cal else None,
            taw_source=active_cal.taw_source if active_cal else "default_uncalibrated",
            kc_overrides=active_cal.kc_overrides if active_cal else None,
            calibration_id=str(active_cal.calibration_id) if active_cal else None,
            as_of_date=today_local,
            expected_harvest_date=active_season.expected_harvest_date,
            irrigation_by_date=irrigation_by_date,
        )
        gdd_res = compute_gdd_series(
            daily_inputs,
            sowing_date=active_season.sowing_date,
            base_temp_c=preset_params.base_temp_c if preset_params else None,
            upper_temp_c=preset_params.upper_temp_c if preset_params else None,
            as_of_date=today_local,
            expected_harvest_date=active_season.expected_harvest_date,
        )
        gdd_by_date = {g.local_date: g for g in gdd_res.rows}

        for m in wb_res.missing_inputs:
            if m not in missing_inputs:
                missing_inputs.append(m)

        wb_db_rows: list[dict[str, Any]] = []
        for row in wb_res.rows:
            g_row = gdd_by_date.get(row.balance_date)
            wb_db_rows.append(
                {
                    "id": uuid.uuid4(),
                    "parcel_id": parcel_uuid,
                    "farm_id": parcel.farm_id,
                    "season_id": active_season.id,
                    "balance_date": row.balance_date,
                    "weather_data_kind": WeatherDataKind(row.weather_data_kind),
                    "weather_provider": row.weather_provider,
                    "et0_mm": row.et0_mm,
                    "kc": row.kc,
                    "etc_mm": row.etc_mm,
                    "crop_stage": row.crop_stage,
                    "precip_mm": row.precip_mm,
                    "effective_precip_mm": row.effective_precip_mm,
                    "irrigation_mm": row.irrigation_mm,
                    "daily_balance_mm": row.daily_balance_mm,
                    "cumulative_deficit_mm": row.cumulative_deficit_mm,
                    "gdd_daily": g_row.gdd_daily if g_row else None,
                    "gdd_cumulative": g_row.gdd_cumulative if g_row else None,
                    "status": (
                        WaterBalanceStatus.COMPUTED
                        if row.status == "computed"
                        else WaterBalanceStatus.INSUFFICIENT_INPUTS
                    ),
                    "missing_inputs": row.missing_inputs,
                    "method_version": FAO56_WB_METHOD_VERSION,
                    "assumptions_json": row.assumptions,
                    "computed_at": now_utc,
                    "created_at": now_utc,
                    "updated_at": now_utc,
                }
            )

        with ctx.session_factory() as session:
            if wb_res.status == "pre_sowing":
                session.execute(
                    delete(WaterBalance).where(
                        WaterBalance.parcel_id == parcel_uuid,
                        WaterBalance.season_id == active_season.id,
                    )
                )
                water_balance_days = 0
            else:
                new_dates = [r["balance_date"] for r in wb_db_rows]
                if new_dates:
                    session.execute(
                        delete(WaterBalance).where(
                            WaterBalance.parcel_id == parcel_uuid,
                            WaterBalance.season_id == active_season.id,
                            WaterBalance.balance_date.notin_(new_dates),
                        )
                    )
                water_balance_days = _upsert_water_balance_rows(
                    session,
                    parcel_id=parcel_uuid,
                    farm_id=parcel.farm_id,
                    season_id=active_season.id,
                    wb_rows=wb_db_rows,
                )
            session.commit()
    else:
        missing_inputs.extend(["season.active_season", "season.sowing_date", "season.crop_preset"])

    dispatcher = create_job_dispatcher(ctx.settings)
    with ctx.session_factory() as session:
        mark_season_rollup_stale(
            session,
            parcel_uuid,
            active_season.id if active_season is not None else None,
        )
        eval_job, _existed = dispatcher.enqueue_unique(
            session,
            job_type="advisories.evaluate_farm",
            dedupe_key=f"advisories:{farm_id}:eval",
            payload={"farm_id": str(farm_id), "parcel_id": str(parcel_uuid)},
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_uuid,
            stage_label="queued",
        )
        session.commit()
    dispatcher.dispatch_after_commit(eval_job)

    return {
        "pipeline_phase": "phase_08_weather_sync",
        "provider": active_provider,
        "daily_records_upserted": daily_upserted,
        "hourly_records_upserted": hourly_upserted,
        "pruned_hourly_records": pruned_hourly,
        "water_balance_days": water_balance_days,
        "is_stale_cache": is_stale_cache,
        "nasa_fallback_used": nasa_fallback_used,
        "missing_inputs": missing_inputs,
        "computed_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
    }
