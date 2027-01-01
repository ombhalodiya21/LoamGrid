# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import struct
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx
from geoalchemy2 import WKBElement
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.adapters.jobs import create_job_dispatcher
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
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
    ProcessedSceneResult,
    encode_masked_cog_bytes,
    encode_overlay_webp_bytes,
    process_sentinel2_scene,
)

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

logger = logging.getLogger(__name__)


class _SceneStorageQuotaExceeded(Exception):
    """Internal control-flow signal when a scene would exceed farm max_storage_mb."""


@dataclass(frozen=True, slots=True)
class _UploadedAssetMeta:
    """Lightweight metadata for an already-uploaded raster asset (bytes released)."""

    index_code: str
    asset_kind: RasterAssetKind
    object_key: str
    mime_type: str
    byte_size: int
    sha256_checksum: str
    crs_epsg: int
    native_resolution_m: int
    output_resolution_m: int
    resampling_method: str
    bounds_wgs84: list[float]
    width_px: int
    height_px: int
    nodata_value: float | None
    color_ramp_version: str | None


def _rollback_uploaded_keys(storage_adapter: Any, keys: list[str]) -> None:
    """Best-effort deletion of S3 keys uploaded during an aborted scene."""
    for key in reversed(keys):
        try:
            storage_adapter.delete_object(key)
        except Exception as cleanup_exc:  # noqa: BLE001
            logger.warning(
                "Best-effort S3 rollback failed for key %s (%s)",
                key,
                type(cleanup_exc).__name__,
            )


