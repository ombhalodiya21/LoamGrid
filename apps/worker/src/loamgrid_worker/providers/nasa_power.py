# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.models.weather import WeatherDataKind, WeatherGranularity
from loamgrid_core.providers.base_client import BaseProviderClient
from loamgrid_core.providers.cache_keys import weather_cache_key
from loamgrid_core.providers.policies import get_provider_policy
from loamgrid_worker.providers.open_meteo import ParsedWeatherRow

NASA_POWER_DAILY_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
NASA_POWER_PARAMETERS = "T2M_MIN,T2M_MAX,RH2M,WS2M,ALLSKY_SFC_SW_DWN,PRECTOTCORR"
NASA_SENTINEL_CUTOFF = -990.0


@dataclass(frozen=True, slots=True)
class NasaPowerFetchBundle:
    """Parsed NASA POWER historical reanalysis records and provenance flags."""

    daily_rows: list[ParsedWeatherRow]
    elevation_m: float | None
    is_stale_cache: bool


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def sanitize_nasa_value(raw: object) -> float | None:
    """Convert NASA POWER sentinel missing values (<= -990.0) or non-finite values to None."""
    if raw is None:
        return None
    try:
        val = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val <= NASA_SENTINEL_CUTOFF:
        return None
    return val


def _parse_nasa_power_daily(
    payload: dict[str, Any],
    *,
    lat: float,
    lon: float,
    timezone_name: str,
    retrieved_at: datetime,
    is_stale_cache: bool,
) -> tuple[list[ParsedWeatherRow], float | None]:
    properties = payload.get("properties")
    if not isinstance(properties, dict):
        return [], None
    parameter_block = properties.get("parameter")
    if not isinstance(parameter_block, dict):
        return [], None

    elevation_m: float | None = None
    geometry = payload.get("geometry")
    if isinstance(geometry, dict):
        coords = geometry.get("coordinates")
        if isinstance(coords, list) and len(coords) >= 3:
            elevation_m = sanitize_nasa_value(coords[2])

    tmin_map = parameter_block.get("T2M_MIN") or {}
    tmax_map = parameter_block.get("T2M_MAX") or {}
    rh_map = parameter_block.get("RH2M") or {}
    ws2m_map = parameter_block.get("WS2M") or {}
    rad_map = parameter_block.get("ALLSKY_SFC_SW_DWN") or {}
    precip_map = parameter_block.get("PRECTOTCORR") or {}

    all_date_keys = sorted(
        {
            *tmin_map.keys(),
            *tmax_map.keys(),
            *rh_map.keys(),
            *ws2m_map.keys(),
            *rad_map.keys(),
            *precip_map.keys(),
        }
    )

    tz = _safe_zoneinfo(timezone_name)
    rows: list[ParsedWeatherRow] = []

    for raw_key in all_date_keys:
        key_str = str(raw_key).strip()
        if len(key_str) != 8 or not key_str.isdigit():
            continue
        try:
            local_d = date(int(key_str[:4]), int(key_str[4:6]), int(key_str[6:8]))
        except ValueError:
            continue

        tmin_c = sanitize_nasa_value(tmin_map.get(key_str))
        tmax_c = sanitize_nasa_value(tmax_map.get(key_str))
        temp_c = (
            round((tmin_c + tmax_c) / 2.0, 3)
            if tmin_c is not None and tmax_c is not None
            else None
        )
        rh_pct = sanitize_nasa_value(rh_map.get(key_str))
        wind_2m_ms = sanitize_nasa_value(ws2m_map.get(key_str))
        solar_rad_mj_m2 = sanitize_nasa_value(rad_map.get(key_str))
        precip_mm = sanitize_nasa_value(precip_map.get(key_str))

        observed_at = datetime.combine(local_d, time(0, 0), tzinfo=tz).astimezone(UTC)

        rows.append(
            ParsedWeatherRow(
                provider="nasa_power",
                data_kind=WeatherDataKind.REANALYSIS,
                granularity=WeatherGranularity.DAILY,
                observed_at=observed_at,
                local_date=local_d,
                timezone_name=timezone_name,
                elevation_m=elevation_m,
                temp_c=temp_c,
                tmin_c=tmin_c,
                tmax_c=tmax_c,
                rh_pct=rh_pct,
                rh_min_pct=None,
                rh_max_pct=None,
                precip_mm=precip_mm,
                precip_prob_pct=None,
                wind_10m_ms=None,
                wind_gust_10m_ms=None,
                wind_2m_ms=wind_2m_ms,
                solar_rad_mj_m2=solar_rad_mj_m2,
                source_identifier=f"nasa-power-ag:{lat:+.3f},{lon:+.3f}",
                retrieved_at=retrieved_at,
                is_stale_cache=is_stale_cache,
            )
        )

    return rows, elevation_m


class NasaPowerConnector:
    """NASA POWER daily agroclimatology fallback connector built on BaseProviderClient."""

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
            policy=get_provider_policy("nasa_power"),
            transport=transport,
            now_fn=self._now_fn,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> NasaPowerConnector:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def fetch_historical_daily(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        lat: float,
        lon: float,
        timezone_name: str,
        start_date: date,
        end_date: date,
        force_refresh: bool = False,
    ) -> NasaPowerFetchBundle:
        """Fetch historical daily reanalysis from NASA POWER with -999 sentinel sanitization."""
        cache_key = weather_cache_key(
            "nasa_power",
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
            url=NASA_POWER_DAILY_URL,
            params={
                "community": "AG",
                "parameters": NASA_POWER_PARAMETERS,
                "latitude": round(lat, 4),
                "longitude": round(lon, 4),
                "start": start_date.strftime("%Y%m%d"),
                "end": end_date.strftime("%Y%m%d"),
                "format": "JSON",
                "time-standard": "UTC",
            },
            force_refresh=force_refresh,
        )

        daily_rows, elev = _parse_nasa_power_daily(
            res.data,
            lat=lat,
            lon=lon,
            timezone_name=timezone_name,
            retrieved_at=res.fetched_at,
            is_stale_cache=res.is_stale,
        )
        return NasaPowerFetchBundle(
            daily_rows=daily_rows,
            elevation_m=elev,
            is_stale_cache=res.is_stale,
        )
