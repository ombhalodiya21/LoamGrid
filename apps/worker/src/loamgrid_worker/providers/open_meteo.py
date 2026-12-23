# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.agromet.fao56 import wind_10m_to_2m
from loamgrid_core.models.weather import WeatherDataKind, WeatherGranularity
from loamgrid_core.providers.base_client import BaseProviderClient
from loamgrid_core.providers.cache_keys import weather_cache_key
from loamgrid_core.providers.policies import get_provider_policy

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
REANALYSIS_ARCHIVE_TTL_SECONDS = 30 * 86400

_DAILY_VARIABLES = (
    "temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
    "relative_humidity_2m_mean,relative_humidity_2m_max,relative_humidity_2m_min,"
    "precipitation_sum,precipitation_probability_max,"
    "wind_speed_10m_max,wind_speed_10m_mean,shortwave_radiation_sum"
)

_HOURLY_VARIABLES = (
    "temperature_2m,relative_humidity_2m,precipitation,"
    "precipitation_probability,wind_speed_10m,wind_gusts_10m,shortwave_radiation"
)


@dataclass(frozen=True, slots=True)
class ParsedWeatherRow:
    """Normalized meteorological record ready for atomic DB upsert."""

    provider: str
    data_kind: WeatherDataKind
    granularity: WeatherGranularity
    observed_at: datetime
    local_date: date
    timezone_name: str
    elevation_m: float | None
    temp_c: float | None
    tmin_c: float | None
    tmax_c: float | None
    rh_pct: float | None
    rh_min_pct: float | None
    rh_max_pct: float | None
    precip_mm: float | None
    precip_prob_pct: float | None
    wind_10m_ms: float | None
    wind_gust_10m_ms: float | None
    wind_2m_ms: float | None
    solar_rad_mj_m2: float | None
    source_identifier: str
    retrieved_at: datetime
    is_stale_cache: bool


@dataclass(frozen=True, slots=True)
class OpenMeteoFetchBundle:
    """Parsed daily + hourly Open-Meteo records and provenance flags."""

    daily_rows: list[ParsedWeatherRow]
    hourly_rows: list[ParsedWeatherRow]
    elevation_m: float | None
    is_stale_cache: bool


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _val_at(series: list[Any] | None, idx: int) -> float | None:
    if series is None or idx >= len(series):
        return None
    val = series[idx]
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num


