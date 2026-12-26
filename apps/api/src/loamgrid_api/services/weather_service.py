# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from loamgrid_api.schemas.weather import (
    DiseaseRuleItem,
    DiseaseScreeningData,
    DiseaseScreeningResponse,
    GddData,
    GddDayItem,
    GddResponse,
    ParcelWeatherData,
    ParcelWeatherResponse,
    SprayWindowHourItem,
    SprayWindowsData,
    SprayWindowsResponse,
    WaterBalanceData,
    WaterBalanceDayItem,
    WaterBalanceResponse,
    WeatherDailyItem,
)
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_core.agromet.disease_screening import (
    DISEASE_SCREENING_DISCLAIMER,
    DISEASE_SCREENING_METHOD_VERSION,
    evaluate_disease_screening,
)
from loamgrid_core.agromet.fao56 import (
    FAO56_PM_METHOD_VERSION,
    FAO56_WB_METHOD_VERSION,
    CropPresetParams,
    DailyWeatherInput,
    compute_crop_kc,
    compute_water_balance_series,
)
from loamgrid_core.agromet.gdd import GDD_METHOD_VERSION, compute_gdd_series
from loamgrid_core.agromet.series import select_best_daily_series
from loamgrid_core.agromet.spray_windows import (
    SPRAY_METHOD_VERSION,
    HourlySprayInput,
    classify_hourly_spray_windows,
)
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
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)

OPEN_METEO_CITATION = (
    "Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0 "
    "(non-commercial use on free hosted tier)."
)
NASA_POWER_CITATION = (
    "NASA Langley Research Center (LaRC) POWER Project funded through the "
    "NASA Earth Science/Applied Science Program (https://power.larc.nasa.gov/)."
)
COMBINED_WEATHER_CITATION = f"{OPEN_METEO_CITATION} Fallback: {NASA_POWER_CITATION}"


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _load_parcel_irrigation_by_date(
    db: Session,
    *,
    parcel_id: uuid.UUID,
) -> dict[date, float]:
    """Sum non-archived logged irrigation depths (mm) by farm local date for a parcel."""
    return load_parcel_daily_irrigation_mm(db, parcel_id)


