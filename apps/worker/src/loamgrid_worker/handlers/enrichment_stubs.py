# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
import struct
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from geoalchemy2 import WKBElement
from sqlalchemy import select

from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel, Season, SeasonStatus
from loamgrid_core.providers.cache_keys import (
    soilgrids_cache_key,
    stac_discovery_cache_key,
    weather_cache_key,
)
from loamgrid_core.providers.cache_service import ProviderCacheService
from loamgrid_core.providers.circuit_breaker import PostgresCircuitBreaker
from loamgrid_core.providers.policies import get_provider_policy

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

_WKT_POINT_RE = re.compile(
    r"^\s*(?:SRID=\d+;)?\s*POINT\s*\(\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s+"
    r"([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*\)\s*$",
    re.IGNORECASE,
)

_SOILGRIDS_PROPERTIES = ("phh2o", "soc", "clay", "sand", "silt", "nitrogen", "cec", "bdod")
_SOILGRIDS_DEPTHS = ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm")


def _decode_wkb_point_and_bbox(raw: bytes) -> tuple[list[float], list[float]] | None:
    if len(raw) < 5:
        return None
    endian = "<" if raw[0] == 1 else ">"
    (raw_type,) = struct.unpack_from(f"{endian}I", raw, 1)
    has_srid = bool(raw_type & 0x20000000)
    geom_type = raw_type & 0xFF
    offset = 9 if has_srid else 5

    if geom_type == 1 and len(raw) >= offset + 16:
        lon, lat = struct.unpack_from(f"{endian}dd", raw, offset)
        return [float(lon), float(lat)], [float(lon), float(lat), float(lon), float(lat)]

    if geom_type == 3 and len(raw) >= offset + 4:
        (num_rings,) = struct.unpack_from(f"{endian}I", raw, offset)
        offset += 4
        xs: list[float] = []
        ys: list[float] = []
        for _ in range(num_rings):
            (num_pts,) = struct.unpack_from(f"{endian}I", raw, offset)
            offset += 4
            for _ in range(num_pts):
                lon, lat = struct.unpack_from(f"{endian}dd", raw, offset)
                offset += 16
                xs.append(float(lon))
                ys.append(float(lat))
        if xs and ys:
            return [xs[0], ys[0]], [min(xs), min(ys), max(xs), max(ys)]
    return None


def _extract_lon_lat(geom: object) -> tuple[float, float]:
    raw: object = geom.data if isinstance(geom, WKBElement) else geom
    if isinstance(raw, (bytes, bytearray, memoryview)):
        decoded = _decode_wkb_point_and_bbox(bytes(raw))
        if decoded is not None:
            return decoded[0][0], decoded[0][1]
    if isinstance(raw, str):
        m = _WKT_POINT_RE.match(raw)
        if m:
            return float(m.group(1)), float(m.group(2))
    raise ValueError("Unable to decode parcel centroid coordinates.")


def _extract_bbox(geom: object, fallback_lon: float, fallback_lat: float) -> list[float]:
    raw: object = geom.data if isinstance(geom, WKBElement) else geom
    if isinstance(raw, (bytes, bytearray, memoryview)):
        decoded = _decode_wkb_point_and_bbox(bytes(raw))
        if decoded is not None:
            return decoded[1]
    if isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned.upper().startswith("SRID="):
            _, _, cleaned = cleaned.partition(";")
            cleaned = cleaned.strip()
        if cleaned.upper().startswith("POLYGON"):
            inner = cleaned[cleaned.find("((") + 2 : cleaned.rfind("))")]
            outer_ring = inner.split("),(")[0]
            xs: list[float] = []
            ys: list[float] = []
            for pair in outer_ring.split(","):
                parts = pair.strip().split()
                if len(parts) >= 2:
                    xs.append(float(parts[0]))
                    ys.append(float(parts[1]))
            if xs and ys:
                return [min(xs), min(ys), max(xs), max(ys)]
    return [fallback_lon, fallback_lat, fallback_lon, fallback_lat]


