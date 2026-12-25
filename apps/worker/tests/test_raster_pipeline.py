# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import numpy as np
import pyproj
import pytest
import rasterio
from affine import Affine
from PIL import Image
from rasterio.crs import CRS
from rasterio.transform import from_origin

from loamgrid_worker.raster import (
    SCL_MASK_VERSION,
    encode_masked_cog_bytes,
    encode_overlay_webp_bytes,
    process_sentinel2_scene,
    scale_s2_reflectance,
)


def _utm_parcel_and_transform(
    *,
    utm_epsg: int = 32642,
    origin_x: float = 685000.0,
    origin_y: float = 2468000.0,
    width_10m: int = 20,
    height_10m: int = 20,
) -> tuple[dict[str, object], Affine, CRS]:
    crs = CRS.from_epsg(utm_epsg)
    transform_10m = from_origin(origin_x, origin_y, 10.0, 10.0)

    # Interior polygon covering [origin_x+20 .. origin_x+180] x [origin_y-180 .. origin_y-20]
    x0 = origin_x + 20.0
    x1 = origin_x + (width_10m - 2) * 10.0
    y0 = origin_y - (height_10m - 2) * 10.0
    y1 = origin_y - 20.0

    to_wgs84 = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ring_utm = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    ring_wgs = [list(to_wgs84.transform(x, y)) for x, y in ring_utm]
    return {"type": "Polygon", "coordinates": [ring_wgs]}, transform_10m, crs


