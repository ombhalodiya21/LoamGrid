# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import logging
import math
import uuid
from datetime import UTC, datetime, time
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import (
    RasterAsset,
    RasterAssetKind,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.zones import ManagementZone, ZoneMap, ZoneMapStatus
from loamgrid_core.zones.validation import (
    ZONE_METHOD_VERSION,
    canonical_index_codes,
    default_zone_label,
    default_zone_palette,
    resolve_composite_resolution,
)
from loamgrid_worker.raster.zoning import (
    InsufficientVarianceError,
    SceneCogInput,
    cluster_and_vectorize_zones,
)

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

logger = logging.getLogger(__name__)

MAX_CLUSTERING_SCENES = 15
_WGS84_AUTHALIC_RADIUS_M = 6_371_007.181


def _spherical_ring_area_m2(ring: list[list[float]]) -> float:
    if len(ring) < 4:
        return 0.0
    total = 0.0
    n = len(ring) - 1
    for i in range(n):
        lon1, lat1 = math.radians(ring[i][0]), math.radians(ring[i][1])
        lon2, lat2 = math.radians(ring[(i + 1) % n][0]), math.radians(ring[(i + 1) % n][1])
        total += (lon2 - lon1) * (2.0 + math.sin(lat1) + math.sin(lat2))
    return abs(total) * (_WGS84_AUTHALIC_RADIUS_M**2) / 2.0


def _multipolygon_area_ha_sqlite(geojson: dict[str, Any]) -> float:
    total_m2 = 0.0
    for poly in geojson.get("coordinates", []):
        if not poly:
            continue
        outer = _spherical_ring_area_m2(poly[0])
        holes = sum(_spherical_ring_area_m2(h) for h in poly[1:])
        total_m2 += max(0.0, outer - holes)
    return total_m2 / 10_000.0


def _multipolygon_to_ewkt(geojson: dict[str, Any]) -> str:
    poly_strs: list[str] = []
    for poly in geojson.get("coordinates", []):
        ring_strs = [
            "(" + ", ".join(f"{float(pt[0])} {float(pt[1])}" for pt in ring) + ")"
            for ring in poly
        ]
        poly_strs.append(f"({', '.join(ring_strs)})")
    return f"SRID=4326;MULTIPOLYGON({', '.join(poly_strs)})"


def _clip_and_measure_zone(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    zone_geojson: dict[str, Any],
) -> tuple[str, float] | None:
    """Clip vectorized zone MultiPolygon strictly inside parcel.boundary and measure geodesic ha."""
    is_pg = session.bind is not None and session.bind.dialect.name == "postgresql"
    if not is_pg:
        area_ha = _multipolygon_area_ha_sqlite(zone_geojson)
        if area_ha <= 0.0:
            return None
        return _multipolygon_to_ewkt(zone_geojson), round(area_ha, 6)

    serialized = json.dumps(zone_geojson, separators=(",", ":"))
    row = (
        session.execute(
            text(
                """
                WITH clipped AS (
                    SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(
                        ST_Intersection(
                            ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326),
                            p.boundary
                        )
                    ), 3)) AS geom
                    FROM parcels p
                    WHERE p.id = :parcel_id
                )
                SELECT
                    geom IS NULL OR ST_IsEmpty(geom) AS is_empty,
                    ST_Area(geom::geography) / 10000.0 AS area_ha,
                    ST_AsEWKT(geom) AS ewkt
                FROM clipped
                """
            ),
            {"geojson": serialized, "parcel_id": parcel_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None or bool(row["is_empty"]):
        return None
    area_ha = float(row["area_ha"] or 0.0)
    if area_ha <= 0.0:
        return None
    return str(row["ewkt"]), round(area_ha, 6)


def handle_zones_generate_map(
    job: Job,
    ctx: WorkerContext,
) -> dict[str, Any]:
    """Generate clustered management zones from multi-date Sentinel-2 COGs."""
    from loamgrid_worker.runner import PermanentJobError

    if ctx.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for zone generation.")

    raw_zone_map_id = job.payload.get("zone_map_id") or job.resource_id
    if raw_zone_map_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="zones.generate_map payload is missing zone_map_id.",
        )

    zone_map_id = (
        raw_zone_map_id
        if isinstance(raw_zone_map_id, uuid.UUID)
        else uuid.UUID(str(raw_zone_map_id))
    )

    ctx.update_progress(job.id, progress_pct=15, stage_label="loading_zone_map")

    with ctx.session_factory() as session:
        zone_map = session.get(ZoneMap, zone_map_id)
        if zone_map is None:
            raise PermanentJobError(
                error_code="zone_map_not_found",
                message=f"ZoneMap {zone_map_id} no longer exists.",
            )
        parcel = session.get(Parcel, zone_map.parcel_id)
        if (
            zone_map.archived_at is not None
            or parcel is None
            or parcel.archived_at is not None
        ):
            logger.info(
                "Skipping zones.generate_map for archived ZoneMap %s / Parcel %s",
                zone_map_id,
                zone_map.parcel_id,
            )
            return {
                "zone_map_id": str(zone_map_id),
                "status": "archived",
                "actual_zone_count": 0,
            }

        zone_map.status = ZoneMapStatus.RUNNING
        zone_map.updated_at = datetime.now(UTC)
        session.commit()

        parcel_id = parcel.id
        farm_id = parcel.farm_id
        index_codes = canonical_index_codes(zone_map.index_codes_json)
        target_zone_count = int(zone_map.target_zone_count)
        min_scenes_required = int(zone_map.min_scenes_required)
        min_valid_pixel_fraction = float(zone_map.min_valid_pixel_fraction)
        despeckle_passes = int(zone_map.despeckle_passes)
        min_zone_pixels = int(zone_map.min_zone_pixels)
        start_dt = datetime.combine(zone_map.start_date, time.min, tzinfo=UTC)
        end_dt = datetime.combine(zone_map.end_date, time.max, tzinfo=UTC)

        candidate_scenes = list(
            session.execute(
                select(SatelliteScene)
                .where(
                    SatelliteScene.parcel_id == parcel_id,
                    SatelliteScene.status == SatelliteSceneStatus.READY,
                    SatelliteScene.valid_pixel_fraction >= min_valid_pixel_fraction,
                    SatelliteScene.acquired_at >= start_dt,
                    SatelliteScene.acquired_at <= end_dt,
                )
                .order_by(SatelliteScene.acquired_at.desc(), SatelliteScene.id.asc())
                .limit(MAX_CLUSTERING_SCENES)
            )
            .scalars()
            .all()
        )

        scene_ids = [s.id for s in candidate_scenes]
        requested_enums = [SpectralIndexCode(code) for code in index_codes]
        assets_by_scene: dict[uuid.UUID, dict[str, str]] = {}
        if scene_ids:
            cog_rows = list(
                session.execute(
                    select(RasterAsset).where(
                        RasterAsset.scene_id.in_(scene_ids),
                        RasterAsset.asset_kind == RasterAssetKind.COG_FLOAT32,
                        RasterAsset.index_code.in_(requested_enums),
                    )
                )
                .scalars()
                .all()
            )
            for asset in cog_rows:
                assets_by_scene.setdefault(asset.scene_id, {})[
                    asset.index_code.value
                ] = asset.object_key

        qualifying_scenes: list[tuple[SatelliteScene, dict[str, str]]] = []
        for scene in candidate_scenes:
            key_map = assets_by_scene.get(scene.id, {})
            if all(code in key_map for code in index_codes):
                qualifying_scenes.append((scene, key_map))

        if len(qualifying_scenes) < min_scenes_required:
            now_utc = datetime.now(UTC)
            native_res_m, resampling_method = resolve_composite_resolution(index_codes)
            found_count = len(qualifying_scenes)
            reason = (
                f"Found {found_count} cloud-free Sentinel-2 passes with "
                f">= {int(round(min_valid_pixel_fraction * 100))}% valid pixels in the "
                f"selected date window; at least {min_scenes_required} passes are required "
                "for stable management zones."
            )
            zone_map.status = ZoneMapStatus.INSUFFICIENT_INPUTS
            zone_map.actual_zone_count = 0
            zone_map.source_scene_count = found_count
            zone_map.source_scene_ids_json = [
                {
                    "scene_id": str(s.id),
                    "stac_item_id": s.stac_item_id,
                    "acquired_at": s.acquired_at.isoformat(),
                    "valid_pixel_fraction": float(s.valid_pixel_fraction),
                }
                for s, _ in qualifying_scenes
            ]
            zone_map.effective_native_resolution_m = native_res_m
            zone_map.resampling_method = resampling_method
            zone_map.status_reason = reason[:280]
            zone_map.completed_at = now_utc
            zone_map.updated_at = now_utc
            session.commit()
            return {
                "zone_map_id": str(zone_map_id),
                "status": ZoneMapStatus.INSUFFICIENT_INPUTS.value,
                "source_scene_count": found_count,
                "actual_zone_count": 0,
                "status_reason": reason,
            }

    ctx.update_progress(job.id, progress_pct=40, stage_label="downloading_cogs")
    scene_inputs: list[SceneCogInput] = []
    source_scene_meta: list[dict[str, Any]] = []
    for scene, key_map in qualifying_scenes:
        cog_bytes_by_index: dict[str, bytes] = {}
        for code in index_codes:
            cog_bytes_by_index[code] = ctx.storage_adapter.get_bytes(key_map[code])
        scene_inputs.append(
            SceneCogInput(
                scene_id=str(scene.id),
                stac_item_id=scene.stac_item_id,
                acquired_at=scene.acquired_at,
                cogs_by_index=cog_bytes_by_index,
            )
        )
        source_scene_meta.append(
            {
                "scene_id": str(scene.id),
                "stac_item_id": scene.stac_item_id,
                "acquired_at": scene.acquired_at.isoformat(),
                "valid_pixel_fraction": float(scene.valid_pixel_fraction),
            }
        )

    ctx.update_progress(job.id, progress_pct=65, stage_label="clustering_zones")
    try:
        composite, vectorized_zones = cluster_and_vectorize_zones(
            scene_inputs,
            index_codes=index_codes,
            target_zone_count=target_zone_count,
            despeckle_passes=despeckle_passes,
            min_zone_pixels=min_zone_pixels,
        )
    except InsufficientVarianceError as exc:
        now_utc = datetime.now(UTC)
        native_res_m, resampling_method = resolve_composite_resolution(index_codes)
        with ctx.session_factory() as session:
            zm = session.get(ZoneMap, zone_map_id)
            parcel_row = session.get(Parcel, parcel_id)
            if (
                zm is not None
                and zm.archived_at is None
                and parcel_row is not None
                and parcel_row.archived_at is None
            ):
                zm.status = ZoneMapStatus.INSUFFICIENT_INPUTS
                zm.actual_zone_count = 0
                zm.source_scene_count = len(qualifying_scenes)
                zm.source_scene_ids_json = source_scene_meta
                zm.effective_native_resolution_m = native_res_m
                zm.resampling_method = resampling_method
                zm.status_reason = str(exc)[:280]
                zm.completed_at = now_utc
                zm.updated_at = now_utc
                session.commit()
        return {
            "zone_map_id": str(zone_map_id),
            "status": ZoneMapStatus.INSUFFICIENT_INPUTS.value,
            "source_scene_count": len(qualifying_scenes),
            "actual_zone_count": 0,
            "status_reason": str(exc)[:280],
        }
    finally:
        del scene_inputs

    ctx.update_progress(job.id, progress_pct=85, stage_label="clipping_postgis")

    native_res_m, resampling_method = resolve_composite_resolution(index_codes)
    primary_index = index_codes[0]

    assumptions = [
        f"Temporal median composite across {len(qualifying_scenes)} SCL-masked Sentinel-2 passes.",
        "Pixels required valid unmasked observations in >= 50% of qualifying passes (min 2).",
        (
            f"Deterministic quantile-seeded Lloyd k-means ({ZONE_METHOD_VERSION}) with "
            f"{despeckle_passes}x 3x3 majority despeckling."
        ),
        "Polygons clipped strictly inside parcel boundary and measured geodetically on WGS84.",
        "Contains modified Copernicus Sentinel data [2026].",
    ]
    if native_res_m == 20:
        assumptions.append(
            "NDMI/NDRE inputs have 20 m native spatial resolution bilinearly resampled to 10 m; "
            "resampling does not add 10 m spatial detail."
        )

    with ctx.session_factory() as session:
        is_pg = session.bind is not None and session.bind.dialect.name == "postgresql"
        zm_stmt = select(ZoneMap).where(ZoneMap.id == zone_map_id)
        p_stmt = select(Parcel).where(Parcel.id == parcel_id)
        if is_pg:
            zm_stmt = zm_stmt.with_for_update()
            p_stmt = p_stmt.with_for_update()

        zone_map = session.execute(zm_stmt).scalar_one_or_none()
        parcel_row = session.execute(p_stmt).scalar_one_or_none()
        if (
            zone_map is None
            or zone_map.archived_at is not None
            or parcel_row is None
            or parcel_row.archived_at is not None
        ):
            session.rollback()
            logger.info(
                "Mid-run archive detected before persisting ManagementZones for ZoneMap %s",
                zone_map_id,
            )
            return {
                "zone_map_id": str(zone_map_id),
                "status": "archived",
                "actual_zone_count": 0,
            }

        clipped_records: list[tuple[Any, str, float]] = []
        for vz in vectorized_zones:
            clipped = _clip_and_measure_zone(
                session,
                parcel_id=parcel_id,
                zone_geojson=vz.geometry_geojson,
            )
            if clipped is None:
                continue
            ewkt, area_ha = clipped
            clipped_records.append((vz, ewkt, area_ha))

        if len(clipped_records) < 2:
            now_utc = datetime.now(UTC)
            zone_map.status = ZoneMapStatus.INSUFFICIENT_INPUTS
            zone_map.actual_zone_count = 0
            zone_map.effective_native_resolution_m = native_res_m
            zone_map.resampling_method = resampling_method
            zone_map.status_reason = (
                "Insufficient spectral variance across parcel to separate distinct management zones"
                if len(clipped_records) == 1
                else "No non-empty zone polygons remained after clipping inside parcel boundary."
            )
            zone_map.completed_at = now_utc
            zone_map.updated_at = now_utc
            session.commit()
            return {
                "zone_map_id": str(zone_map_id),
                "status": ZoneMapStatus.INSUFFICIENT_INPUTS.value,
                "actual_zone_count": 0,
            }

        total_area_ha = sum(item[2] for item in clipped_records)
        actual_k = len(clipped_records)
        palette = default_zone_palette(max(2, min(5, actual_k)))

        # Clear any prior rows on re-run cleanly
        session.execute(delete(ManagementZone).where(ManagementZone.zone_map_id == zone_map_id))
        session.flush()

        now_utc = datetime.now(UTC)
        running_pct = 0.0
        for idx, (vz, ewkt, area_ha) in enumerate(clipped_records, start=1):
            if idx == actual_k:
                area_pct = round(max(0.0, 100.0 - running_pct), 2)
            else:
                area_pct = round((area_ha / total_area_ha) * 100.0, 2) if total_area_ha > 0 else 0.0
                running_pct += area_pct

            session.add(
                ManagementZone(
                    zone_map_id=zone_map_id,
                    parcel_id=parcel_id,
                    farm_id=farm_id,
                    zone_rank=idx,
                    zone_code=f"Z{idx}",
                    label=default_zone_label(idx, actual_k, primary_index),
                    color_hex=palette[idx - 1],
                    geometry=ewkt,
                    area_ha=round(area_ha, 4),
                    area_pct=area_pct,
                    pixel_count=vz.pixel_count,
                    primary_index_mean=vz.primary_index_mean,
                    primary_index_std=vz.primary_index_std,
                    primary_index_p10=vz.primary_index_p10,
                    primary_index_p90=vz.primary_index_p90,
                    index_stats_json=vz.index_stats,
                    is_user_edited=False,
                    merged_from_codes_json=[],
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )

        zone_map.status = ZoneMapStatus.READY
        zone_map.actual_zone_count = actual_k
        zone_map.source_scene_ids_json = source_scene_meta
        zone_map.source_scene_count = len(qualifying_scenes)
        zone_map.effective_native_resolution_m = native_res_m
        zone_map.output_resolution_m = composite.output_resolution_m
        zone_map.resampling_method = resampling_method
        zone_map.valid_composite_pixel_fraction = composite.valid_composite_pixel_fraction
        zone_map.assumptions_json = assumptions
        zone_map.status_reason = None
        zone_map.completed_at = now_utc
        zone_map.updated_at = now_utc
        session.commit()

    return {
        "zone_map_id": str(zone_map_id),
        "status": ZoneMapStatus.READY.value,
        "actual_zone_count": actual_k,
        "source_scene_count": len(qualifying_scenes),
        "effective_native_resolution_m": native_res_m,
        "valid_composite_pixel_fraction": composite.valid_composite_pixel_fraction,
    }
