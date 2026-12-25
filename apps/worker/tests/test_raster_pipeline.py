# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
import tracemalloc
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
from loamgrid_worker.raster import indices as raster_indices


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

    # Shape 1: STAC raster:bands with scale=0.0001 and reflectance-space offset=-0.1
    stac_refl = scale_s2_reflectance(dn, processing_baseline=None, band_scale=0.0001, band_offset=-0.1)
    assert np.isnan(stac_refl[0, 0])  # DN == 0 masked BEFORE offset subtraction
    assert stac_refl[0, 1] == pytest.approx(0.40, abs=1e-5)
    assert stac_refl[0, 2] == pytest.approx(0.10, abs=1e-5)
    assert stac_refl[0, 3] == pytest.approx(1.00, abs=1e-5)

    # Shape 2: STAC raster:bands with scale=0.0001 and DN-space offset=-1000
    stac_dn = scale_s2_reflectance(dn, processing_baseline=None, band_scale=0.0001, band_offset=-1000.0)
    assert np.isnan(stac_dn[0, 0])
    assert stac_dn[0, 1] == pytest.approx(0.40, abs=1e-5)
    assert stac_dn[0, 2] == pytest.approx(0.10, abs=1e-5)

    # Shape 3: STAC omits offset (band_offset=None) on PB >= 04.00
    for baseline in ("04.00", "05.09", "05.11"):
        pb04_no_offset = scale_s2_reflectance(
            dn, processing_baseline=baseline, band_scale=0.0001, band_offset=None
        )
        assert np.isnan(pb04_no_offset[0, 0])
        assert pb04_no_offset[0, 1] == pytest.approx(0.40, abs=1e-5)
        assert pb04_no_offset[0, 2] == pytest.approx(0.10, abs=1e-5)

        pb04_none = scale_s2_reflectance(dn, processing_baseline=baseline)
        assert np.isnan(pb04_none[0, 0])
        assert pb04_none[0, 1] == pytest.approx(0.40, abs=1e-5)

    # Shape 4: Legacy pre-2022 scene ("03.01" or "02.14") -> DN / 10000 (no -1000 subtraction)
    for legacy_bl in ("03.01", "02.14"):
        legacy = scale_s2_reflectance(dn, processing_baseline=legacy_bl, band_scale=0.0001, band_offset=None)
        assert np.isnan(legacy[0, 0])
        assert legacy[0, 1] == pytest.approx(0.50, abs=1e-5)
        assert legacy[0, 2] == pytest.approx(0.20, abs=1e-5)


def test_evi_and_ratio_zero_denominator_safety() -> None:
    valid = np.array([[True, True]], dtype=bool)
    # EVI denominator = B08 + 6*B04 - 7.5*B02 + 1.0 == 0 when B08=0, B04=0.25, B02=1/3 -> 0 + 1.5 - 2.5 + 1.0 = 0
    b08 = np.array([[0.0, 0.45]], dtype=np.float32)
    b04 = np.array([[0.25, 0.10]], dtype=np.float32)
    b02 = np.array([[1.0 / 3.0, 0.05]], dtype=np.float32)

    evi = raster_indices._compute_masked_ratio(  # noqa: SLF001
        np.float32(2.5) * (b08 - b04),
        b08 + np.float32(6.0) * b04 - np.float32(7.5) * b02 + np.float32(1.0),
        valid,
    )
    assert np.isnan(evi[0, 0])
    assert np.isfinite(evi[0, 1])
    assert -1.0 <= float(evi[0, 1]) <= 1.0

    # NDVI/NDMI/NDRE zero denominator (a + b == 0) -> np.nan, and extreme ratio clamped to [-1, 1]
    num = np.array([[0.5, 5.0]], dtype=np.float32)
    den = np.array([[0.0, 2.0]], dtype=np.float32)
    ratio = raster_indices._compute_masked_ratio(num, den, valid)  # noqa: SLF001
    assert np.isnan(ratio[0, 0])
    assert ratio[0, 1] == pytest.approx(1.0, abs=1e-6)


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