def _parse_open_meteo_daily(
    payload: dict[str, Any],
    *,
    lat: float,
    lon: float,
    timezone_name: str,
    retrieved_at: datetime,
    is_stale_cache: bool,
    today_local: date,
    force_data_kind: WeatherDataKind | None = None,
) -> tuple[list[ParsedWeatherRow], float | None]:
    daily = payload.get("daily")
    if not isinstance(daily, dict):
        return [], None

    raw_elev = payload.get("elevation")
    elevation_m = float(raw_elev) if isinstance(raw_elev, (int, float)) else None
    tz = _safe_zoneinfo(timezone_name)
    times = daily.get("time") or []
    if not isinstance(times, list):
        return [], elevation_m

    rows: list[ParsedWeatherRow] = []
    for idx, raw_day in enumerate(times):
        try:
            local_d = date.fromisoformat(str(raw_day)[:10])
        except ValueError:
            continue

        data_kind = (
            force_data_kind
            if force_data_kind is not None
            else (
                WeatherDataKind.REANALYSIS
                if local_d < today_local
                else WeatherDataKind.FORECAST
            )
        )
        observed_at = datetime.combine(local_d, time(0, 0), tzinfo=tz).astimezone(UTC)

        u10_mean = _val_at(daily.get("wind_speed_10m_mean"), idx)
        u10_max = _val_at(daily.get("wind_speed_10m_max"), idx)
        u10_for_2m = u10_mean if u10_mean is not None else u10_max
        u2_ms = (
            round(wind_10m_to_2m(u10_for_2m), 4)
            if u10_for_2m is not None and u10_for_2m >= 0.0
            else None
        )

        temp_c = _val_at(daily.get("temperature_2m_mean"), idx)
        tmin_c = _val_at(daily.get("temperature_2m_min"), idx)
        tmax_c = _val_at(daily.get("temperature_2m_max"), idx)
        rh_pct = _val_at(daily.get("relative_humidity_2m_mean"), idx)
        rh_min_pct = _val_at(daily.get("relative_humidity_2m_min"), idx)
        rh_max_pct = _val_at(daily.get("relative_humidity_2m_max"), idx)
        precip_mm = _val_at(daily.get("precipitation_sum"), idx)
        precip_prob_pct = _val_at(daily.get("precipitation_probability_max"), idx)
        solar_rad_mj_m2 = _val_at(daily.get("shortwave_radiation_sum"), idx)

        # Skip all-null days (e.g., trailing ERA5 archive lag nulls) so they never
        # overwrite valid recent Forecast past_days records or create false gaps.
        if (
            temp_c is None
            and tmin_c is None
            and tmax_c is None
            and rh_pct is None
            and rh_min_pct is None
            and rh_max_pct is None
            and precip_mm is None
            and precip_prob_pct is None
            and u10_mean is None
            and u10_max is None
            and solar_rad_mj_m2 is None
        ):
            continue

        source_prefix = (
            "open-meteo-era5"
            if data_kind == WeatherDataKind.REANALYSIS
            else "open-meteo-forecast"
        )

        rows.append(
            ParsedWeatherRow(
                provider="open_meteo",
                data_kind=data_kind,
                granularity=WeatherGranularity.DAILY,
                observed_at=observed_at,
                local_date=local_d,
                timezone_name=timezone_name,
                elevation_m=elevation_m,
                temp_c=temp_c,
                tmin_c=tmin_c,
                tmax_c=tmax_c,
                rh_pct=rh_pct,
                rh_min_pct=rh_min_pct,
                rh_max_pct=rh_max_pct,
                precip_mm=precip_mm,
                precip_prob_pct=precip_prob_pct,
                wind_10m_ms=u10_mean,
                wind_gust_10m_ms=u10_max,
                wind_2m_ms=u2_ms,
                solar_rad_mj_m2=solar_rad_mj_m2,
                source_identifier=f"{source_prefix}:{lat:+.3f},{lon:+.3f}",
                retrieved_at=retrieved_at,
                is_stale_cache=is_stale_cache,
            )
        )

    return rows, elevation_m