def _latest_weather_job(db: Session, parcel_id: uuid.UUID) -> Job | None:
    return (
        db.execute(
            select(Job)
            .where(
                Job.resource_type == "parcel",
                Job.resource_id == parcel_id,
                Job.job_type == "enrichment.weather_sync",
            )
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def _resolve_target_season(
    db: Session,
    *,
    parcel_id: uuid.UUID,
    season_id: uuid.UUID | None,
) -> tuple[Season | None, CropPreset | None]:
    if season_id is not None:
        season = db.execute(
            select(Season).where(
                Season.id == season_id,
                Season.parcel_id == parcel_id,
                Season.archived_at.is_(None),
            )
        ).scalar_one_or_none()
    else:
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
                    .where(
                        Season.parcel_id == parcel_id,
                        Season.archived_at.is_(None),
                    )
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


def _to_weather_daily_item(row: WeatherRecord) -> WeatherDailyItem:
    return WeatherDailyItem(
        local_date=row.local_date,
        observed_at=_ensure_utc(row.observed_at),
        provider=row.provider,
        data_kind=row.data_kind,
        temp_c=row.temp_c,
        tmin_c=row.tmin_c,
        tmax_c=row.tmax_c,
        rh_pct=row.rh_pct,
        rh_min_pct=row.rh_min_pct,
        rh_max_pct=row.rh_max_pct,
        precip_mm=row.precip_mm,
        precip_prob_pct=row.precip_prob_pct,
        wind_10m_ms=row.wind_10m_ms,
        wind_gust_10m_ms=row.wind_gust_10m_ms,
        wind_2m_ms=row.wind_2m_ms,
        solar_rad_mj_m2=row.solar_rad_mj_m2,
        elevation_m=row.elevation_m,
        is_stale_cache=row.is_stale_cache,
    )


def _citation_for_providers(providers: set[str]) -> str:
    has_om = "open_meteo" in providers
    has_nasa = "nasa_power" in providers
    if has_om and has_nasa:
        return COMBINED_WEATHER_CITATION
    if has_nasa:
        return NASA_POWER_CITATION
    return OPEN_METEO_CITATION


def get_parcel_weather(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    days: int,
    data_kind_filter: WeatherDataKind | None = None,
    include_all_sources: bool = False,
) -> ParcelWeatherResponse:
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    today_local = now_utc.astimezone(tz).date()
    start_date = today_local - timedelta(days=days)

    stmt = select(WeatherRecord).where(
        WeatherRecord.parcel_id == parcel.id,
        WeatherRecord.granularity == WeatherGranularity.DAILY,
        WeatherRecord.local_date >= start_date,
    )
    if data_kind_filter is not None:
        stmt = stmt.where(WeatherRecord.data_kind == data_kind_filter)
    stmt = stmt.order_by(WeatherRecord.local_date.asc(), WeatherRecord.retrieved_at.desc())

    raw_rows = list(db.execute(stmt).scalars().all())
    rows = raw_rows if include_all_sources else select_best_daily_series(raw_rows)
    latest_job = _latest_weather_job(db, parcel.id)

    forecast_days: list[WeatherDailyItem] = []
    reanalysis_days: list[WeatherDailyItem] = []
    observed_days: list[WeatherDailyItem] = []
    seen_keys: set[tuple[WeatherDataKind, str, date]] = set()

    for row in rows:
        key = (row.data_kind, row.provider, row.local_date)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        item = _to_weather_daily_item(row)
        if row.data_kind == WeatherDataKind.FORECAST:
            forecast_days.append(item)
        elif row.data_kind == WeatherDataKind.REANALYSIS:
            reanalysis_days.append(item)
        else:
            observed_days.append(item)

    is_stale = any(r.is_stale_cache for r in rows)
    elev = next((r.elevation_m for r in rows if r.elevation_m is not None), None)
    providers = {r.provider for r in rows}

    if not rows:
        provenance = ProvenanceEnvelope(
            data_kind=DataKind.FORECAST,
            epistemic_badge=EpistemicBadge.UNAVAILABLE,
            source_name="Open-Meteo Weather Forecast & Archive / NASA POWER",
            source_identifier=f"parcel:{parcel.id}:weather_unavailable",
            source_citation=COMBINED_WEATHER_CITATION,
            retrieved_at=now_utc,
            observed_at=now_utc,
            method_name="Gridded weather forecast and historical reanalysis sync",
            method_version="weather-sync-v1.0",
            spatial_resolution_m=11000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="missing_days",
                value=days,
                unit="days",
                notes="No weather records synced for this parcel yet.",
            ),
            assumptions=[],
            missing_inputs=["weather_records"],
            advisory_boundary_note=(
                "Run weather sync to load parcel-level forecast and reanalysis records."
            ),
        )
    else:
        primary_kind = (
            DataKind.OBSERVED
            if observed_days and not forecast_days and not reanalysis_days
            else (DataKind.REANALYSIS if reanalysis_days and not forecast_days else DataKind.FORECAST)
        )
        retrieved_at = max(r.retrieved_at for r in rows)
        obs_start = min(r.observed_at for r in rows)
        obs_end = max(r.observed_at for r in rows)
        provenance = ProvenanceEnvelope(
            data_kind=primary_kind,
            epistemic_badge=EpistemicBadge.MEASURED
            if primary_kind == DataKind.OBSERVED
            else EpistemicBadge.ESTIMATED,
            source_name=(
                "NASA POWER Daily Agroclimatology"
                if providers == {"nasa_power"}
                else "Open-Meteo Forecast & ERA5 Archive"
            ),
            source_identifier=rows[0].source_identifier,
            source_citation=_citation_for_providers(providers),
            retrieved_at=retrieved_at,
            observed_at=ObservedTimeRange(start=obs_start, end=obs_end),
            method_name="Parcel centroid gridded meteorological extraction (forecast & reanalysis separated)",
            method_version="weather-sync-v1.0",
            spatial_resolution_m=50000.0 if providers == {"nasa_power"} else 11000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="missing_days",
                value=0,
                unit="days",
                missing_days=0,
                notes=(
                    "Stale cached weather payload served during upstream degradation."
                    if is_stale
                    else "Forecast, reanalysis, and observed series are separated without blending."
                ),
            ),
            assumptions=[
                "10 m wind speed converted to 2 m reference height via FAO-56 Eq. 47.",
                "Gridded model cells (~11 km Open-Meteo / ~50 km NASA POWER) may differ from local microclimate.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Meteorological forecast and reanalysis series are modeled estimates; "
                "verify local field conditions before field operations."
            ),
        )

    return ParcelWeatherResponse(
        data=ParcelWeatherData(
            parcel_id=parcel.id,
            timezone=farm.timezone,
            elevation_m=elev,
            is_stale_cache=is_stale,
            latest_job_status=latest_job.status if latest_job else None,
            latest_job_error_code=latest_job.error_code if latest_job else None,
            forecast_days=forecast_days,
            reanalysis_days=reanalysis_days,
            observed_days=observed_days,
        ),
        provenance=provenance,
    )


def _load_upcoming_hourly_records(
    db: Session,
    *,
    parcel_id: uuid.UUID,
    hours: int,
    include_recent_past: bool = False,
) -> list[WeatherRecord]:
    now_utc = datetime.now(UTC)
    window_start = now_utc - timedelta(hours=24 if include_recent_past else 1)
    rows = list(
        db.execute(
            select(WeatherRecord)
            .where(
                WeatherRecord.parcel_id == parcel_id,
                WeatherRecord.granularity == WeatherGranularity.HOURLY,
                WeatherRecord.observed_at >= window_start,
            )
            .order_by(WeatherRecord.observed_at.asc())
            .limit(hours)
        )
        .scalars()
        .all()
    )
    if not rows:
        # Fallback to latest stored hourly rows when forecast horizon was synced earlier
        rows = list(
            db.execute(
                select(WeatherRecord)
                .where(
                    WeatherRecord.parcel_id == parcel_id,
                    WeatherRecord.granularity == WeatherGranularity.HOURLY,
                )
                .order_by(WeatherRecord.observed_at.desc())
                .limit(hours)
            )
            .scalars()
            .all()
        )
        rows.reverse()
    return rows