def _write_geotiff(
    path: Path,
    arr: np.ndarray,
    *,
    transform: Affine,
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


def test_scale_s2_reflectance_pb04_and_legacy() -> None:
    dn = np.array([[0, 5000, 2000, 12000]], dtype=np.uint16)
    pb04 = scale_s2_reflectance(dn, processing_baseline="05.11")
    assert np.isnan(pb04[0, 0])
    assert pb04[0, 1] == pytest.approx(0.40, abs=1e-5)
    assert pb04[0, 2] == pytest.approx(0.10, abs=1e-5)
    assert pb04[0, 3] == pytest.approx(1.00, abs=1e-5)  # Clipped to [0, 1]

    legacy = scale_s2_reflectance(dn, processing_baseline="02.14")
    assert np.isnan(legacy[0, 0])
    assert legacy[0, 1] == pytest.approx(0.50, abs=1e-5)
    assert legacy[0, 2] == pytest.approx(0.20, abs=1e-5)

    stac_meta = scale_s2_reflectance(dn, processing_baseline=None, band_scale=0.0001, band_offset=-0.1)
    assert stac_meta[0, 1] == pytest.approx(0.40, abs=1e-5)


def test_synthetic_geotiff_pb04_indices_and_encoders(tmp_path: Path) -> None:
    parcel_geojson, transform_10m, crs = _utm_parcel_and_transform()
    transform_20m = from_origin(transform_10m.c, transform_10m.f, 20.0, 20.0)

    # Known DN values with PB 05.11 (-1000 offset, 10000 scale):
    # B08=5000 -> 0.40, B04=2000 -> 0.10, B11=3000 -> 0.20, B05=2500 -> 0.15, B02=1500 -> 0.05
    # Expected NDVI = (0.40 - 0.10) / (0.40 + 0.10) = 0.6000
    # Expected NDMI = (0.40 - 0.20) / (0.40 + 0.20) = 0.333333
    # Expected NDRE = (0.40 - 0.15) / (0.40 + 0.15) = 0.454545
    # Expected EVI  = 2.5 * (0.40 - 0.10) / (0.40 + 6*0.10 - 7.5*0.05 + 1.0) = 0.75 / 1.625 = 0.461538
    b08 = np.full((20, 20), 5000, dtype=np.uint16)
    b04 = np.full((20, 20), 2000, dtype=np.uint16)
    b02 = np.full((20, 20), 1500, dtype=np.uint16)
    b05 = np.full((10, 10), 2500, dtype=np.uint16)  # 20 m native
    b11 = np.full((10, 10), 3000, dtype=np.uint16)  # 20 m native
    scl = np.full((10, 10), 4, dtype=np.uint8)       # Vegetation class 4 (valid)

    # Add 2 cloud rows (class 9) at the top of the 20 m SCL grid (4 rows on 10 m grid; 2 inside parcel)
    # Parcel spans y rows 2..17 (16 rows x 16 cols = 256 pixels).
    # Top 2 rows of 20 m grid = 10 m rows 0..3 -> rows 2..3 inside parcel = 2 * 16 = 32 cloudy pixels
    # Valid pixels = 256 - 32 = 224 => valid_pixel_fraction = 224 / 256 = 0.875
    scl[0:2, :] = 9
    # Put extreme DN values under the cloud pixels to prove cloud pixels are excluded!
    b04[0:4, :] = 9000

    hrefs = {
        "B02": _write_geotiff(tmp_path / "B02.tif", b02, transform=transform_10m, crs=crs),
        "B04": _write_geotiff(tmp_path / "B04.tif", b04, transform=transform_10m, crs=crs),
        "B08": _write_geotiff(tmp_path / "B08.tif", b08, transform=transform_10m, crs=crs),
        "B05": _write_geotiff(tmp_path / "B05.tif", b05, transform=transform_20m, crs=crs),
        "B11": _write_geotiff(tmp_path / "B11.tif", b11, transform=transform_20m, crs=crs),
        "SCL": _write_geotiff(tmp_path / "SCL.tif", scl, transform=transform_20m, crs=crs, nodata=0),
    }

    result = process_sentinel2_scene(
        parcel_geojson,
        hrefs,
        processing_baseline="05.11",
        min_valid_fraction=0.50,
    )

    assert result.status == "ready"
    assert result.scl_mask_version == SCL_MASK_VERSION
    assert result.scl_result.total_parcel_pixels == 256
    assert result.scl_result.valid_parcel_pixels == 224
    assert result.scl_result.valid_pixel_fraction == pytest.approx(0.875, abs=1e-4)
    assert result.scl_result.cloud_shadow_fraction == pytest.approx(0.125, abs=1e-4)

    ndvi = result.indices["ndvi"]
    ndmi = result.indices["ndmi"]
    ndre = result.indices["ndre"]
    evi = result.indices["evi"]

    assert ndvi.native_resolution_m == 10
    assert ndvi.resampling_method == "native_10m"
    assert ndvi.mean_value == pytest.approx(0.6000, abs=1e-3)
    assert ndvi.p10_value == pytest.approx(0.6000, abs=1e-3)
    assert ndvi.p90_value == pytest.approx(0.6000, abs=1e-3)

    assert ndmi.native_resolution_m == 20
    assert ndmi.resampling_method == "bilinear"
    assert ndmi.mean_value == pytest.approx(0.333333, abs=1e-3)

    assert ndre.native_resolution_m == 20
    assert ndre.resampling_method == "bilinear"
    assert ndre.mean_value == pytest.approx(0.454545, abs=1e-3)

    assert evi.native_resolution_m == 10
    assert evi.mean_value == pytest.approx(0.461538, abs=1e-3)

    # Verify COG encoder
    assert result.transform is not None and result.crs is not None
    cog = encode_masked_cog_bytes(
        ndmi.array,
        transform=result.transform,
        crs=result.crs,
        index_code="ndmi",
    )
    assert cog.sha256_checksum == hashlib.sha256(cog.content).hexdigest()
    assert cog.byte_size == len(cog.content)
    assert cog.crs_epsg == 32642
    with rasterio.MemoryFile(cog.content) as mem, mem.open() as src:
        assert src.count == 1
        assert src.nodata == -9999.0
        arr = src.read(1)
        assert np.any(arr == -9999.0)  # Masked cloud/outside pixels
        valid_cog = arr[arr != -9999.0]
        assert float(np.mean(valid_cog)) == pytest.approx(0.333333, abs=1e-3)

    # Verify EPSG:3857 RGBA WebP overlay encoder
    webp = encode_overlay_webp_bytes(
        ndmi.array,
        src_transform=result.transform,
        src_crs=result.crs,
        index_code="ndmi",
    )
    assert webp.mime_type == "image/webp"
    assert webp.crs_epsg == 3857
    assert len(webp.bounds_wgs84) == 4
    w, s, e, n = webp.bounds_wgs84
    assert w < e and s < n
    img = Image.open(io.BytesIO(webp.content))
    assert img.mode == "RGBA"
    rgba = np.array(img)
    assert np.any(rgba[:, :, 3] == 0)    # Masked / outside-parcel pixels transparent
    assert np.any(rgba[:, :, 3] == 255)  # Valid parcel pixels opaque


def test_scl_cloud_gating_rejects_70_percent_cloudy_scene(tmp_path: Path) -> None:
    parcel_geojson, transform_10m, crs = _utm_parcel_and_transform()
    transform_20m = from_origin(transform_10m.c, transform_10m.f, 20.0, 20.0)

    b_const = np.full((20, 20), 4000, dtype=np.uint16)
    b20_const = np.full((10, 10), 3000, dtype=np.uint16)
    # Parcel spans 20 m rows 1..8 (8 rows = 160 m, 8 cols).
    # Mark 70% (specifically 7 of 10 rows -> 6 of 8 interior rows = 75% cloudy, or mix 8 & 3 & 10)
    scl = np.full((10, 10), 4, dtype=np.uint8)
    scl[1:7, :] = 8   # Cloud medium (6/8 parcel rows = 75% cloud)
    scl[7, 1:5] = 3   # Cloud shadow on row 7 cols 1..4 (another 4/64 = 6.25%)

    hrefs = {
        "B02": _write_geotiff(tmp_path / "B02.tif", b_const, transform=transform_10m, crs=crs),
        "B04": _write_geotiff(tmp_path / "B04.tif", b_const, transform=transform_10m, crs=crs),
        "B08": _write_geotiff(tmp_path / "B08.tif", b_const, transform=transform_10m, crs=crs),
        "B05": _write_geotiff(tmp_path / "B05.tif", b20_const, transform=transform_20m, crs=crs),
        "B11": _write_geotiff(tmp_path / "B11.tif", b20_const, transform=transform_20m, crs=crs),
        "SCL": _write_geotiff(tmp_path / "SCL.tif", scl, transform=transform_20m, crs=crs, nodata=0),
    }

    result = process_sentinel2_scene(
        parcel_geojson,
        hrefs,
        processing_baseline="05.11",
        min_valid_fraction=0.50,
    )

    assert result.status == "unavailable_cloudy"
    assert result.indices == {}
    assert result.scl_result.valid_pixel_fraction < 0.50
    assert result.scl_result.cloud_shadow_fraction > 0.70
    assert result.unavailable_reason is not None