def _parse_open_meteo_hourly(
    payload: dict[str, Any],
    *,
    lat: float,
    lon: float,
    timezone_name: str,
    retrieved_at: datetime,
    is_stale_cache: bool,
    now_utc: datetime,
    source_timezone: str | None = None,
) -> list[ParsedWeatherRow]:
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict):
        return []

    raw_elev = payload.get("elevation")
    elevation_m = float(raw_elev) if isinstance(raw_elev, (int, float)) else None
    tz = _safe_zoneinfo(timezone_name)
    payload_tz = str(payload.get("timezone") or "").strip().upper()
    is_utc_source = (
        (source_timezone is not None and source_timezone.strip().upper() in ("UTC", "GMT", "ETC/UTC", "ETC/GMT"))
        or payload_tz in ("GMT", "UTC", "ETC/UTC", "ETC/GMT")
        or payload.get("utc_offset_seconds") == 0
    )

    times = hourly.get("time") or []
    if not isinstance(times, list):
        return []

    window_start = now_utc - timedelta(hours=48)
    window_end = now_utc + timedelta(hours=72)
    rows: list[ParsedWeatherRow] = []
    seen_naive_wall: set[datetime] = set()

    for idx, raw_ts in enumerate(times):
        try:
            naive_or_aware = datetime.fromisoformat(str(raw_ts))
        except ValueError:
            continue

        if naive_or_aware.tzinfo is not None:
            observed_at = naive_or_aware.astimezone(UTC)
            local_dt = observed_at.astimezone(tz)
        elif is_utc_source:
            observed_at = naive_or_aware.replace(tzinfo=UTC)
            local_dt = observed_at.astimezone(tz)
        else:
            # Local wall-clock timestamp: disambiguate DST fall-back fold and skip non-existent gap.
            fold_val = 1 if naive_or_aware in seen_naive_wall else 0
            seen_naive_wall.add(naive_or_aware)
            candidate_local = naive_or_aware.replace(tzinfo=tz, fold=fold_val)
            roundtrip = candidate_local.astimezone(UTC).astimezone(tz).replace(tzinfo=None)
            if roundtrip != naive_or_aware:
                continue
            observed_at = candidate_local.astimezone(UTC)
            local_dt = observed_at.astimezone(tz)

        if observed_at < window_start or observed_at > window_end:
            continue

        u10 = _val_at(hourly.get("wind_speed_10m"), idx)
        u2_ms = round(wind_10m_to_2m(u10), 4) if u10 is not None and u10 >= 0.0 else None
        sw_w_m2 = _val_at(hourly.get("shortwave_radiation"), idx)
        sw_mj_m2_hr = (
            round(sw_w_m2 * 0.0036, 4) if sw_w_m2 is not None and sw_w_m2 >= 0.0 else None
        )

        rows.append(
            ParsedWeatherRow(
                provider="open_meteo",
                data_kind=WeatherDataKind.FORECAST,
                granularity=WeatherGranularity.HOURLY,
                observed_at=observed_at,
                local_date=local_dt.date(),
                timezone_name=timezone_name,
                elevation_m=elevation_m,
                temp_c=_val_at(hourly.get("temperature_2m"), idx),
                tmin_c=None,
                tmax_c=None,
                rh_pct=_val_at(hourly.get("relative_humidity_2m"), idx),
                rh_min_pct=None,
                rh_max_pct=None,
                precip_mm=_val_at(hourly.get("precipitation"), idx),
                precip_prob_pct=_val_at(hourly.get("precipitation_probability"), idx),
                wind_10m_ms=u10,
                wind_gust_10m_ms=_val_at(hourly.get("wind_gusts_10m"), idx),
                wind_2m_ms=u2_ms,
                solar_rad_mj_m2=sw_mj_m2_hr,
                source_identifier=f"open-meteo-forecast:{lat:+.3f},{lon:+.3f}",
                retrieved_at=retrieved_at,
                is_stale_cache=is_stale_cache,
            )
        )

    return rows