def get_parcel_spray_windows(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    hours: int,
) -> SprayWindowsResponse:
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    rows = _load_upcoming_hourly_records(db, parcel_id=parcel.id, hours=hours)

    if not rows:
        return SprayWindowsResponse(
            data=SprayWindowsData(
                parcel_id=parcel.id,
                timezone=farm.timezone,
                status="unavailable",
                is_stale_cache=False,
                thresholds={},
                hours=[],
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.FORECAST,
                epistemic_badge=EpistemicBadge.UNAVAILABLE,
                source_name="Open-Meteo Hourly Forecast",
                source_identifier=f"parcel:{parcel.id}:hourly_unavailable",
                source_citation=OPEN_METEO_CITATION,
                retrieved_at=now_utc,
                observed_at=now_utc,
                method_name="Stull (2011) Wet-Bulb Delta-T & Spray Workability Classifier",
                method_version=SPRAY_METHOD_VERSION,
                spatial_resolution_m=11000.0,
                resampling_method="nearest_grid_cell",
                uncertainty=UncertaintySpec(
                    metric=None,
                    value=None,
                    notes="No fresh hourly forecast rows available for this parcel.",
                ),
                assumptions=[],
                missing_inputs=["hourly_forecast_records"],
                advisory_boundary_note=(
                    "Hourly spray workability requires synced forecast data. "
                    "Refresh weather before planning spray operations."
                ),
            ),
        )

    hourly_inputs = [
        HourlySprayInput(
            observed_at=_ensure_utc(r.observed_at),
            local_time_label=_ensure_utc(r.observed_at).astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            temp_c=r.temp_c,
            rh_pct=r.rh_pct,
            wind_10m_ms=r.wind_10m_ms,
            wind_gust_10m_ms=r.wind_gust_10m_ms,
            precip_mm=r.precip_mm,
            precip_prob_pct=r.precip_prob_pct,
        )
        for r in rows
    ]
    res = classify_hourly_spray_windows(hourly_inputs)
    is_stale = any(r.is_stale_cache for r in rows)
    retrieved_at = max(_ensure_utc(r.retrieved_at) for r in rows)

    return SprayWindowsResponse(
        data=SprayWindowsData(
            parcel_id=parcel.id,
            timezone=farm.timezone,
            status="ready",
            is_stale_cache=is_stale,
            go_hours=res.go_hours,
            caution_hours=res.caution_hours,
            avoid_hours=res.avoid_hours,
            unavailable_hours=res.unavailable_hours,
            thresholds=res.thresholds,
            hours=[
                SprayWindowHourItem(
                    observed_at=h.observed_at,
                    local_time_label=h.local_time_label,
                    status=h.status,
                    temp_c=h.temp_c,
                    rh_pct=h.rh_pct,
                    wet_bulb_c=h.wet_bulb_c,
                    delta_t_c=h.delta_t_c,
                    wind_10m_kmh=h.wind_10m_kmh,
                    wind_gust_10m_kmh=h.wind_gust_10m_kmh,
                    precip_mm=h.precip_mm,
                    precip_prob_pct=h.precip_prob_pct,
                    reasons=h.reasons,
                )
                for h in res.hours
            ],
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.FORECAST,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="Open-Meteo Hourly Forecast",
            source_identifier=rows[0].source_identifier,
            source_citation=OPEN_METEO_CITATION,
            retrieved_at=retrieved_at,
            observed_at=ObservedTimeRange(
                start=_ensure_utc(rows[0].observed_at),
                end=_ensure_utc(rows[-1].observed_at),
            ),
            method_name="Stull (2011) Wet-Bulb Delta-T & Wind/Rain Workability Thresholds",
            method_version=SPRAY_METHOD_VERSION,
            spatial_resolution_m=11000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="hours_evaluated",
                value=len(res.hours),
                unit="hours",
                notes=(
                    "Delta-T computed via Stull (2011) wet-bulb approximation; "
                    "confirm wind gusts and inversion conditions on-site."
                ),
            ),
            assumptions=list(
                dict.fromkeys(
                    [
                        *res.assumptions,
                        "Go thresholds: wind <= 15 km/h, gusts <= 22 km/h, precip prob <= 20%, Delta-T 2-8 C.",
                        (
                            "Avoid thresholds: wind > 22 km/h, gusts > 28 km/h, precip >= 0.2 mm or "
                            "prob > 35%, Delta-T < 1 C or > 10 C."
                        ),
                    ]
                )
            ),
            missing_inputs=[],
            advisory_boundary_note=(
                "Spray window classification is a modeled weather screening aid. "
                "Always verify local wind speed, temperature inversion, and product label "
                "restrictions in-field."
            ),
        ),
    )