def test_partial_tile_mgrs_footprint_valid_pixel_fraction(tmp_path: Path) -> None:
    # Tile covers [685000 .. 685200] x [2467800 .. 2468000] (20x20 at 10m).
    # Parcel spans [685160 .. 685360] x [2467840 .. 2467960] (200m x 120m = 240 pixels total),
    # so only 40m / 200m = 20% of the parcel overlaps the tile!
    crs = CRS.from_epsg(32642)
    origin_x, origin_y = 685000.0, 2468000.0
    transform_10m = from_origin(origin_x, origin_y, 10.0, 10.0)
    transform_20m = from_origin(origin_x, origin_y, 20.0, 20.0)

    to_wgs84 = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ring_utm = [
        (685160.0, 2467840.0),
        (685360.0, 2467840.0),
        (685360.0, 2467960.0),
        (685160.0, 2467960.0),
        (685160.0, 2467840.0),
    ]
    parcel_geojson = {
        "type": "Polygon",
        "coordinates": [[list(to_wgs84.transform(x, y)) for x, y in ring_utm]],
    }

    b_const = np.full((20, 20), 4000, dtype=np.uint16)
    b20_const = np.full((10, 10), 3000, dtype=np.uint16)
    scl = np.full((10, 10), 4, dtype=np.uint8)  # 100% clear inside tile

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

    assert result.scl_result.total_parcel_pixels == 240
    assert result.scl_result.valid_parcel_pixels == 48
    assert result.scl_result.valid_pixel_fraction == pytest.approx(0.20, abs=1e-4)
    assert result.scl_result.nodata_fraction == pytest.approx(0.80, abs=1e-4)
    assert result.status == "unavailable_cloudy"


def test_tracemalloc_2500ha_parcel_ram_cap_and_oversized_window_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulated 2,500 ha UTM parcel (5000m x 5000m -> 500 x 500 px at 10 m)
    parcel_geojson, transform_10m, crs = _utm_parcel_and_transform(
        width_10m=540,
        height_10m=540,
    )
    transform_20m = from_origin(transform_10m.c, transform_10m.f, 20.0, 20.0)

    b08 = np.full((540, 540), 5000, dtype=np.uint16)
    b04 = np.full((540, 540), 2000, dtype=np.uint16)
    b02 = np.full((540, 540), 1500, dtype=np.uint16)
    b05 = np.full((270, 270), 2500, dtype=np.uint16)
    b11 = np.full((270, 270), 3000, dtype=np.uint16)
    scl = np.full((270, 270), 4, dtype=np.uint8)

    hrefs = {
        "B02": _write_geotiff(tmp_path / "B02_2500.tif", b02, transform=transform_10m, crs=crs),
        "B04": _write_geotiff(tmp_path / "B04_2500.tif", b04, transform=transform_10m, crs=crs),
        "B08": _write_geotiff(tmp_path / "B08_2500.tif", b08, transform=transform_10m, crs=crs),
        "B05": _write_geotiff(tmp_path / "B05_2500.tif", b05, transform=transform_20m, crs=crs),
        "B11": _write_geotiff(tmp_path / "B11_2500.tif", b11, transform=transform_20m, crs=crs),
        "SCL": _write_geotiff(tmp_path / "SCL_2500.tif", scl, transform=transform_20m, crs=crs, nodata=0),
    }

    tracemalloc.start()
    try:
        encoded_count = 0

        def _encode_one(summary: raster_indices.ComputedIndexResult, out_crs: CRS, out_tf: Affine) -> None:
            nonlocal encoded_count
            cog = encode_masked_cog_bytes(
                summary.array,
                transform=out_tf,
                crs=out_crs,
                index_code=summary.index_code,
            )
            webp = encode_overlay_webp_bytes(
                summary.array,
                src_transform=out_tf,
                src_crs=out_crs,
                index_code=summary.index_code,
            )
            assert cog.byte_size > 0 and webp.byte_size > 0
            encoded_count += 2

        result = process_sentinel2_scene(
            parcel_geojson,
            hrefs,
            processing_baseline="05.11",
            on_index_ready=_encode_one,
        )
        _current, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert result.status == "ready"
    assert encoded_count == 8
    assert peak_bytes < 120 * 1024 * 1024, f"Peak Python memory exceeded 120 MB: {peak_bytes}"

    # Verify oversized-window guard downsamples cleanly and records output_resolution_m
    monkeypatch.setattr(raster_indices, "MAX_WINDOW_PIXELS", 40_000)
    downsampled = process_sentinel2_scene(
        parcel_geojson,
        hrefs,
        processing_baseline="05.11",
    )
    assert downsampled.status == "ready"
    assert downsampled.output_resolution_m >= 30
    ndvi_ds = downsampled.indices["ndvi"]
    assert ndvi_ds.output_resolution_m == downsampled.output_resolution_m
    assert ndvi_ds.resampling_method == f"bilinear_{downsampled.output_resolution_m}m"
    assert ndvi_ds.array.shape[0] * ndvi_ds.array.shape[1] <= 40_000