def _is_sas_forbidden_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return "403" in msg or "forbidden" in msg or "authenticationfailed" in msg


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
    uploaded_assets: list[_UploadedAssetMeta],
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
    for asset_meta in uploaded_assets:
        asset_rows.append(
            {
                "id": uuid.uuid4(),
                "scene_id": scene.id,
                "parcel_id": parcel_id,
                "farm_id": farm_id,
                "index_code": SpectralIndexCode(asset_meta.index_code),
                "asset_kind": asset_meta.asset_kind,
                "object_key": asset_meta.object_key,
                "mime_type": asset_meta.mime_type,
                "byte_size": asset_meta.byte_size,
                "sha256_checksum": asset_meta.sha256_checksum,
                "crs_epsg": asset_meta.crs_epsg,
                "native_resolution_m": asset_meta.native_resolution_m,
                "output_resolution_m": asset_meta.output_resolution_m,
                "resampling_method": asset_meta.resampling_method,
                "bounds_wgs84": asset_meta.bounds_wgs84,
                "width_px": asset_meta.width_px,
                "height_px": asset_meta.height_px,
                "nodata_value": asset_meta.nodata_value,
                "color_ramp_version": asset_meta.color_ramp_version,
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
        existing_bytes_rows = session.execute(
            select(SatelliteScene.stac_item_id, func.coalesce(func.sum(RasterAsset.byte_size), 0))
            .outerjoin(RasterAsset, RasterAsset.scene_id == SatelliteScene.id)
            .where(SatelliteScene.parcel_id == parcel_uuid)
            .group_by(SatelliteScene.stac_item_id)
        ).all()
        existing_bytes_by_item: dict[str, int] = {
            str(item_id): int(total_b or 0) for item_id, total_b in existing_bytes_rows
        }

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

            effective_farm_bytes = max(
                0,
                current_farm_bytes - existing_bytes_by_item.get(candidate.stac_item_id, 0),
            )
            uploaded_object_keys: list[str] = []
            uploaded_assets: list[_UploadedAssetMeta] = []
            scene_bytes = 0

            def _upload_index(
                summary: Any,
                crs: Any,
                transform: Any,
                *,
                _item_id: str = candidate.stac_item_id,
                _base_bytes: int = effective_farm_bytes,
                _uploaded_keys: list[str] = uploaded_object_keys,
                _uploaded_assets: list[_UploadedAssetMeta] = uploaded_assets,
            ) -> None:
                nonlocal scene_bytes
                code = summary.index_code

                cog_key = f"satellite/{farm_id}/{parcel_uuid}/{_item_id}/{code}.tif"
                cog_asset = encode_masked_cog_bytes(
                    summary.array,
                    transform=transform,
                    crs=crs,
                    index_code=code,
                )
                if (_base_bytes + scene_bytes + cog_asset.byte_size) > max_storage_bytes:
                    del cog_asset
                    raise _SceneStorageQuotaExceeded()
                ctx.storage_adapter.put_bytes(
                    cog_key,
                    cog_asset.content,
                    content_type=cog_asset.mime_type,
                )
                _uploaded_keys.append(cog_key)
                scene_bytes += cog_asset.byte_size
                _uploaded_assets.append(
                    _UploadedAssetMeta(
                        index_code=code,
                        asset_kind=RasterAssetKind.COG_FLOAT32,
                        object_key=cog_key,
                        mime_type=cog_asset.mime_type,
                        byte_size=cog_asset.byte_size,
                        sha256_checksum=cog_asset.sha256_checksum,
                        crs_epsg=cog_asset.crs_epsg,
                        native_resolution_m=summary.native_resolution_m,
                        output_resolution_m=summary.output_resolution_m,
                        resampling_method=summary.resampling_method,
                        bounds_wgs84=cog_asset.bounds_wgs84,
                        width_px=cog_asset.width_px,
                        height_px=cog_asset.height_px,
                        nodata_value=cog_asset.nodata_value,
                        color_ramp_version=cog_asset.color_ramp_version,
                    )
                )
                del cog_asset

                webp_key = f"satellite/{farm_id}/{parcel_uuid}/{_item_id}/{code}_overlay.webp"
                webp_asset = encode_overlay_webp_bytes(
                    summary.array,
                    src_transform=transform,
                    src_crs=crs,
                    index_code=code,
                )
                if (_base_bytes + scene_bytes + webp_asset.byte_size) > max_storage_bytes:
                    del webp_asset
                    raise _SceneStorageQuotaExceeded()
                ctx.storage_adapter.put_bytes(
                    webp_key,
                    webp_asset.content,
                    content_type=webp_asset.mime_type,
                )
                _uploaded_keys.append(webp_key)
                scene_bytes += webp_asset.byte_size
                _uploaded_assets.append(
                    _UploadedAssetMeta(
                        index_code=code,
                        asset_kind=RasterAssetKind.OVERLAY_WEBP,
                        object_key=webp_key,
                        mime_type=webp_asset.mime_type,
                        byte_size=webp_asset.byte_size,
                        sha256_checksum=webp_asset.sha256_checksum,
                        crs_epsg=webp_asset.crs_epsg,
                        native_resolution_m=summary.native_resolution_m,
                        output_resolution_m=summary.output_resolution_m,
                        resampling_method=summary.resampling_method,
                        bounds_wgs84=webp_asset.bounds_wgs84,
                        width_px=webp_asset.width_px,
                        height_px=webp_asset.height_px,
                        nodata_value=webp_asset.nodata_value,
                        color_ramp_version=webp_asset.color_ramp_version,
                    )
                )
                del webp_asset

            try:
                signed = provider.sign_asset_hrefs(ctx.session_factory, candidate)
                try:
                    processed = process_sentinel2_scene(
                        parcel_geojson,
                        signed.band_hrefs,
                        processing_baseline=candidate.processing_baseline,
                        band_raster_meta=signed.band_raster_meta,
                        min_valid_fraction=min_valid_fraction,
                        on_index_ready=_upload_index,
                    )
                except _SceneStorageQuotaExceeded:
                    raise
                except Exception as exc:
                    if not uploaded_object_keys and _is_sas_forbidden_error(exc):
                        signed = provider.sign_asset_hrefs(
                            ctx.session_factory,
                            candidate,
                            force_refresh_sas=True,
                        )
                        processed = process_sentinel2_scene(
                            parcel_geojson,
                            signed.band_hrefs,
                            processing_baseline=candidate.processing_baseline,
                            band_raster_meta=signed.band_raster_meta,
                            min_valid_fraction=min_valid_fraction,
                            on_index_ready=_upload_index,
                        )
                    else:
                        raise
            except _SceneStorageQuotaExceeded:
                _rollback_uploaded_keys(ctx.storage_adapter, uploaded_object_keys)
                storage_quota_reached = True
                logger.info(
                    "Farm %s reached max_storage_mb (%s MB); halting further raster uploads cleanly.",
                    farm_id,
                    max_storage_mb,
                )
                break
            except Exception as exc:
                if uploaded_object_keys:
                    # Mid-scene encode or S3 upload failed after partial uploads: roll back S3 keys
                    # and propagate the original exception without masking it.
                    _rollback_uploaded_keys(ctx.storage_adapter, uploaded_object_keys)
                    raise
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
                if uploaded_object_keys:
                    _rollback_uploaded_keys(ctx.storage_adapter, uploaded_object_keys)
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
                        uploaded_assets=[],
                    )
                    session.commit()
                scenes_unavailable_cloudy += 1
                continue

            try:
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
                        uploaded_assets=uploaded_assets,
                    )
                    session.commit()
            except Exception:
                _rollback_uploaded_keys(ctx.storage_adapter, uploaded_object_keys)
                raise

            current_farm_bytes = effective_farm_bytes + scene_bytes
            existing_bytes_by_item[candidate.stac_item_id] = scene_bytes
            bytes_uploaded += scene_bytes
            scenes_ready += 1

    dispatcher = create_job_dispatcher(ctx.settings)
    with ctx.session_factory() as session:
        if scenes_ready > 0 or scenes_unavailable_cloudy > 0:
            mark_season_rollup_stale(session, parcel_uuid)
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