def get_parcel_water_balance(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    season_id: uuid.UUID | None = None,
    taw_mm: float | None = None,
    taw_source: str = "default_uncalibrated",
) -> WaterBalanceResponse:
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    today_local = now_utc.astimezone(tz).date()
    season, preset = _resolve_target_season(db, parcel_id=parcel.id, season_id=season_id)

    if season is not None and season.sowing_date is not None and season.sowing_date > today_local:
        days_until = (season.sowing_date - today_local).days
        return WaterBalanceResponse(
            data=WaterBalanceData(
                parcel_id=parcel.id,
                season_id=season.id,
                season_year=season.season_year,
                crop_name=season.crop_name,
                sowing_date=season.sowing_date,
                status="pre_sowing",
                is_stale_cache=False,
                current_crop_stage="pre_sowing",
                missing_inputs=[],
                days=[],
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.REANALYSIS,
                epistemic_badge=EpistemicBadge.ESTIMATED,
                source_name="Open-Meteo / NASA POWER + FAO-56 Crop Preset",
                source_identifier=f"parcel:{parcel.id}:water_balance:{season.id}",
                source_citation=COMBINED_WEATHER_CITATION,
                retrieved_at=now_utc,
                observed_at=now_utc,
                method_name="FAO-56 Penman-Monteith ET0 & Single Crop Coefficient Water Balance",
                method_version=f"{FAO56_PM_METHOD_VERSION} / {FAO56_WB_METHOD_VERSION}",
                spatial_resolution_m=None,
                resampling_method="nearest_grid_cell",
                uncertainty=UncertaintySpec(
                    metric="missing_days",
                    value=0,
                    unit="days",
                    missing_days=0,
                    notes=(
                        f"Planned season begins in {days_until} day(s) on "
                        f"{season.sowing_date.isoformat()} (pre-sowing)."
                    ),
                ),
                assumptions=[
                    (
                        f"Season sowing_date ({season.sowing_date.isoformat()}) is after "
                        f"farm local date ({today_local.isoformat()}); FAO-56 water balance "
                        "starts on sowing_date."
                    ),
                ],
                missing_inputs=[],
                advisory_boundary_note=(
                    "Planned upcoming season has not reached its sowing date yet; "
                    "water balance depletion tracking starts automatically on sowing_date."
                ),
            ),
        )

    stored_wb = (
        list(
            db.execute(
                select(WaterBalance)
                .where(
                    WaterBalance.parcel_id == parcel.id,
                    WaterBalance.season_id == season.id,
                )
                .order_by(WaterBalance.balance_date.asc())
            )
            .scalars()
            .all()
        )
        if season is not None
        else []
    )

    daily_weather = select_best_daily_series(
        list(
            db.execute(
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
    )
    is_stale = any(w.is_stale_cache for w in daily_weather)
    providers = {w.provider for w in daily_weather}

    # If no weather exists at all and no stored water balance exists -> UNAVAILABLE or INSUFFICIENT_INPUTS
    missing_season_fields: list[str] = []
    if season is None:
        missing_season_fields.extend(["season.active_season", "season.sowing_date", "season.crop_preset"])
    else:
        if season.sowing_date is None:
            missing_season_fields.append("season.sowing_date")
        if preset is None:
            missing_season_fields.append("season.crop_preset")

    if not daily_weather and not stored_wb:
        all_missing = [*missing_season_fields, "weather_records"]
        badge = (
            EpistemicBadge.INSUFFICIENT_INPUTS
            if missing_season_fields
            else EpistemicBadge.UNAVAILABLE
        )
        status_val: Literal["computed", "insufficient_inputs", "unavailable", "pre_sowing"] = (
            "insufficient_inputs" if missing_season_fields else "unavailable"
        )
        return WaterBalanceResponse(
            data=WaterBalanceData(
                parcel_id=parcel.id,
                season_id=season.id if season else None,
                season_year=season.season_year if season else None,
                crop_name=season.crop_name if season else None,
                sowing_date=season.sowing_date if season else None,
                status=status_val,
                is_stale_cache=False,
                missing_inputs=all_missing,
                days=[],
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.REANALYSIS,
                epistemic_badge=badge,
                source_name="Open-Meteo / NASA POWER + Parcel Agronomy",
                source_identifier=f"parcel:{parcel.id}:water_balance",
                source_citation=COMBINED_WEATHER_CITATION,
                retrieved_at=now_utc,
                observed_at=now_utc,
                method_name="FAO-56 Penman-Monteith & Root-Zone Water Balance",
                method_version=FAO56_WB_METHOD_VERSION,
                spatial_resolution_m=None,
                resampling_method="nearest_grid_cell",
                uncertainty=UncertaintySpec(
                    metric="missing_days",
                    value=0,
                    unit="days",
                    missing_days=0,
                    notes="Sync weather records and configure sowing date and crop preset to compute water balance.",
                ),
                assumptions=[],
                missing_inputs=all_missing,
                advisory_boundary_note=(
                    "Provide sowing date, FAO-56 crop preset, and synced weather data to "
                    "calculate root-zone depletion estimates."
                ),
            ),
        )

    # If season has missing sowing_date/preset OR stored_wb is absent, compute on-the-fly from daily_weather
    active_cal = (
        load_active_parcel_calibration(db, parcel.id, season_id=season.id if season else None)
        if taw_mm is None
        else None
    )
    resolved_taw_mm = taw_mm if taw_mm is not None else (active_cal.taw_mm if active_cal else None)
    resolved_taw_source = (
        taw_source
        if taw_mm is not None
        else (active_cal.taw_source if active_cal else taw_source)
    )

    if missing_season_fields or not stored_wb:
        centroid_pt = parse_point_element(parcel.centroid)
        lat = centroid_pt.lat if centroid_pt is not None else None
        weather_inputs = [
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
            for w in daily_weather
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
                stage_days_json={str(k): int(v) for k, v in (preset.stage_days_json or {}).items()},
            )
            if preset is not None
            else None
        )
        irrigation_by_date = load_parcel_daily_irrigation_mm(db, parcel.id)
        wb_res = compute_water_balance_series(
            weather_inputs,
            season.sowing_date if season else None,
            preset_params,
            taw_mm=resolved_taw_mm,
            taw_source=resolved_taw_source,
            kc_overrides=active_cal.kc_overrides if active_cal else None,
            calibration_id=str(active_cal.calibration_id) if active_cal else None,
            as_of_date=today_local,
            expected_harvest_date=season.expected_harvest_date if season else None,
            irrigation_by_date=irrigation_by_date,
        )
        day_items = [
            WaterBalanceDayItem(
                balance_date=r.balance_date,
                weather_data_kind=WeatherDataKind(r.weather_data_kind),
                weather_provider=r.weather_provider,
                et0_mm=r.et0_mm,
                kc=r.kc,
                etc_mm=r.etc_mm,
                crop_stage=r.crop_stage,
                precip_mm=r.precip_mm,
                effective_precip_mm=r.effective_precip_mm,
                irrigation_mm=r.irrigation_mm,
                daily_balance_mm=r.daily_balance_mm,
                cumulative_deficit_mm=r.cumulative_deficit_mm,
                status=(
                    WaterBalanceStatus.COMPUTED
                    if r.status == "computed"
                    else WaterBalanceStatus.INSUFFICIENT_INPUTS
                ),
                missing_inputs=r.missing_inputs,
            )
            for r in wb_res.rows
        ]
        current_stage = next(
            (d.crop_stage for d in reversed(day_items) if d.crop_stage is not None), None
        )
        overall_status: Literal["computed", "insufficient_inputs", "unavailable", "pre_sowing"] = (
            "computed"
            if wb_res.status == "computed"
            else ("pre_sowing" if wb_res.status == "pre_sowing" else "insufficient_inputs")
        )
        retrieved_at = max((_ensure_utc(w.retrieved_at) for w in daily_weather), default=now_utc)
        obs_start = _ensure_utc(daily_weather[0].observed_at) if daily_weather else now_utc
        obs_end = _ensure_utc(daily_weather[-1].observed_at) if daily_weather else now_utc
        assumptions = wb_res.assumptions
        missing_out = wb_res.missing_inputs
        missing_days = wb_res.missing_days
        total_et0 = wb_res.total_et0_mm
        total_etc = wb_res.total_etc_mm
        total_precip = wb_res.total_precip_mm
        total_eff_precip = wb_res.total_effective_precip_mm
        latest_def = wb_res.latest_cumulative_deficit_mm
    else:
        day_items = [
            WaterBalanceDayItem(
                balance_date=r.balance_date,
                weather_data_kind=r.weather_data_kind,
                weather_provider=r.weather_provider,
                et0_mm=r.et0_mm,
                kc=r.kc,
                etc_mm=r.etc_mm,
                crop_stage=r.crop_stage,
                precip_mm=r.precip_mm,
                effective_precip_mm=r.effective_precip_mm,
                irrigation_mm=r.irrigation_mm,
                daily_balance_mm=r.daily_balance_mm,
                cumulative_deficit_mm=r.cumulative_deficit_mm,
                status=r.status,
                missing_inputs=list(r.missing_inputs or []),
            )
            for r in stored_wb
        ]
        computed_rows = [d for d in day_items if d.status == WaterBalanceStatus.COMPUTED]
        missing_days = sum(1 for d in day_items if d.status == WaterBalanceStatus.INSUFFICIENT_INPUTS)
        if season is not None and season.sowing_date is not None and season.sowing_date <= today_local:
            window_end = (
                min(today_local, season.expected_harvest_date)
                if season.expected_harvest_date is not None
                else today_local
            )
            present_dates = {d.balance_date for d in day_items}
            cursor = season.sowing_date
            while cursor <= window_end:
                if cursor not in present_dates:
                    missing_days += 1
                cursor += timedelta(days=1)
        overall_status = "computed" if computed_rows else "insufficient_inputs"
        missing_out = sorted({m for d in day_items for m in d.missing_inputs})
        assumptions = list(stored_wb[-1].assumptions_json or [])
        et0_vals = [d.et0_mm for d in day_items if d.et0_mm is not None]
        etc_vals = [d.etc_mm for d in day_items if d.etc_mm is not None]
        p_vals = [d.precip_mm for d in day_items if d.precip_mm is not None]
        pe_vals = [d.effective_precip_mm for d in day_items if d.effective_precip_mm is not None]
        total_et0 = round(sum(et0_vals), 3) if et0_vals else None
        total_etc = round(sum(etc_vals), 3) if etc_vals else None
        total_precip = round(sum(p_vals), 3) if p_vals else None
        total_eff_precip = round(sum(pe_vals), 3) if pe_vals else None
        latest_def = next(
            (d.cumulative_deficit_mm for d in reversed(day_items) if d.cumulative_deficit_mm is not None),
            None,
        )
        current_stage = next(
            (d.crop_stage for d in reversed(day_items) if d.crop_stage is not None), None
        )
        retrieved_at = max(_ensure_utc(r.computed_at) for r in stored_wb)
        obs_start = datetime.combine(
            day_items[0].balance_date, datetime.min.time(), tzinfo=tz
        ).astimezone(UTC)
        obs_end = datetime.combine(
            day_items[-1].balance_date,
            datetime.max.time().replace(microsecond=0),
            tzinfo=tz,
        ).astimezone(UTC)
        providers = providers or {r.weather_provider for r in stored_wb}

    ep_badge = (
        EpistemicBadge.ESTIMATED
        if overall_status in ("computed", "pre_sowing")
        else EpistemicBadge.INSUFFICIENT_INPUTS
    )

    return WaterBalanceResponse(
        data=WaterBalanceData(
            parcel_id=parcel.id,
            season_id=season.id if season else None,
            season_year=season.season_year if season else None,
            crop_name=season.crop_name if season else None,
            sowing_date=season.sowing_date if season else None,
            status=overall_status,
            is_stale_cache=is_stale,
            total_et0_mm=total_et0,
            total_etc_mm=total_etc,
            total_precip_mm=total_precip,
            total_effective_precip_mm=total_eff_precip,
            latest_cumulative_deficit_mm=latest_def,
            current_crop_stage=current_stage,
            missing_inputs=missing_out,
            days=day_items,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.REANALYSIS,
            epistemic_badge=ep_badge,
            source_name="Open-Meteo / NASA POWER + FAO-56 Crop Preset",
            source_identifier=f"parcel:{parcel.id}:water_balance:{season.id if season else 'none'}",
            source_citation=_citation_for_providers(providers),
            retrieved_at=retrieved_at,
            observed_at=ObservedTimeRange(start=obs_start, end=obs_end),
            method_name="FAO-56 Penman-Monteith ET0 & Single Crop Coefficient Water Balance",
            method_version=f"{FAO56_PM_METHOD_VERSION} / {FAO56_WB_METHOD_VERSION}",
            spatial_resolution_m=None,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="missing_days",
                value=missing_days,
                unit="days",
                missing_days=missing_days,
                notes=(
                    "Reference ET0 computed where weather exists; missing season inputs prevent ETc/depletion."
                    if overall_status == "insufficient_inputs"
                    else (
                        f"Calibrated parcel parameters applied ({active_cal.calibration_source})."
                        if active_cal is not None
                        else "Uncalibrated default root-zone TAW = 100 mm; calibrate with soil lab/sensor data."
                    )
                ),
            ),
            assumptions=assumptions,
            missing_inputs=missing_out,
            advisory_boundary_note=(
                "Water balance outputs are uncalibrated agronomic model estimates, not physical "
                "soil-moisture measurements. Verify soil moisture before irrigation."
            ),
        ),
    )


