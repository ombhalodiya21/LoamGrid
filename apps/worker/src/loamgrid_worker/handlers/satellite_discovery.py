# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import struct
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx
from geoalchemy2 import WKBElement
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.models.farms import FarmQuota
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    RasterAssetKind,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.providers.errors import sanitize_provider_error
from loamgrid_worker.handlers.enrichment_stubs import _extract_bbox, _extract_lon_lat
from loamgrid_worker.providers.planetary_computer import (
    PlanetaryComputerProvider,
    StacSceneCandidate,
)
from loamgrid_worker.raster import (
    SCL_EXCLUDED_CLASSES,
    SCL_MASK_VERSION,
    EncodedRasterAsset,
    ProcessedSceneResult,
    encode_masked_cog_bytes,
    encode_overlay_webp_bytes,
    process_sentinel2_scene,
)

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

logger = logging.getLogger(__name__)


def _decode_wkb_polygon_geojson(raw: bytes) -> dict[str, Any] | None:
    if len(raw) < 5:
        return None
    endian = "<" if raw[0] == 1 else ">"
    (raw_type,) = struct.unpack_from(f"{endian}I", raw, 1)
    has_srid = bool(raw_type & 0x20000000)
    geom_type = raw_type & 0xFF
    offset = 9 if has_srid else 5

    if geom_type == 3 and len(raw) >= offset + 4:
        (num_rings,) = struct.unpack_from(f"{endian}I", raw, offset)
        offset += 4
        rings: list[list[list[float]]] = []
        for _ in range(num_rings):
            (num_pts,) = struct.unpack_from(f"{endian}I", raw, offset)
            offset += 4
            ring: list[list[float]] = []
            for _ in range(num_pts):
                lon, lat = struct.unpack_from(f"{endian}dd", raw, offset)
                offset += 16
                ring.append([float(lon), float(lat)])
            if ring:
                rings.append(ring)
        if rings:
            return {"type": "Polygon", "coordinates": rings}
    return None


def _extract_parcel_geojson(geom: object, bbox: list[float]) -> dict[str, Any]:
    raw: object = geom.data if isinstance(geom, WKBElement) else geom
    if isinstance(raw, (bytes, bytearray, memoryview)):
        decoded = _decode_wkb_polygon_geojson(bytes(raw))
        if decoded is not None:
            return decoded

    if isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned.upper().startswith("SRID="):
            _, _, cleaned = cleaned.partition(";")
            cleaned = cleaned.strip()
        if cleaned.upper().startswith("POLYGON"):
            inner = cleaned[cleaned.find("((") + 2 : cleaned.rfind("))")]
            rings: list[list[list[float]]] = []
            for ring_str in inner.split("),("):
                pts: list[list[float]] = []
                for pair in ring_str.split(","):
                    parts = pair.strip().split()
                    if len(parts) >= 2:
                        pts.append([float(parts[0]), float(parts[1])])
                if pts:
                    rings.append(pts)
            if rings:
                return {"type": "Polygon", "coordinates": rings}

    w, s, e, n = bbox
    return {
        "type": "Polygon",
        "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]],
    }


