# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Deterministic E2E fixture seeder for Phase 16.5 Management Zones Playwright verification.

Writes real multi-date Float32 COGs and RGBA WebPs to SeaweedFS and PostGIS:
- Parcel A: 3 clear Sentinel-2 L2A passes with 4 distinct spatial vigor/moisture bands.
- Parcel B: 2 clear passes + 1 SCL-gated unavailable_cloudy pass (tests the >= 3 pass gate).
"""

from __future__ import annotations

import argparse
import os
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyproj
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin
from sqlalchemy import delete, select

from loamgrid_core.adapters.storage import create_storage_adapter
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import RasterAssetKind, SatelliteScene
from loamgrid_worker.handlers.enrichment_stubs import _extract_bbox, _extract_lon_lat
from loamgrid_worker.handlers.satellite_discovery import (
    _extract_parcel_geojson,
    _UploadedAssetMeta,
    _upsert_scene_and_outputs,
)
from loamgrid_worker.providers.planetary_computer import StacSceneCandidate
from loamgrid_worker.raster import (
    encode_masked_cog_bytes,
    encode_overlay_webp_bytes,
    process_sentinel2_scene,
)


def _utm_epsg_from_lon_lat(lon: float, lat: float) -> int:
    zone = max(1, min(60, int((lon + 180.0) // 6.0) + 1))
    return (32600 + zone) if lat >= 0.0 else (32700 + zone)


def _write_band_tif(
    path: Path,
    arr: np.ndarray,
    *,
    transform: Any,
    crs: CRS,
    nodata: int = 0,
) -> str:
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype=arr.dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
    ) as dst:
        dst.write(arr, 1)
    return str(path)


def _seed_parcel(
    session_factory: Any,
    storage: Any,
    *,
    parcel_id: uuid.UUID,
    clear_passes: int,
    include_cloudy: bool,
    tag: str,
) -> dict[str, Any]:
    with session_factory() as session:
        parcel = session.get(Parcel, parcel_id)
        if parcel is None:
            raise RuntimeError(f"Parcel {parcel_id} not found in database.")
        farm_id = parcel.farm_id
        lon, lat = _extract_lon_lat(parcel.centroid)
        bbox = _extract_bbox(parcel.boundary, lon, lat)
        parcel_geojson = _extract_parcel_geojson(parcel.boundary, bbox)

    utm_epsg = _utm_epsg_from_lon_lat(lon, lat)
    crs = CRS.from_epsg(utm_epsg)
    to_utm = pyproj.Transformer.from_crs("EPSG:4326", crs, always_xy=True)

    w, s, e, n = bbox
    utm_pts = [to_utm.transform(px, py) for px, py in ((w, s), (e, s), (e, n), (w, n))]
    xs = [pt[0] for pt in utm_pts]
    ys = [pt[1] for pt in utm_pts]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)

    origin_x = float(np.floor((minx - 100.0) / 20.0) * 20.0)
    origin_y = float(np.ceil((maxy + 100.0) / 20.0) * 20.0)
    span_x = max(800.0, float(np.ceil((maxx + 100.0 - origin_x) / 20.0) * 20.0))
    span_y = max(800.0, float(np.ceil((origin_y - (miny - 100.0)) / 20.0) * 20.0))

    w10 = int(span_x // 10)
    h10 = int(span_y // 10)
    w20 = max(1, w10 // 2)
    h20 = max(1, h10 // 2)
    t10 = from_origin(origin_x, origin_y, 10.0, 10.0)
    t20 = from_origin(origin_x, origin_y, 20.0, 20.0)

    # Parcel pixel row bounds at 10 m and 20 m so 4 bands fall cleanly inside the parcel
    row_top10 = max(0, int((origin_y - maxy) / 10.0))
    row_bot10 = min(h10, max(row_top10 + 4, int((origin_y - miny) / 10.0)))
    span_rows10 = row_bot10 - row_top10
    q1_10 = row_top10 + span_rows10 // 4
    q2_10 = row_top10 + (2 * span_rows10) // 4
    q3_10 = row_top10 + (3 * span_rows10) // 4

    row_top20 = row_top10 // 2
    row_bot20 = max(row_top20 + 4, row_bot10 // 2)
    span_rows20 = row_bot20 - row_top20
    q1_20 = row_top20 + span_rows20 // 4
    q2_20 = row_top20 + (2 * span_rows20) // 4
    q3_20 = row_top20 + (3 * span_rows20) // 4

    xx10 = np.arange(w10, dtype=np.int32)[None, :]
    grad10 = ((xx10 - w10 // 2) * 2).astype(np.int32)
    xx20 = np.arange(w20, dtype=np.int32)[None, :]
    grad20 = ((xx20 - w20 // 2) * 4).astype(np.int32)

    b08_base = np.full((h10, w10), 2500, dtype=np.int32)
    b08_base[q1_10:q2_10, :] = 3600
    b08_base[q2_10:q3_10, :] = 5000
    b08_base[q3_10:, :] = 7000

    b04_base = np.full((h10, w10), 1950, dtype=np.int32)
    b04_base[q1_10:q2_10, :] = 1700
    b04_base[q2_10:q3_10, :] = 1450
    b04_base[q3_10:, :] = 1200

    b02_base = np.full((h10, w10), 1400, dtype=np.int32)

    b05_base = np.full((h20, w20), 2400, dtype=np.int32)
    b05_base[q1_20:q2_20, :] = 2200
    b05_base[q2_20:q3_20, :] = 2000
    b05_base[q3_20:, :] = 1800

    b11_base = np.full((h20, w20), 2400, dtype=np.int32)
    b11_base[q1_20:q2_20, :] = 2600
    b11_base[q2_20:q3_20, :] = 2650
    b11_base[q3_20:, :] = 2500

    now_utc = datetime.now(UTC).replace(microsecond=0)
    scene_specs: list[dict[str, Any]] = []
    for i in range(clear_passes):
        dt = now_utc - timedelta(days=(clear_passes - i + 1) * 5)
        scene_specs.append(
            {
                "suffix": f"{tag}_clear_{i}",
                "stac_item_id": (
                    f"S2A_MSIL2A_{dt.strftime('%Y%m%dT%H%M%S')}_N0511_R105_{tag.upper()}{i}"
                ),
                "acquired_at": dt,
                "cloud_pct": 5.0,
                "cloudy": False,
            }
        )
    if include_cloudy:
        dt_cloud = now_utc - timedelta(days=2)
        scene_specs.append(
            {
                "suffix": f"{tag}_cloudy",
                "stac_item_id": (
                    f"S2B_MSIL2A_{dt_cloud.strftime('%Y%m%dT%H%M%S')}_N0511_R105_{tag.upper()}CLD"
                ),
                "acquired_at": dt_cloud,
                "cloud_pct": 82.0,
                "cloudy": True,
            }
        )

    total_bytes = 0
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        for spec in scene_specs:
            scene_dir = tmp_root / str(spec["suffix"])
            scene_dir.mkdir(parents=True, exist_ok=True)

            b08 = np.clip(b08_base + grad10, 1100, 9500).astype(np.uint16)
            b04 = np.clip(b04_base + grad10 // 2, 1100, 9500).astype(np.uint16)
            b02 = np.clip(b02_base + grad10 // 3, 1100, 9500).astype(np.uint16)
            b05 = np.clip(b05_base + grad20 // 2, 1100, 9500).astype(np.uint16)
            b11 = np.clip(b11_base + grad20 // 2, 1100, 9500).astype(np.uint16)
            scl = np.full((h20, w20), 9 if spec["cloudy"] else 4, dtype=np.uint8)

            hrefs = {
                "B02": _write_band_tif(scene_dir / "B02.tif", b02, transform=t10, crs=crs),
                "B04": _write_band_tif(scene_dir / "B04.tif", b04, transform=t10, crs=crs),
                "B08": _write_band_tif(scene_dir / "B08.tif", b08, transform=t10, crs=crs),
                "B05": _write_band_tif(scene_dir / "B05.tif", b05, transform=t20, crs=crs),
                "B11": _write_band_tif(scene_dir / "B11.tif", b11, transform=t20, crs=crs),
                "SCL": _write_band_tif(
                    scene_dir / "SCL.tif", scl, transform=t20, crs=crs, nodata=0
                ),
            }

            uploaded_assets: list[_UploadedAssetMeta] = []

            def _upload_index(
                summary: Any,
                out_crs: Any,
                out_tf: Any,
                *,
                _stac_id: str = str(spec["stac_item_id"]),
                _assets: list[_UploadedAssetMeta] = uploaded_assets,
            ) -> None:
                nonlocal total_bytes
                code = summary.index_code
                cog_key = f"satellite/{farm_id}/{parcel_id}/{_stac_id}/{code}.tif"
                cog = encode_masked_cog_bytes(
                    summary.array,
                    transform=out_tf,
                    crs=out_crs,
                    index_code=code,
                )
                storage.put_bytes(cog_key, cog.content, content_type=cog.mime_type)
                total_bytes += cog.byte_size
                _assets.append(
                    _UploadedAssetMeta(
                        index_code=code,
                        asset_kind=RasterAssetKind.COG_FLOAT32,
                        object_key=cog_key,
                        mime_type=cog.mime_type,
                        byte_size=cog.byte_size,
                        sha256_checksum=cog.sha256_checksum,
                        crs_epsg=cog.crs_epsg,
                        native_resolution_m=summary.native_resolution_m,
                        output_resolution_m=summary.output_resolution_m,
                        resampling_method=summary.resampling_method,
                        bounds_wgs84=cog.bounds_wgs84,
                        width_px=cog.width_px,
                        height_px=cog.height_px,
                        nodata_value=cog.nodata_value,
                        color_ramp_version=cog.color_ramp_version,
                    )
                )

                webp_key = f"satellite/{farm_id}/{parcel_id}/{_stac_id}/{code}_overlay.webp"
                webp = encode_overlay_webp_bytes(
                    summary.array,
                    src_transform=out_tf,
                    src_crs=out_crs,
                    index_code=code,
                )
                storage.put_bytes(webp_key, webp.content, content_type=webp.mime_type)
                total_bytes += webp.byte_size
                _assets.append(
                    _UploadedAssetMeta(
                        index_code=code,
                        asset_kind=RasterAssetKind.OVERLAY_WEBP,
                        object_key=webp_key,
                        mime_type=webp.mime_type,
                        byte_size=webp.byte_size,
                        sha256_checksum=webp.sha256_checksum,
                        crs_epsg=webp.crs_epsg,
                        native_resolution_m=summary.native_resolution_m,
                        output_resolution_m=summary.output_resolution_m,
                        resampling_method=summary.resampling_method,
                        bounds_wgs84=webp.bounds_wgs84,
                        width_px=webp.width_px,
                        height_px=webp.height_px,
                        nodata_value=webp.nodata_value,
                        color_ramp_version=webp.color_ramp_version,
                    )
                )

            processed = process_sentinel2_scene(
                parcel_geojson,
                hrefs,
                processing_baseline="05.11",
                min_valid_fraction=0.50,
                on_index_ready=_upload_index,
            )

            candidate = StacSceneCandidate(
                stac_item_id=str(spec["stac_item_id"]),
                collection="sentinel-2-l2a",
                acquired_at=spec["acquired_at"],
                processing_baseline="05.11",
                stac_cloud_cover_pct=float(spec["cloud_pct"]),
                raw_assets={},
            )

            with session_factory() as session:
                _upsert_scene_and_outputs(
                    session,
                    parcel_id=parcel_id,
                    farm_id=farm_id,
                    candidate=candidate,
                    processed=processed,
                    min_valid_fraction=0.50,
                    retrieved_at=now_utc,
                    is_stale_cache=False,
                    uploaded_assets=uploaded_assets,
                )
                session.commit()

    return {
        "parcel_id": str(parcel_id),
        "clear_passes": clear_passes,
        "include_cloudy": include_cloudy,
        "bytes_uploaded": total_bytes,
    }


def _prepare_deterministic_parcels(
    session_factory: Any,
    parcel_ids: list[uuid.UUID],
) -> None:
    """Bypass queued auto-enrichment on E2E parcels so live STAC scenes never pollute fixtures."""
    now_utc = datetime.now(UTC)
    with session_factory() as session:
        queued_jobs = list(
            session.execute(
                select(Job).where(
                    Job.resource_id.in_(parcel_ids),
                    Job.job_type.like("enrichment.%"),
                    Job.status == JobStatus.QUEUED,
                )
            )
            .scalars()
            .all()
        )
        for j in queued_jobs:
            j.status = JobStatus.SUCCEEDED
            j.stage_label = "seeded_e2e_bypass"
            j.progress_pct = 100
            j.finished_at = now_utc
            j.result = {"seeded_e2e_bypass": True}
        session.commit()

    # If any enrichment job was already running on these parcels, wait briefly for it to finish
    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        with session_factory() as session:
            running_count = len(
                list(
                    session.execute(
                        select(Job.id).where(
                            Job.resource_id.in_(parcel_ids),
                            Job.job_type.like("enrichment.%"),
                            Job.status == JobStatus.RUNNING,
                        )
                    ).all()
                )
            )
            if running_count == 0:
                break
        time.sleep(0.5)

    # Clear any prior scenes on the two test parcels so scene counts are exact (3 on A, 2+1 on B)
    with session_factory() as session:
        session.execute(
            delete(SatelliteScene).where(SatelliteScene.parcel_id.in_(parcel_ids))
        )
        session.commit()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed deterministic Phase 16.5 E2E Management Zones fixture."
    )
    parser.add_argument("--parcel-a-id", required=True, help="Parcel A UUID (3 clear passes)")
    parser.add_argument(
        "--parcel-b-id",
        required=True,
        help="Parcel B UUID (2 clear passes + 1 cloudy pass)",
    )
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

    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    storage = create_storage_adapter(settings)
    storage.ensure_bucket()

    try:
        parcel_a_uuid = uuid.UUID(args.parcel_a_id)
        parcel_b_uuid = uuid.UUID(args.parcel_b_id)
        _prepare_deterministic_parcels(session_factory, [parcel_a_uuid, parcel_b_uuid])
        res_a = _seed_parcel(
            session_factory,
            storage,
            parcel_id=parcel_a_uuid,
            clear_passes=3,
            include_cloudy=False,
            tag="zpa",
        )
        res_b = _seed_parcel(
            session_factory,
            storage,
            parcel_id=parcel_b_uuid,
            clear_passes=2,
            include_cloudy=True,
            tag="zpb",
        )
        print(f"SEEDED_ZONES_OK A={res_a} B={res_b}")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