def get_parcel_gdd(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    season_id: uuid.UUID | None = None,
) -> GddResponse:
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    today_local = now_utc.astimezone(tz).date()
    season, preset = _resolve_target_season(db, parcel_id=parcel.id, season_id=season_id)

    daily_weather = select_best_daily_series(
        list(
            db.execute(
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
    )
    is_stale = any(w.is_stale_cache for w in daily_weather)
    providers = {w.provider for w in daily_weather}
    centroid_pt = parse_point_element(parcel.centroid)
    lat = centroid_pt.lat if centroid_pt is not None else None

    if not daily_weather and (season is None or season.sowing_date is None or preset is None):
        missing = []
        if season is None:
            missing.extend(["season.active_season", "season.sowing_date", "season.crop_preset"])
        else:
            if season.sowing_date is None:
                missing.append("season.sowing_date")
            if preset is None:
                missing.append("crop_preset.base_temp_c")
                missing.append("crop_preset.upper_temp_c")
        missing.append("weather_records")
        return GddResponse(
            data=GddData(
                parcel_id=parcel.id,
                season_id=season.id if season else None,
                crop_name=season.crop_name if season else None,
                sowing_date=season.sowing_date if season else None,
                status="insufficient_inputs",
                is_stale_cache=False,
                missing_inputs=missing,
                days=[],
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.REANALYSIS,
                epistemic_badge=EpistemicBadge.INSUFFICIENT_INPUTS,
                source_name="Open-Meteo / NASA POWER + Crop Thermal Preset",
                source_identifier=f"parcel:{parcel.id}:gdd",
                source_citation=COMBINED_WEATHER_CITATION,
                retrieved_at=now_utc,
                observed_at=now_utc,
                method_name="Capped Growing Degree Days (GDD)",
                method_version=GDD_METHOD_VERSION,
                spatial_resolution_m=None,
                resampling_method="nearest_grid_cell",
                uncertainty=UncertaintySpec(
                    metric="missing_days",
                    value=0,
                    unit="days",
                    missing_days=0,
                    notes="Season sowing date, crop preset, and daily temperatures are required.",
                ),
                assumptions=[],
                missing_inputs=missing,
                advisory_boundary_note=(
                    "Configure sowing date and crop preset and sync weather to compute "
                    "cumulative thermal time."
                ),
            ),
        )

    weather_inputs = [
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
            provider=w.provider,
            data_kind=w.data_kind.value,
        )
        for w in daily_weather
    ]

    gdd_res = compute_gdd_series(
        weather_inputs,
        sowing_date=season.sowing_date if season else None,
        base_temp_c=float(preset.base_temp_c) if preset else None,
        upper_temp_c=float(preset.upper_temp_c) if preset else None,
        as_of_date=today_local,
        expected_harvest_date=season.expected_harvest_date if season else None,
    )

    current_stage: str | None = None
    if season is not None and season.sowing_date is not None and preset is not None:
        _, current_stage = compute_crop_kc(
            (today_local - season.sowing_date).days,
            float(preset.kc_ini),
            float(preset.kc_mid),
            float(preset.kc_end),
            {str(k): int(v) for k, v in (preset.stage_days_json or {}).items()},
        )

    if gdd_res.status == "pre_sowing":
        status_val: Literal["computed", "insufficient_inputs", "unavailable", "pre_sowing"] = (
            "pre_sowing"
        )
        badge = EpistemicBadge.ESTIMATED
    elif gdd_res.status == "computed":
        status_val = "computed"
        badge = EpistemicBadge.ESTIMATED
    elif not daily_weather and not gdd_res.missing_inputs:
        status_val = "unavailable"
        badge = EpistemicBadge.UNAVAILABLE
    else:
        status_val = "insufficient_inputs"
        badge = EpistemicBadge.INSUFFICIENT_INPUTS

    retrieved_at = max((_ensure_utc(w.retrieved_at) for w in daily_weather), default=now_utc)
    obs_at: datetime | ObservedTimeRange = (
        ObservedTimeRange(
            start=_ensure_utc(daily_weather[0].observed_at),
            end=_ensure_utc(daily_weather[-1].observed_at),
        )
        if daily_weather
        else now_utc
    )

    return GddResponse(
        data=GddData(
            parcel_id=parcel.id,
            season_id=season.id if season else None,
            crop_name=season.crop_name if season else None,
            sowing_date=season.sowing_date if season else None,
            status=status_val,
            is_stale_cache=is_stale,
            total_gdd=gdd_res.total_gdd,
            base_temp_c=gdd_res.base_temp_c,
            upper_temp_c=gdd_res.upper_temp_c,
            current_crop_stage=current_stage,
            observed_days=gdd_res.observed_days,
            missing_days=gdd_res.missing_days,
            missing_inputs=gdd_res.missing_inputs,
            days=[
                GddDayItem(
                    local_date=r.local_date,
                    tmin_c=r.tmin_c,
                    tmax_c=r.tmax_c,
                    gdd_daily=r.gdd_daily,
                    gdd_cumulative=r.gdd_cumulative,
                    is_missing=r.is_missing,
                )
                for r in gdd_res.rows
            ],
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.REANALYSIS,
            epistemic_badge=badge,
            source_name="Open-Meteo / NASA POWER + Crop Thermal Thresholds",
            source_identifier=f"parcel:{parcel.id}:gdd:{season.id if season else 'none'}",
            source_citation=_citation_for_providers(providers),
            retrieved_at=retrieved_at,
            observed_at=obs_at,
            method_name="Capped Growing Degree Days (GDD)",
            method_version=GDD_METHOD_VERSION,
            spatial_resolution_m=None,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="missing_days",
                value=gdd_res.missing_days,
                unit="days",
                missing_days=gdd_res.missing_days,
                notes=(
                    f"{gdd_res.missing_days} day(s) missing temperature observations were excluded without zero-fill."
                    if gdd_res.missing_days > 0
                    else "Thermal time alone does not capture photoperiod, drought stress, or cultivar microclimate."
                ),
            ),
            assumptions=gdd_res.assumptions,
            missing_inputs=gdd_res.missing_inputs,
            advisory_boundary_note=(
                "GDD phenology is a thermal-time estimate; confirm actual crop growth stage "
                "(e.g. Zadoks/BBCH) by physical field scouting."
            ),
        ),
    )


