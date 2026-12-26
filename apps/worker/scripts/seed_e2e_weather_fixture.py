# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Deterministic E2E fixture seeder for Phase 13/13.5 Operations -> FAO-56 Playwright tests.

Seeds daily reanalysis/forecast WeatherRecord rows and recomputes baseline WaterBalance
rows (initially irrigation_mm = 0.0) without calling external meteorological APIs.
"""

from __future__ import annotations

import argparse
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select

from loamgrid_core.agromet.fao56 import (
    FAO56_WB_METHOD_VERSION,
    CropPresetParams,
    DailyWeatherInput,
    compute_water_balance_series,
)
from loamgrid_core.agromet.gdd import compute_gdd_series
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.parcels import CropPreset, Parcel, Season, SeasonStatus
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.operations.irrigation_bridge import load_parcel_daily_irrigation_mm
from loamgrid_worker.handlers.enrichment_stubs import _extract_lon_lat
from loamgrid_worker.handlers.weather_sync import _upsert_water_balance_rows, _upsert_weather_rows
from loamgrid_worker.providers.open_meteo import ParsedWeatherRow


def seed_parcel_weather_fixture(parcel_id: uuid.UUID, settings: Settings) -> dict[str, Any]:
    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            parcel = session.get(Parcel, parcel_id)
            if parcel is None:
                raise RuntimeError(f"Parcel {parcel_id} not found in database.")
            farm = session.get(Farm, parcel.farm_id)
            tz_name = farm.timezone if farm is not None and farm.timezone else "UTC"
            try:
                tz = ZoneInfo(tz_name)
            except ZoneInfoNotFoundError:
                tz = ZoneInfo("UTC")
                tz_name = "UTC"

            lon, lat = _extract_lon_lat(parcel.centroid)
            now_utc = datetime.now(UTC).replace(microsecond=0)
            today_local = now_utc.astimezone(tz).date()

            season = (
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
            preset = (
                session.get(CropPreset, season.crop_preset_id)
                if season is not None and season.crop_preset_id is not None
                else None
            )

            start_date = (
                season.sowing_date
                if season is not None and season.sowing_date is not None
                else today_local - timedelta(days=20)
            )
            end_date = today_local + timedelta(days=3)
            total_days = max(1, (end_date - start_date).days + 1)

            parsed_rows: list[ParsedWeatherRow] = []
            for offset in range(total_days):
                local_d = start_date + timedelta(days=offset)
                data_kind = (
                    WeatherDataKind.REANALYSIS
                    if local_d < today_local
                    else WeatherDataKind.FORECAST
                )
                obs_utc = datetime(
                    local_d.year, local_d.month, local_d.day, 12, 0, tzinfo=tz
                ).astimezone(UTC)
                parsed_rows.append(
                    ParsedWeatherRow(
                        provider="open_meteo",
                        data_kind=data_kind,
                        granularity=WeatherGranularity.DAILY,
                        observed_at=obs_utc,
                        local_date=local_d,
                        timezone_name=tz_name,
                        elevation_m=138.0,
                        temp_c=20.0,
                        tmin_c=12.0,
                        tmax_c=28.0,
                        rh_pct=50.0,
                        rh_min_pct=30.0,
                        rh_max_pct=70.0,
                        precip_mm=0.0,
                        precip_prob_pct=5.0 if data_kind == WeatherDataKind.FORECAST else None,
                        wind_10m_ms=3.0,
                        wind_gust_10m_ms=4.5,
                        wind_2m_ms=2.24,
                        solar_rad_mj_m2=18.5,
                        source_identifier="e2e-weather-fixture",
                        retrieved_at=now_utc,
                        is_stale_cache=False,
                    )
                )

            for hr in range(1, 25):
                hr_utc = now_utc.replace(minute=0, second=0) + timedelta(hours=hr)
                parsed_rows.append(
                    ParsedWeatherRow(
                        provider="open_meteo",
                        data_kind=WeatherDataKind.FORECAST,
                        granularity=WeatherGranularity.HOURLY,
                        observed_at=hr_utc,
                        local_date=hr_utc.astimezone(tz).date(),
                        timezone_name=tz_name,
                        elevation_m=138.0,
                        temp_c=22.0,
                        tmin_c=None,
                        tmax_c=None,
                        rh_pct=52.0,
                        rh_min_pct=None,
                        rh_max_pct=None,
                        precip_mm=0.0,
                        precip_prob_pct=5.0,
                        wind_10m_ms=2.4,
                        wind_gust_10m_ms=3.8,
                        wind_2m_ms=1.8,
                        solar_rad_mj_m2=None,
                        source_identifier="e2e-weather-fixture",
                        retrieved_at=now_utc,
                        is_stale_cache=False,
                    )
                )

            daily_upserted = _upsert_weather_rows(
                session,
                parcel_id=parcel.id,
                farm_id=parcel.farm_id,
                rows=parsed_rows,
            )
            session.commit()

            wb_days = 0
            if season is not None:
                stored_daily = list(
                    session.execute(
                        select(WeatherRecord)
                        .where(
                            WeatherRecord.parcel_id == parcel.id,
                            WeatherRecord.granularity == WeatherGranularity.DAILY,
                        )
                        .order_by(WeatherRecord.local_date.asc())
                    )
                    .scalars()
                    .all()
                )
                irrigation_by_date = load_parcel_daily_irrigation_mm(session, parcel.id)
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
                    for rec in stored_daily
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
                    season.sowing_date,
                    preset_params,
                    as_of_date=today_local,
                    expected_harvest_date=season.expected_harvest_date,
                    irrigation_by_date=irrigation_by_date,
                )
                gdd_res = compute_gdd_series(
                    daily_inputs,
                    sowing_date=season.sowing_date,
                    base_temp_c=preset_params.base_temp_c if preset_params else None,
                    upper_temp_c=preset_params.upper_temp_c if preset_params else None,
                    as_of_date=today_local,
                    expected_harvest_date=season.expected_harvest_date,
                )
                gdd_by_date = {g.local_date: g for g in gdd_res.rows}

                session.execute(
                    delete(WaterBalance).where(
                        WaterBalance.parcel_id == parcel.id,
                        WaterBalance.season_id == season.id,
                    )
                )
                wb_db_rows = []
                for row in wb_res.rows:
                    g_row = gdd_by_date.get(row.balance_date)
                    wb_db_rows.append(
                        {
                            "id": uuid.uuid4(),
                            "parcel_id": parcel.id,
                            "farm_id": parcel.farm_id,
                            "season_id": season.id,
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
                wb_days = _upsert_water_balance_rows(
                    session,
                    parcel_id=parcel.id,
                    farm_id=parcel.farm_id,
                    season_id=season.id,
                    wb_rows=wb_db_rows,
                )
                session.commit()

        return {
            "parcel_id": str(parcel_id),
            "weather_rows": daily_upserted,
            "water_balance_days": wb_days,
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed deterministic Phase 13 E2E weather fixture.")
    parser.add_argument("--parcel-id", required=True, help="Target Parcel UUID")
    args = parser.parse_args()

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="local",
        DATABASE_URL=os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        ),
        S3_INTERNAL_ENDPOINT_URL=os.environ.get(
            "S3_INTERNAL_ENDPOINT_URL", "http://localhost:8333"
        ),
        S3_PUBLIC_ENDPOINT_URL=os.environ.get("S3_PUBLIC_ENDPOINT_URL", "http://localhost:8333"),
        S3_BUCKET=os.environ.get("S3_BUCKET", "loamgrid-local"),
        S3_ACCESS_KEY_ID=os.environ.get("S3_ACCESS_KEY_ID", "loamgrid_local_key"),
        S3_SECRET_ACCESS_KEY=os.environ.get("S3_SECRET_ACCESS_KEY", "loamgrid_local_secret"),
        CORS_ALLOW_ORIGINS=os.environ.get(
            "CORS_ALLOW_ORIGINS", '["http://localhost:3000","http://127.0.0.1:3000"]'
        ),
    )
    summary = seed_parcel_weather_fixture(uuid.UUID(args.parcel_id), settings)
    print(f"SEEDED_OK {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
