# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Deterministic E2E fixture seeder for Phase 10 live Satellite Playwright verification.

Writes 3 chronological Sentinel-2 L2A passes (1 earlier clear, 1 cloudy SCL-gated,
1 recent clear with a -0.14 NDMI drop) using the real raster pipeline, SeaweedFS S3
StorageAdapter, and PostGIS tables.
"""

from __future__ import annotations

import argparse
import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyproj
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin
from sqlalchemy import func, select

from loamgrid_core.adapters.storage import create_storage_adapter
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import RasterAsset, RasterAssetKind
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


def seed_parcel_satellite_fixture(parcel_id: uuid.UUID, settings: Settings) -> dict[str, Any]:
    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    storage = create_storage_adapter(settings)
    storage.ensure_bucket()

    try:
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

        # Pad by 100 m and snap to 20 m grid so 10 m and 20 m rasters align cleanly
        origin_x = float(np.floor((minx - 100.0) / 20.0) * 20.0)
        origin_y = float(np.ceil((maxy + 100.0) / 20.0) * 20.0)
        span_x = max(1200.0, float(np.ceil((maxx + 100.0 - origin_x) / 20.0) * 20.0))
        span_y = max(1200.0, float(np.ceil((origin_y - (miny - 100.0)) / 20.0) * 20.0))

        w10 = int(span_x // 10)
        h10 = int(span_y // 10)
        w20 = max(1, w10 // 2)
        h20 = max(1, h10 // 2)
        t10 = from_origin(origin_x, origin_y, 10.0, 10.0)
        t20 = from_origin(origin_x, origin_y, 20.0, 20.0)

        now_utc = datetime.now(UTC).replace(microsecond=0)
        # Deterministic spatial ripple keeps lossless WebP/COG sizes >= ~150 KB total (>0.1 MB)
        yy10, xx10 = np.mgrid[0:h10, 0:w10]
        ripple10 = ((np.sin(xx10 * 0.25) + np.cos(yy10 * 0.25)) * 180.0).astype(np.int32)
        yy20, xx20 = np.mgrid[0:h20, 0:w20]
        ripple20 = ((np.sin(xx20 * 0.5) + np.cos(yy20 * 0.5)) * 120.0).astype(np.int32)

        t_prev = now_utc - timedelta(days=10)
        t_cloud = now_utc - timedelta(days=5)
        t_curr = now_utc - timedelta(days=1)
        scene_specs = [
            {
                "suffix": "prev",
                "stac_item_id": (
                    f"S2A_MSIL2A_{t_prev.strftime('%Y%m%dT%H%M%S')}_N0511_R105_T42QWF_E2EPREV"
                ),
                "acquired_at": t_prev,
                "cloud_pct": 4.0,
                "cloudy": False,
                "b11_base": 2970,  # NDMI ~ 0.340
            },
            {
                "suffix": "cloud",
                "stac_item_id": (
                    f"S2B_MSIL2A_{t_cloud.strftime('%Y%m%dT%H%M%S')}_N0511_R105_T42QWF_E2ECLOUD"
                ),
                "acquired_at": t_cloud,
                "cloud_pct": 78.0,
                "cloudy": True,
                "b11_base": 3000,
            },
            {
                "suffix": "curr",
                "stac_item_id": (
                    f"S2A_MSIL2A_{t_curr.strftime('%Y%m%dT%H%M%S')}_N0511_R105_T42QWF_E2ECURR"
                ),
                "acquired_at": t_curr,
                "cloud_pct": 6.0,
                "cloudy": False,
                "b11_base": 3667,  # NDMI ~ 0.200 -> -0.140 drop
            },
        ]

        total_bytes = 0
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            for spec in scene_specs:
                scene_dir = tmp_root / str(spec["suffix"])
                scene_dir.mkdir(parents=True, exist_ok=True)

                b08 = np.clip(5000 + ripple10, 1100, 9500).astype(np.uint16)
                b04 = np.clip(2000 + ripple10 // 2, 1100, 9500).astype(np.uint16)
                b02 = np.clip(1500 + ripple10 // 3, 1100, 9500).astype(np.uint16)
                b05 = np.clip(2500 + ripple20 // 2, 1100, 9500).astype(np.uint16)
                b11 = np.clip(int(spec["b11_base"]) + ripple20 // 2, 1100, 9500).astype(np.uint16)
                scl = np.full((h20, w20), 9 if spec["cloudy"] else 4, dtype=np.uint8)

                hrefs = {
                    "B02": _write_band_tif(scene_dir / "B02.tif", b02, transform=t10, crs=crs),
                    "B04": _write_band_tif(scene_dir / "B04.tif", b04, transform=t10, crs=crs),
                    "B08": _write_band_tif(scene_dir / "B08.tif", b08, transform=t10, crs=crs),
                    "B05": _write_band_tif(scene_dir / "B05.tif", b05, transform=t20, crs=crs),
                    "B11": _write_band_tif(scene_dir / "B11.tif", b11, transform=t20, crs=crs),
                    "SCL": _write_band_tif(scene_dir / "SCL.tif", scl, transform=t20, crs=crs, nodata=0),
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
                    acquired_at=spec["acquired_at"],  # type: ignore[arg-type]
                    processing_baseline="05.11",
                    stac_cloud_cover_pct=float(spec["cloud_pct"]),  # type: ignore[arg-type]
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

        with session_factory() as session:
            farm_bytes = int(
                session.execute(
                    select(func.coalesce(func.sum(RasterAsset.byte_size), 0)).where(
                        RasterAsset.farm_id == farm_id
                    )
                ).scalar_one()
                or 0
            )
        return {
            "parcel_id": str(parcel_id),
            "farm_id": str(farm_id),
            "bytes_uploaded": total_bytes,
            "farm_storage_mb": round(farm_bytes / (1024.0 * 1024.0), 4),
        }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed deterministic Phase 10 E2E satellite fixture.")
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
    summary = seed_parcel_satellite_fixture(uuid.UUID(args.parcel_id), settings)
    print(f"SEEDED_OK {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