def get_parcel_disease_screening(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
) -> DiseaseScreeningResponse:
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    rows = _load_upcoming_hourly_records(
        db,
        parcel_id=parcel.id,
        hours=72,
        include_recent_past=True,
    )

    hourly_inputs = [
        HourlySprayInput(
            observed_at=_ensure_utc(r.observed_at),
            local_time_label=_ensure_utc(r.observed_at).astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            temp_c=r.temp_c,
            rh_pct=r.rh_pct,
            wind_10m_ms=r.wind_10m_ms,
            wind_gust_10m_ms=r.wind_gust_10m_ms,
            precip_mm=r.precip_mm,
            precip_prob_pct=r.precip_prob_pct,
        )
        for r in rows
    ]
    res = evaluate_disease_screening(hourly_inputs)
    is_stale = any(r.is_stale_cache for r in rows)
    retrieved_at = max((_ensure_utc(r.retrieved_at) for r in rows), default=now_utc)
    obs_at: datetime | ObservedTimeRange = (
        ObservedTimeRange(
            start=_ensure_utc(rows[0].observed_at),
            end=_ensure_utc(rows[-1].observed_at),
        )
        if rows
        else now_utc
    )

    return DiseaseScreeningResponse(
        data=DiseaseScreeningData(
            parcel_id=parcel.id,
            risk_level=res.risk_level,
            matched_hours=res.matched_hours,
            evaluated_hours=res.evaluated_hours,
            precip_48h_mm=res.precip_48h_mm,
            thresholds_used=res.thresholds_used,
            rules=[
                DiseaseRuleItem(
                    rule_id=rule.rule_id,
                    label=rule.label,
                    triggered=rule.triggered,
                    observed_value=rule.observed_value,
                    threshold_summary=rule.threshold_summary,
                )
                for rule in res.rules
            ],
            disclaimer=DISEASE_SCREENING_DISCLAIMER,
            is_stale_cache=is_stale,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.FORECAST,
            epistemic_badge=EpistemicBadge.PROVISIONAL,
            source_name="Open-Meteo 72h Hourly Weather + Regional Screening Rules",
            source_identifier=rows[0].source_identifier if rows else f"parcel:{parcel.id}:disease_screen",
            source_citation=OPEN_METEO_CITATION,
            retrieved_at=retrieved_at,
            observed_at=obs_at,
            method_name="Uncalibrated Regional Weather-Favorability Disease Screening",
            method_version=DISEASE_SCREENING_METHOD_VERSION,
            spatial_resolution_m=11000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="matched_hours",
                value=res.matched_hours,
                unit="hours",
                notes=(
                    "Uncalibrated regional thresholds; does not account for inoculum pressure, "
                    "cultivar resistance, or canopy microclimate."
                ),
            ),
            assumptions=[
                "Foliar fungal humidity window: RH >= 85% and 15-28 C (Moderate >= 6h, Elevated >= 14h).",
                "Rain-splash window: 48h cumulative precip >= 10 mm at 12-26 C mean temperature.",
            ],
            missing_inputs=res.missing_inputs,
            advisory_boundary_note=DISEASE_SCREENING_DISCLAIMER,
        ),
    )