class OpenMeteoConnector:
    """Open-Meteo Forecast & Historical Archive client backed by BaseProviderClient."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        client: BaseProviderClient | None = None,
        now_fn: Any | None = None,
    ) -> None:
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._owns_client = client is None
        self._client = client or BaseProviderClient(
            policy=get_provider_policy("open_meteo"),
            transport=transport,
            now_fn=self._now_fn,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> OpenMeteoConnector:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def fetch_forecast(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        lat: float,
        lon: float,
        timezone_name: str,
        force_refresh: bool = False,
    ) -> OpenMeteoFetchBundle:
        """Fetch past 7 days + 7-day daily (farm TZ) and hourly (GMT/UTC) forecast via Open-Meteo."""
        now_utc = self._now_fn()
        tz = _safe_zoneinfo(timezone_name)
        today_local = now_utc.astimezone(tz).date()
        start_d = today_local - timedelta(days=7)
        end_d = today_local + timedelta(days=7)

        is_utc_zone = timezone_name.strip().upper() in ("UTC", "GMT", "ETC/UTC", "ETC/GMT")

        daily_cache_key = weather_cache_key(
            "open_meteo",
            lat,
            lon,
            start_d,
            end_d,
            kind="forecast",
        )
        daily_params: dict[str, Any] = {
            "latitude": round(lat, 5),
            "longitude": round(lon, 5),
            "timezone": timezone_name,
            "wind_speed_unit": "ms",
            "precipitation_unit": "mm",
            "past_days": 7,
            "forecast_days": 7,
            "daily": _DAILY_VARIABLES,
        }
        if is_utc_zone:
            daily_params["hourly"] = _HOURLY_VARIABLES

        daily_res = self._client.fetch_json(
            db_target,
            cache_key=daily_cache_key,
            method="GET",
            url=OPEN_METEO_FORECAST_URL,
            params=daily_params,
            force_refresh=force_refresh,
        )

        daily_rows, elev = _parse_open_meteo_daily(
            daily_res.data,
            lat=lat,
            lon=lon,
            timezone_name=timezone_name,
            retrieved_at=daily_res.fetched_at,
            is_stale_cache=daily_res.is_stale,
            today_local=today_local,
        )

        if is_utc_zone:
            hourly_rows = _parse_open_meteo_hourly(
                daily_res.data,
                lat=lat,
                lon=lon,
                timezone_name=timezone_name,
                retrieved_at=daily_res.fetched_at,
                is_stale_cache=daily_res.is_stale,
                now_utc=now_utc,
                source_timezone="UTC",
            )
            hourly_stale = False
        else:
            hourly_cache_key = weather_cache_key(
                "open_meteo",
                lat,
                lon,
                start_d,
                end_d,
                kind="forecast_hourly",
            )
            hourly_res = self._client.fetch_json(
                db_target,
                cache_key=hourly_cache_key,
                method="GET",
                url=OPEN_METEO_FORECAST_URL,
                params={
                    "latitude": round(lat, 5),
                    "longitude": round(lon, 5),
                    "timezone": "GMT",
                    "wind_speed_unit": "ms",
                    "precipitation_unit": "mm",
                    "past_days": 2,
                    "forecast_days": 4,
                    "hourly": _HOURLY_VARIABLES,
                },
                force_refresh=force_refresh,
            )
            hourly_rows = _parse_open_meteo_hourly(
                hourly_res.data,
                lat=lat,
                lon=lon,
                timezone_name=timezone_name,
                retrieved_at=hourly_res.fetched_at,
                is_stale_cache=hourly_res.is_stale,
                now_utc=now_utc,
                source_timezone="UTC",
            )
            hourly_stale = hourly_res.is_stale

        return OpenMeteoFetchBundle(
            daily_rows=daily_rows,
            hourly_rows=hourly_rows,
            elevation_m=elev,
            is_stale_cache=daily_res.is_stale or hourly_stale,
        )

    def fetch_historical_archive(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        lat: float,
        lon: float,
        timezone_name: str,
        start_date: date,
        end_date: date,
        force_refresh: bool = False,
    ) -> OpenMeteoFetchBundle:
        """Fetch historical ERA5 reanalysis daily data with 30-day cache TTL."""
        now_utc = self._now_fn()
        tz = _safe_zoneinfo(timezone_name)
        today_local = now_utc.astimezone(tz).date()

        cache_key = weather_cache_key(
            "open_meteo",
            lat,
            lon,
            start_date,
            end_date,
            kind="reanalysis",
        )
        res = self._client.fetch_json(
            db_target,
            cache_key=cache_key,
            method="GET",
            url=OPEN_METEO_ARCHIVE_URL,
            params={
                "latitude": round(lat, 5),
                "longitude": round(lon, 5),
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "timezone": timezone_name,
                "wind_speed_unit": "ms",
                "precipitation_unit": "mm",
                "daily": (
                    "temperature_2m_max,temperature_2m_min,temperature_2m_mean,"
                    "relative_humidity_2m_mean,relative_humidity_2m_max,relative_humidity_2m_min,"
                    "precipitation_sum,wind_speed_10m_max,wind_speed_10m_mean,shortwave_radiation_sum"
                ),
            },
            ttl_seconds=REANALYSIS_ARCHIVE_TTL_SECONDS,
            force_refresh=force_refresh,
        )

        daily_rows, elev = _parse_open_meteo_daily(
            res.data,
            lat=lat,
            lon=lon,
            timezone_name=timezone_name,
            retrieved_at=res.fetched_at,
            is_stale_cache=res.is_stale,
            today_local=today_local,
            force_data_kind=WeatherDataKind.REANALYSIS,
        )
        return OpenMeteoFetchBundle(
            daily_rows=daily_rows,
            hourly_rows=[],
            elevation_m=elev,
            is_stale_cache=res.is_stale,
        )