def _upsert_scene_and_outputs(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    farm_id: uuid.UUID,
    candidate: StacSceneCandidate,
    processed: ProcessedSceneResult,
    min_valid_fraction: float,
    retrieved_at: datetime,
    is_stale_cache: bool,
    encoded_assets: list[tuple[str, RasterAssetKind, str, EncodedRasterAsset]],
) -> uuid.UUID:
    dialect_name = session.bind.dialect.name if session.bind is not None else "postgresql"
    insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
    now_utc = datetime.now(UTC)

    scene_status = (
        SatelliteSceneStatus.READY
        if processed.status == "ready"
        else SatelliteSceneStatus.UNAVAILABLE_CLOUDY
    )

    existing_scene = session.execute(
        select(SatelliteScene).where(
            SatelliteScene.parcel_id == parcel_id,
            SatelliteScene.stac_item_id == candidate.stac_item_id,
        )
    ).scalar_one_or_none()

    if existing_scene is None:
        scene = SatelliteScene(
            id=uuid.uuid4(),
            parcel_id=parcel_id,
            farm_id=farm_id,
            provider="planetary_computer",
            collection=candidate.collection,
            stac_item_id=candidate.stac_item_id,
            acquired_at=candidate.acquired_at,
            processing_baseline=candidate.processing_baseline,
            stac_cloud_cover_pct=candidate.stac_cloud_cover_pct,
            scl_mask_version=processed.scl_mask_version,
            scl_excluded_classes=list(SCL_EXCLUDED_CLASSES),
            total_parcel_pixels=processed.scl_result.total_parcel_pixels,
            valid_parcel_pixels=processed.scl_result.valid_parcel_pixels,
            valid_pixel_fraction=processed.scl_result.valid_pixel_fraction,
            cloud_shadow_fraction=processed.scl_result.cloud_shadow_fraction,
            nodata_fraction=processed.scl_result.nodata_fraction,
            min_valid_fraction_threshold=min_valid_fraction,
            status=scene_status,
            unavailable_reason=processed.unavailable_reason,
            retrieved_at=retrieved_at,
            is_stale_cache=is_stale_cache,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(scene)
        session.flush()
    else:
        scene = existing_scene
        scene.processing_baseline = candidate.processing_baseline
        scene.stac_cloud_cover_pct = candidate.stac_cloud_cover_pct
        scene.scl_mask_version = processed.scl_mask_version
        scene.scl_excluded_classes = list(SCL_EXCLUDED_CLASSES)
        scene.total_parcel_pixels = processed.scl_result.total_parcel_pixels
        scene.valid_parcel_pixels = processed.scl_result.valid_parcel_pixels
        scene.valid_pixel_fraction = processed.scl_result.valid_pixel_fraction
        scene.cloud_shadow_fraction = processed.scl_result.cloud_shadow_fraction
        scene.nodata_fraction = processed.scl_result.nodata_fraction
        scene.min_valid_fraction_threshold = min_valid_fraction
        scene.status = scene_status
        scene.unavailable_reason = processed.unavailable_reason
        scene.retrieved_at = retrieved_at
        scene.is_stale_cache = is_stale_cache
        scene.updated_at = now_utc

    if processed.status != "ready":
        session.query(IndexSummary).filter(IndexSummary.scene_id == scene.id).delete()
        session.query(RasterAsset).filter(RasterAsset.scene_id == scene.id).delete()
        return scene.id

    summary_rows: list[dict[str, Any]] = []
    for code, summary in processed.indices.items():
        summary_rows.append(
            {
                "id": uuid.uuid4(),
                "scene_id": scene.id,
                "parcel_id": parcel_id,
                "farm_id": farm_id,
                "index_code": SpectralIndexCode(code),
                "native_resolution_m": summary.native_resolution_m,
                "resampling_method": summary.resampling_method,
                "method_version": summary.method_version,
                "valid_pixel_count": summary.valid_pixel_count,
                "valid_pixel_fraction": summary.valid_pixel_fraction,
                "mean_value": summary.mean_value,
                "median_value": summary.median_value,
                "std_value": summary.std_value,
                "min_value": summary.min_value,
                "max_value": summary.max_value,
                "p10_value": summary.p10_value,
                "p25_value": summary.p25_value,
                "p75_value": summary.p75_value,
                "p90_value": summary.p90_value,
                "created_at": now_utc,
                "updated_at": now_utc,
            }
        )

    if summary_rows:
        sum_stmt = insert_fn(IndexSummary).values(summary_rows)
        session.execute(
            sum_stmt.on_conflict_do_update(
                index_elements=["scene_id", "index_code"],
                set_={
                    "native_resolution_m": sum_stmt.excluded.native_resolution_m,
                    "resampling_method": sum_stmt.excluded.resampling_method,
                    "method_version": sum_stmt.excluded.method_version,
                    "valid_pixel_count": sum_stmt.excluded.valid_pixel_count,
                    "valid_pixel_fraction": sum_stmt.excluded.valid_pixel_fraction,
                    "mean_value": sum_stmt.excluded.mean_value,
                    "median_value": sum_stmt.excluded.median_value,
                    "std_value": sum_stmt.excluded.std_value,
                    "min_value": sum_stmt.excluded.min_value,
                    "max_value": sum_stmt.excluded.max_value,
                    "p10_value": sum_stmt.excluded.p10_value,
                    "p25_value": sum_stmt.excluded.p25_value,
                    "p75_value": sum_stmt.excluded.p75_value,
                    "p90_value": sum_stmt.excluded.p90_value,
                    "updated_at": now_utc,
                },
            )
        )

    asset_rows: list[dict[str, Any]] = []
    for index_code, asset_kind, object_key, encoded in encoded_assets:
        summary_spec = processed.indices[index_code]  # type: ignore[index]
        asset_rows.append(
            {
                "id": uuid.uuid4(),
                "scene_id": scene.id,
                "parcel_id": parcel_id,
                "farm_id": farm_id,
                "index_code": SpectralIndexCode(index_code),
                "asset_kind": asset_kind,
                "object_key": object_key,
                "mime_type": encoded.mime_type,
                "byte_size": encoded.byte_size,
                "sha256_checksum": encoded.sha256_checksum,
                "crs_epsg": encoded.crs_epsg,
                "native_resolution_m": summary_spec.native_resolution_m,
                "output_resolution_m": 10,
                "resampling_method": summary_spec.resampling_method,
                "bounds_wgs84": encoded.bounds_wgs84,
                "width_px": encoded.width_px,
                "height_px": encoded.height_px,
                "nodata_value": encoded.nodata_value,
                "color_ramp_version": encoded.color_ramp_version,
                "created_at": now_utc,
                "updated_at": now_utc,
            }
        )

    if asset_rows:
        asset_stmt = insert_fn(RasterAsset).values(asset_rows)
        session.execute(
            asset_stmt.on_conflict_do_update(
                index_elements=["scene_id", "index_code", "asset_kind"],
                set_={
                    "object_key": asset_stmt.excluded.object_key,
                    "mime_type": asset_stmt.excluded.mime_type,
                    "byte_size": asset_stmt.excluded.byte_size,
                    "sha256_checksum": asset_stmt.excluded.sha256_checksum,
                    "crs_epsg": asset_stmt.excluded.crs_epsg,
                    "native_resolution_m": asset_stmt.excluded.native_resolution_m,
                    "output_resolution_m": asset_stmt.excluded.output_resolution_m,
                    "resampling_method": asset_stmt.excluded.resampling_method,
                    "bounds_wgs84": asset_stmt.excluded.bounds_wgs84,
                    "width_px": asset_stmt.excluded.width_px,
                    "height_px": asset_stmt.excluded.height_px,
                    "nodata_value": asset_stmt.excluded.nodata_value,
                    "color_ramp_version": asset_stmt.excluded.color_ramp_version,
                    "updated_at": now_utc,
                },
            )
        )

    return scene.id


def _upsert_failed_scene(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    farm_id: uuid.UUID,
    candidate: StacSceneCandidate,
    min_valid_fraction: float,
    retrieved_at: datetime,
    is_stale_cache: bool,
    reason: str,
) -> None:
    now_utc = datetime.now(UTC)
    existing = session.execute(
        select(SatelliteScene).where(
            SatelliteScene.parcel_id == parcel_id,
            SatelliteScene.stac_item_id == candidate.stac_item_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            SatelliteScene(
                id=uuid.uuid4(),
                parcel_id=parcel_id,
                farm_id=farm_id,
                provider="planetary_computer",
                collection=candidate.collection,
                stac_item_id=candidate.stac_item_id,
                acquired_at=candidate.acquired_at,
                processing_baseline=candidate.processing_baseline,
                stac_cloud_cover_pct=candidate.stac_cloud_cover_pct,
                scl_mask_version=SCL_MASK_VERSION,
                scl_excluded_classes=list(SCL_EXCLUDED_CLASSES),
                total_parcel_pixels=0,
                valid_parcel_pixels=0,
                valid_pixel_fraction=0.0,
                cloud_shadow_fraction=0.0,
                nodata_fraction=0.0,
                min_valid_fraction_threshold=min_valid_fraction,
                status=SatelliteSceneStatus.FAILED,
                unavailable_reason=reason[:240],
                retrieved_at=retrieved_at,
                is_stale_cache=is_stale_cache,
                created_at=now_utc,
                updated_at=now_utc,
            )
        )
    else:
        existing.status = SatelliteSceneStatus.FAILED
        existing.unavailable_reason = reason[:240]
        existing.retrieved_at = retrieved_at
        existing.updated_at = now_utc


def handle_enrichment_satellite_discovery(
    job: Job,
    ctx: WorkerContext,
    *,
    stac_transport: httpx.BaseTransport | None = None,
    now_fn: Any | None = None,
) -> dict[str, Any]:
    """Discover Sentinel-2 L2A STAC scenes, apply SCL cloud masking, and upload COG/WebP assets."""
    from loamgrid_worker.runner import PermanentJobError

    if ctx.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for satellite discovery.")

    raw_parcel_id = job.resource_id or job.payload.get("parcel_id")
    if raw_parcel_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="Satellite discovery payload is missing parcel_id.",
        )

    parcel_uuid = (
        raw_parcel_id if isinstance(raw_parcel_id, uuid.UUID) else uuid.UUID(str(raw_parcel_id))
    )
    force_refresh = bool(job.payload.get("force_refresh", False))
    lookback_days = int(job.payload.get("lookback_days") or ctx.settings.SAT_LOOKBACK_DAYS)
    max_scenes = int(job.payload.get("max_scenes") or ctx.settings.SAT_MAX_SCENES_PER_SYNC)
    min_valid_fraction = float(ctx.settings.SAT_MIN_VALID_PIXEL_FRACTION)
    max_cloud_pct = float(ctx.settings.SAT_MAX_STAC_CLOUD_PCT)

    ctx.update_progress(job.id, progress_pct=15, stage_label="loading_parcel")

    with ctx.session_factory() as session:
        parcel = session.get(Parcel, parcel_uuid)
        if parcel is None or parcel.archived_at is not None:
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Parcel {parcel_uuid} is archived or no longer exists.",
            )
        farm_id = parcel.farm_id
        lon, lat = _extract_lon_lat(parcel.centroid)
        bbox = _extract_bbox(parcel.boundary, lon, lat)
        parcel_geojson = _extract_parcel_geojson(parcel.boundary, bbox)

        existing_ids = set(
            session.execute(
                select(SatelliteScene.stac_item_id).where(SatelliteScene.parcel_id == parcel_uuid)
            )
            .scalars()
            .all()
        )

        quota_row = session.execute(
            select(FarmQuota).where(FarmQuota.farm_id == farm_id)
        ).scalar_one_or_none()
        max_storage_mb = (
            float(quota_row.max_storage_mb)
            if quota_row is not None
            else float(ctx.settings.DEFAULT_MAX_STORAGE_MB)
        )
        max_storage_bytes = int(max_storage_mb * 1024 * 1024)
        current_farm_bytes = int(
            session.execute(
                select(func.coalesce(func.sum(RasterAsset.byte_size), 0)).where(
                    RasterAsset.farm_id == farm_id
                )
            ).scalar_one()
            or 0
        )

    clock = now_fn or (lambda: datetime.now(UTC))
    now_utc: datetime = clock()
    end_date = now_utc.date()
    start_date = end_date - timedelta(days=lookback_days)

    ctx.update_progress(job.id, progress_pct=30, stage_label="searching_stac")

    scenes_ready = 0
    scenes_unavailable_cloudy = 0
    scenes_failed = 0
    scenes_skipped_existing = 0
    bytes_uploaded = 0
    storage_quota_reached = False

    with PlanetaryComputerProvider(transport=stac_transport, now_fn=clock) as provider:
        search_bundle = provider.search_sentinel2_scenes(
            ctx.session_factory,
            parcel_bbox=bbox,
            start_date=start_date,
            end_date=end_date,
            max_cloud_pct=max_cloud_pct,
            max_items=max_scenes,
            force_refresh=force_refresh,
        )

        total_items = len(search_bundle.items)
        for idx, candidate in enumerate(search_bundle.items):
            if not force_refresh and candidate.stac_item_id in existing_ids:
                scenes_skipped_existing += 1
                continue

            progress = 35 + int(((idx + 1) / max(1, total_items)) * 55)
            ctx.update_progress(job.id, progress_pct=progress, stage_label="processing_scenes")

            try:
                signed = provider.sign_asset_hrefs(ctx.session_factory, candidate)
                processed = process_sentinel2_scene(
                    parcel_geojson,
                    signed.band_hrefs,
                    processing_baseline=candidate.processing_baseline,
                    band_raster_meta=signed.band_raster_meta,
                    min_valid_fraction=min_valid_fraction,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Failed processing Sentinel-2 scene %s for parcel %s: %s",
                    candidate.stac_item_id,
                    parcel_uuid,
                    type(exc).__name__,
                )
                scenes_failed += 1
                with ctx.session_factory() as session:
                    _upsert_failed_scene(
                        session,
                        parcel_id=parcel_uuid,
                        farm_id=farm_id,
                        candidate=candidate,
                        min_valid_fraction=min_valid_fraction,
                        retrieved_at=search_bundle.retrieved_at,
                        is_stale_cache=search_bundle.is_stale_cache,
                        reason=sanitize_provider_error(exc, max_len=220),
                    )
                    session.commit()
                continue

            if processed.status == "unavailable_cloudy":
                with ctx.session_factory() as session:
                    _upsert_scene_and_outputs(
                        session,
                        parcel_id=parcel_uuid,
                        farm_id=farm_id,
                        candidate=candidate,
                        processed=processed,
                        min_valid_fraction=min_valid_fraction,
                        retrieved_at=search_bundle.retrieved_at,
                        is_stale_cache=search_bundle.is_stale_cache,
                        encoded_assets=[],
                    )
                    session.commit()
                scenes_unavailable_cloudy += 1
                continue

            assert processed.transform is not None and processed.crs is not None
            encoded_assets: list[tuple[str, RasterAssetKind, str, EncodedRasterAsset]] = []
            for code, summary in processed.indices.items():
                cog_key = f"satellite/{farm_id}/{parcel_uuid}/{candidate.stac_item_id}/{code}.tif"
                cog_asset = encode_masked_cog_bytes(
                    summary.array,
                    transform=processed.transform,
                    crs=processed.crs,
                    index_code=code,
                )
                encoded_assets.append((code, RasterAssetKind.COG_FLOAT32, cog_key, cog_asset))

                webp_key = (
                    f"satellite/{farm_id}/{parcel_uuid}/{candidate.stac_item_id}/{code}_overlay.webp"
                )
                webp_asset = encode_overlay_webp_bytes(
                    summary.array,
                    src_transform=processed.transform,
                    src_crs=processed.crs,
                    index_code=code,
                )
                encoded_assets.append((code, RasterAssetKind.OVERLAY_WEBP, webp_key, webp_asset))

            scene_bytes = sum(item[3].byte_size for item in encoded_assets)
            if (current_farm_bytes + scene_bytes) > max_storage_bytes:
                storage_quota_reached = True
                logger.info(
                    "Farm %s reached max_storage_mb (%s MB); halting further raster uploads cleanly.",
                    farm_id,
                    max_storage_mb,
                )
                break

            for _, _, object_key, encoded in encoded_assets:
                ctx.storage_adapter.put_bytes(
                    object_key,
                    encoded.content,
                    content_type=encoded.mime_type,
                )

            with ctx.session_factory() as session:
                _upsert_scene_and_outputs(
                    session,
                    parcel_id=parcel_uuid,
                    farm_id=farm_id,
                    candidate=candidate,
                    processed=processed,
                    min_valid_fraction=min_valid_fraction,
                    retrieved_at=search_bundle.retrieved_at,
                    is_stale_cache=search_bundle.is_stale_cache,
                    encoded_assets=encoded_assets,
                )
                session.commit()

            current_farm_bytes += scene_bytes
            bytes_uploaded += scene_bytes
            scenes_ready += 1

    return {
        "pipeline_phase": "phase_10_satellite_discovery",
        "provider": "planetary_computer",
        "scenes_discovered": len(search_bundle.items),
        "scenes_skipped_existing": scenes_skipped_existing,
        "scenes_ready": scenes_ready,
        "scenes_unavailable_cloudy": scenes_unavailable_cloudy,
        "scenes_failed": scenes_failed,
        "bytes_uploaded": bytes_uploaded,
        "storage_quota_reached": storage_quota_reached,
        "is_stale_cache": search_bundle.is_stale_cache,
        "checked_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
    }