def recompute_parcel_season_water_balance(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    season: Season,
    taw_mm: float | None = None,
    taw_source: str = "default_uncalibrated",
    commit: bool = False,
) -> int:
    """Recompute persisted WaterBalance rows for a parcel season from stored weather_records."""
    now_utc = datetime.now(UTC)
    tz = _safe_zoneinfo(farm.timezone)
    today_local = now_utc.astimezone(tz).date()

    stored_daily = list(
        db.execute(
            select(WeatherRecord)
            .where(
                WeatherRecord.parcel_id == parcel.id,
                WeatherRecord.granularity == WeatherGranularity.DAILY,
            )
            .order_by(WeatherRecord.local_date.asc(), WeatherRecord.retrieved_at.desc())
        )
        .scalars()
        .all()
    )

    # Clear existing persisted rows for this parcel+season so stale date spans never linger.
    db.execute(
        delete(WaterBalance).where(
            WaterBalance.parcel_id == parcel.id,
            WaterBalance.season_id == season.id,
        )
    )

    if not stored_daily:
        if commit:
            db.commit()
        else:
            db.flush()
        return 0

    ordered_records = select_best_daily_series(stored_daily)
    centroid_pt = parse_point_element(parcel.centroid)
    lat = centroid_pt.lat if centroid_pt is not None else None
    preset = (
        db.get(CropPreset, season.crop_preset_id)
        if season.crop_preset_id is not None
        else None
    )
    preset_params = (
        CropPresetParams(
            slug=preset.slug,
            name=preset.name,
            base_temp_c=float(preset.base_temp_c),
            upper_temp_c=float(preset.upper_temp_c),
            kc_ini=float(preset.kc_ini),
            kc_mid=float(preset.kc_mid),
            kc_end=float(preset.kc_end),
            stage_days_json={str(k): int(v) for k, v in (preset.stage_days_json or {}).items()},
        )
        if preset is not None
        else None
    )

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

    active_cal = (
        load_active_parcel_calibration(db, parcel.id, season_id=season.id)
        if taw_mm is None
        else None
    )
    resolved_taw_mm = taw_mm if taw_mm is not None else (active_cal.taw_mm if active_cal else None)
    resolved_taw_source = (
        taw_source
        if taw_mm is not None
        else (active_cal.taw_source if active_cal else taw_source)
    )

    irrigation_by_date = load_parcel_daily_irrigation_mm(db, parcel.id)
    wb_res = compute_water_balance_series(
        daily_inputs,
        season.sowing_date,
        preset_params,
        taw_mm=resolved_taw_mm,
        taw_source=resolved_taw_source,
        kc_overrides=active_cal.kc_overrides if active_cal else None,
        calibration_id=str(active_cal.calibration_id) if active_cal else None,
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

    if wb_res.status == "pre_sowing" or not wb_res.rows:
        if commit:
            db.commit()
        else:
            db.flush()
        return 0

    new_rows: list[WaterBalance] = []
    for row in wb_res.rows:
        g_row = gdd_by_date.get(row.balance_date)
        new_rows.append(
            WaterBalance(
                parcel_id=parcel.id,
                farm_id=parcel.farm_id,
                season_id=season.id,
                balance_date=row.balance_date,
                weather_data_kind=WeatherDataKind(row.weather_data_kind),
                weather_provider=row.weather_provider,
                et0_mm=row.et0_mm,
                kc=row.kc,
                etc_mm=row.etc_mm,
                crop_stage=row.crop_stage,
                precip_mm=row.precip_mm,
                effective_precip_mm=row.effective_precip_mm,
                irrigation_mm=row.irrigation_mm,
                daily_balance_mm=row.daily_balance_mm,
                cumulative_deficit_mm=row.cumulative_deficit_mm,
                gdd_daily=g_row.gdd_daily if g_row else None,
                gdd_cumulative=g_row.gdd_cumulative if g_row else None,
                status=(
                    WaterBalanceStatus.COMPUTED
                    if row.status == "computed"
                    else WaterBalanceStatus.INSUFFICIENT_INPUTS
                ),
                missing_inputs=row.missing_inputs,
                method_version=FAO56_WB_METHOD_VERSION,
                assumptions_json=row.assumptions,
                computed_at=now_utc,
            )
        )

    db.add_all(new_rows)
    if commit:
        db.commit()
    else:
        db.flush()
    return len(new_rows)