def _run_enrichment_orchestration(
    job: Job,
    ctx: WorkerContext,
    *,
    provider: str,
    next_engine_phase: str,
) -> dict[str, Any]:
    from loamgrid_worker.runner import PermanentJobError

    if ctx.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for enrichment handlers.")

    raw_parcel_id = job.resource_id or job.payload.get("parcel_id")
    if raw_parcel_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="Enrichment job payload is missing parcel_id.",
        )

    parcel_uuid = (
        raw_parcel_id if isinstance(raw_parcel_id, uuid.UUID) else uuid.UUID(str(raw_parcel_id))
    )

    ctx.update_progress(job.id, progress_pct=25, stage_label="validating_parcel")

    with ctx.session_factory() as session:
        parcel = session.get(Parcel, parcel_uuid)
        if parcel is None or parcel.archived_at is not None:
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Parcel {parcel_uuid} is archived or no longer exists.",
            )

        lon, lat = _extract_lon_lat(parcel.centroid)
        bbox = _extract_bbox(parcel.boundary, lon, lat)
        area_ha = float(parcel.area_ha)

        has_active_season = (
            session.execute(
                select(Season.id)
                .where(
                    Season.parcel_id == parcel.id,
                    Season.archived_at.is_(None),
                    Season.status == SeasonStatus.ACTIVE,
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )

    now = datetime.now(UTC)
    today = now.date()
    if provider == "open_meteo":
        cache_key = weather_cache_key(
            provider,
            lat,
            lon,
            today,
            today + timedelta(days=7),
            "forecast_daily",
        )
    elif provider == "soilgrids":
        cache_key = soilgrids_cache_key(
            lat,
            lon,
            _SOILGRIDS_PROPERTIES,
            _SOILGRIDS_DEPTHS,
        )
    elif provider == "planetary_computer":
        cache_key = stac_discovery_cache_key(
            bbox,
            today - timedelta(days=30),
            today,
            "sentinel-2-l2a",
        )
    else:
        raise PermanentJobError(
            error_code="unsupported_provider",
            message=f"Unsupported enrichment provider {provider!r}.",
        )

    ctx.update_progress(job.id, progress_pct=55, stage_label="checking_cache")

    breaker = PostgresCircuitBreaker()
    cache_service = ProviderCacheService()
    policy = get_provider_policy(provider)

    with ctx.session_factory() as session:
        breaker.before_request(session, provider, policy=policy)
        cache_lookup = cache_service.get_cached(session, cache_key, allow_stale=False, now=now)

    ctx.update_progress(job.id, progress_pct=85, stage_label="orchestrating")

    return {
        "pipeline_phase": "phase_07_orchestration_ready",
        "provider": provider,
        "cache_key": cache_key,
        "parcel_bbox": bbox,
        "centroid": {"lon": lon, "lat": lat},
        "area_ha": area_ha,
        "cache_hit": bool(cache_lookup.hit),
        "has_active_season": has_active_season,
        "next_engine_phase": next_engine_phase,
        "checked_at_utc": now.isoformat().replace("+00:00", "Z"),
    }


def handle_enrichment_weather_sync(job: Job, ctx: WorkerContext) -> dict[str, Any]:
    """Validate parcel spatial context and prepare deterministic Open-Meteo sync handoff."""
    return _run_enrichment_orchestration(
        job,
        ctx,
        provider="open_meteo",
        next_engine_phase="phase_08",
    )


def handle_enrichment_soil_baseline(job: Job, ctx: WorkerContext) -> dict[str, Any]:
    """Validate parcel spatial context and prepare deterministic SoilGrids baseline handoff."""
    return _run_enrichment_orchestration(
        job,
        ctx,
        provider="soilgrids",
        next_engine_phase="phase_09",
    )


def handle_enrichment_satellite_discovery(job: Job, ctx: WorkerContext) -> dict[str, Any]:
    """Validate parcel bbox and prepare deterministic Planetary Computer STAC handoff."""
    return _run_enrichment_orchestration(
        job,
        ctx,
        provider="planetary_computer",
        next_engine_phase="phase_10",
    )
