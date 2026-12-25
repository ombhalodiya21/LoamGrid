# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import numpy.typing as npt
import pyproj
import rasterio
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.features import bounds as geom_bounds
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window
from rasterio.windows import from_bounds as window_from_bounds

from loamgrid_worker.raster.scl_mask import (
    SCL_MASK_VERSION,
    SclMaskResult,
    compute_scl_parcel_mask,
    scale_s2_reflectance,
)

SpectralCode = Literal["ndvi", "ndmi", "evi", "ndre"]
MAX_WINDOW_PIXELS = 4_000_000


@dataclass(frozen=True, slots=True)
class SpectralIndexSpec:
    """Metadata describing a Sentinel-2 spectral index calculation."""

    code: SpectralCode
    native_resolution_m: int
    resampling_method: str
    method_version: str


INDEX_SPECS: dict[SpectralCode, SpectralIndexSpec] = {
    "ndvi": SpectralIndexSpec(
        code="ndvi",
        native_resolution_m=10,
        resampling_method="native_10m",
        method_version="ndvi-scl-v1.0.0",
    ),
    "ndmi": SpectralIndexSpec(
        code="ndmi",
        native_resolution_m=20,
        resampling_method="bilinear",
        method_version="ndmi-scl-v1.0.0",
    ),
    "evi": SpectralIndexSpec(
        code="evi",
        native_resolution_m=10,
        resampling_method="native_10m",
        method_version="evi-scl-v1.0.0",
    ),
    "ndre": SpectralIndexSpec(
        code="ndre",
        native_resolution_m=20,
        resampling_method="bilinear",
        method_version="ndre-scl-v1.0.0",
    ),
}


@dataclass(slots=True)
class ComputedIndexResult:
    """Computed Float32 raster array and zonal summary statistics for one spectral index."""

    index_code: SpectralCode
    native_resolution_m: int
    output_resolution_m: int
    resampling_method: str
    method_version: str
    valid_pixel_count: int
    valid_pixel_fraction: float
    array: npt.NDArray[np.float32]
    mean_value: float
    median_value: float
    std_value: float
    min_value: float
    max_value: float
    p10_value: float
    p25_value: float
    p75_value: float
    p90_value: float


@dataclass(slots=True)
class ProcessedSceneResult:
    """Windowed Sentinel-2 scene evaluation result for a single parcel."""

    status: Literal["ready", "unavailable_cloudy"]
    scl_mask_version: str
    scl_result: SclMaskResult
    crs: CRS | None
    transform: Affine | None
    output_resolution_m: int
    indices: dict[SpectralCode, ComputedIndexResult]
    unavailable_reason: str | None = None


def _reproject_geojson_to_crs(
    geojson_geom: Mapping[str, Any],
    dst_crs: CRS,
) -> dict[str, Any]:
    transformer = pyproj.Transformer.from_crs("EPSG:4326", dst_crs, always_xy=True)

    def _transform_coords(coords: Any) -> Any:
        if isinstance(coords, (list, tuple)) and coords and isinstance(coords[0], (int, float)):
            x, y = transformer.transform(float(coords[0]), float(coords[1]))
            return [x, y]
        return [_transform_coords(item) for item in coords]

    return {
        "type": geojson_geom["type"],
        "coordinates": _transform_coords(geojson_geom["coordinates"]),
    }


def _read_window_aligned(
    href: str,
    *,
    dst_crs: CRS,
    dst_transform: Affine,
    width: int,
    height: int,
    resampling: Resampling,
) -> npt.NDArray[np.float32]:
    with (
        rasterio.open(href) as src,
        WarpedVRT(
            src,
            crs=dst_crs,
            transform=dst_transform,
            width=width,
            height=height,
            resampling=resampling,
            src_nodata=float(src.nodata) if src.nodata is not None else 0.0,
            nodata=0.0,
        ) as vrt,
    ):
        data = np.asarray(vrt.read(1), dtype=np.float32)
        if src.nodata is not None:
            data = np.where(data == np.float32(src.nodata), np.float32(np.nan), data)
        return np.asarray(data, dtype=np.float32)


def _read_scl_aligned(
    href: str,
    *,
    dst_crs: CRS,
    dst_transform: Affine,
    width: int,
    height: int,
) -> npt.NDArray[np.int16]:
    with (
        rasterio.open(href) as src,
        WarpedVRT(
            src,
            crs=dst_crs,
            transform=dst_transform,
            width=width,
            height=height,
            resampling=Resampling.nearest,
            src_nodata=int(src.nodata) if src.nodata is not None else 0,
            nodata=0,
        ) as vrt,
    ):
        return np.asarray(vrt.read(1), dtype=np.int16)


def _compute_masked_ratio(
    numerator: npt.NDArray[np.float32],
    denominator: npt.NDArray[np.float32],
    valid_mask: npt.NDArray[np.bool_],
) -> npt.NDArray[np.float32]:
    out = np.full(numerator.shape, np.float32(np.nan), dtype=np.float32)
    usable = (
        valid_mask
        & np.isfinite(numerator)
        & np.isfinite(denominator)
        & (np.abs(denominator) >= np.float32(1e-6))
    )
    out[usable] = np.clip(numerator[usable] / denominator[usable], np.float32(-1.0), np.float32(1.0))
    return out


def _effective_resampling_method(
    spec: SpectralIndexSpec,
    *,
    output_resolution_m: int,
    downsample_factor: int,
) -> str:
    if downsample_factor <= 1:
        return spec.resampling_method
    if spec.native_resolution_m == 20 and output_resolution_m <= 20:
        return "bilinear"
    return f"bilinear_{output_resolution_m}m"


def _summarize_index(
    spec: SpectralIndexSpec,
    arr: npt.NDArray[np.float32],
    total_parcel_pixels: int,
    *,
    output_resolution_m: int,
    downsample_factor: int,
) -> ComputedIndexResult | None:
    finite_vals = arr[np.isfinite(arr)]
    valid_count = int(finite_vals.size)
    if valid_count == 0 or total_parcel_pixels == 0:
        return None
    p10, p25, p50, p75, p90 = np.percentile(finite_vals, [10, 25, 50, 75, 90])
    return ComputedIndexResult(
        index_code=spec.code,
        native_resolution_m=spec.native_resolution_m,
        output_resolution_m=output_resolution_m,
        resampling_method=_effective_resampling_method(
            spec,
            output_resolution_m=output_resolution_m,
            downsample_factor=downsample_factor,
        ),
        method_version=spec.method_version,
        valid_pixel_count=valid_count,
        valid_pixel_fraction=round(valid_count / total_parcel_pixels, 6),
        array=arr,
        mean_value=round(float(np.mean(finite_vals)), 6),
        median_value=round(float(p50), 6),
        std_value=round(float(np.std(finite_vals)), 6),
        min_value=round(float(np.min(finite_vals)), 6),
        max_value=round(float(np.max(finite_vals)), 6),
        p10_value=round(float(p10), 6),
        p25_value=round(float(p25), 6),
        p75_value=round(float(p75), 6),
        p90_value=round(float(p90), 6),
    )


def process_sentinel2_scene(
    parcel_geojson: Mapping[str, Any],
    band_hrefs: Mapping[str, str],
    *,
    processing_baseline: str | None = None,
    band_raster_meta: Mapping[str, tuple[float | None, float | None]] | None = None,
    min_valid_fraction: float = 0.50,
    on_index_ready: Callable[[ComputedIndexResult, CRS, Affine], None] | None = None,
) -> ProcessedSceneResult:
    """Process only the parcel-clipped window of Sentinel-2 L2A bands into masked indices."""
    required_bands = ("B02", "B04", "B05", "B08", "B11", "SCL")
    missing = [b for b in required_bands if not band_hrefs.get(b)]
    if missing:
        raise ValueError(f"Missing required Sentinel-2 band hrefs: {', '.join(missing)}")

    gdal_env: dict[str, Any] = {
        "GDAL_CACHEMAX": 64,
        "VSI_CACHE": True,
        "VSI_CACHE_SIZE": 16777216,
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff,.TIFF",
        "GDAL_HTTP_TIMEOUT": "25",
    }

    meta = band_raster_meta or {}

    with rasterio.Env(**gdal_env):
        with rasterio.open(band_hrefs["B08"]) as b08_src:
            if b08_src.crs is None:
                raise ValueError("Reference band B08 does not define a CRS.")
            ref_crs = b08_src.crs
            parcel_utm = _reproject_geojson_to_crs(parcel_geojson, ref_crs)
            minx, miny, maxx, maxy = geom_bounds(parcel_utm)

            raw_win = window_from_bounds(minx, miny, maxx, maxy, transform=b08_src.transform)
            padded = Window(
                col_off=raw_win.col_off - 2,
                row_off=raw_win.row_off - 2,
                width=raw_win.width + 4,
                height=raw_win.height + 4,
            )
            target_win = padded.round_offsets(op="floor").round_lengths(op="ceil")
            full_window = Window(0, 0, b08_src.width, b08_src.height)
            overlap_win = target_win.intersection(full_window)

            if int(overlap_win.width) <= 0 or int(overlap_win.height) <= 0:
                raise ValueError("Parcel boundary does not overlap reference B08 tile extent.")

            raw_width = int(target_win.width)
            raw_height = int(target_win.height)
            if raw_width <= 0 or raw_height <= 0:
                raise ValueError("Parcel boundary produces empty raster window.")

            downsample_factor = 1
            win_width = raw_width
            win_height = raw_height
            if raw_width * raw_height > MAX_WINDOW_PIXELS:
                downsample_factor = max(
                    2, math.ceil(math.sqrt((raw_width * raw_height) / MAX_WINDOW_PIXELS))
                )
                win_width = max(1, math.ceil(raw_width / downsample_factor))
                win_height = max(1, math.ceil(raw_height / downsample_factor))
                while win_width * win_height > MAX_WINDOW_PIXELS:
                    downsample_factor += 1
                    win_width = max(1, math.ceil(raw_width / downsample_factor))
                    win_height = max(1, math.ceil(raw_height / downsample_factor))

            base_res_m = max(1, int(round(abs(float(b08_src.transform.a)))))
            output_resolution_m = base_res_m * downsample_factor
            base_win_transform = b08_src.window_transform(target_win)
            win_transform = (
                base_win_transform @ Affine.scale(raw_width / win_width, raw_height / win_height)
                if downsample_factor > 1
                else base_win_transform
            )

            out_shape = (win_height, win_width)
            footprint_mask = geometry_mask(
                [parcel_utm],
                out_shape=out_shape,
                transform=win_transform,
                invert=True,
                all_touched=False,
            )
            if int(np.count_nonzero(footprint_mask)) == 0:
                footprint_mask = geometry_mask(
                    [parcel_utm],
                    out_shape=out_shape,
                    transform=win_transform,
                    invert=True,
                    all_touched=True,
                )

            scl_raw = _read_scl_aligned(
                band_hrefs["SCL"],
                dst_crs=ref_crs,
                dst_transform=win_transform,
                width=win_width,
                height=win_height,
            )
            scl_res = compute_scl_parcel_mask(scl_raw, footprint_mask)
            del scl_raw, footprint_mask

            if scl_res.valid_parcel_pixels == 0 or scl_res.valid_pixel_fraction < min_valid_fraction:
                pct_valid = scl_res.valid_pixel_fraction * 100.0
                pct_min = min_valid_fraction * 100.0
                pct_cloud = scl_res.cloud_shadow_fraction * 100.0
                return ProcessedSceneResult(
                    status="unavailable_cloudy",
                    scl_mask_version=SCL_MASK_VERSION,
                    scl_result=scl_res,
                    crs=ref_crs,
                    transform=win_transform,
                    output_resolution_m=output_resolution_m,
                    indices={},
                    unavailable_reason=(
                        f"Valid parcel pixels {pct_valid:.1f}% below {pct_min:.0f}% threshold "
                        f"({pct_cloud:.1f}% cloud/shadow masked by {SCL_MASK_VERSION})."
                    ),
                )

            b08_raw = b08_src.read(
                1,
                window=target_win,
                out_shape=out_shape,
                boundless=True,
                fill_value=0,
                resampling=Resampling.bilinear,
            ).astype(np.float32, copy=False)
            if b08_src.nodata is not None:
                b08_raw = np.where(
                    b08_raw == np.float32(b08_src.nodata), np.float32(np.nan), b08_raw
                )

        b08 = scale_s2_reflectance(b08_raw, processing_baseline, *meta.get("B08", (None, None)))
        del b08_raw
        valid = scl_res.valid_mask
        summaries: dict[SpectralCode, ComputedIndexResult] = {}

        def _emit(code: SpectralCode, arr: npt.NDArray[np.float32]) -> None:
            summary = _summarize_index(
                INDEX_SPECS[code],
                arr,
                scl_res.total_parcel_pixels,
                output_resolution_m=output_resolution_m,
                downsample_factor=downsample_factor,
            )
            if summary is None:
                return
            if on_index_ready is not None:
                on_index_ready(summary, ref_crs, win_transform)
                summary.array = np.empty((0, 0), dtype=np.float32)
            summaries[code] = summary

        # Process one index at a time, releasing companion bands and temporary arrays immediately
        b04_raw = _read_window_aligned(
            band_hrefs["B04"],
            dst_crs=ref_crs,
            dst_transform=win_transform,
            width=win_width,
            height=win_height,
            resampling=Resampling.bilinear,
        )
        b04 = scale_s2_reflectance(b04_raw, processing_baseline, *meta.get("B04", (None, None)))
        del b04_raw

        ndvi_arr = _compute_masked_ratio(b08 - b04, b08 + b04, valid)
        _emit("ndvi", ndvi_arr)
        del ndvi_arr

        b11_raw = _read_window_aligned(
            band_hrefs["B11"],
            dst_crs=ref_crs,
            dst_transform=win_transform,
            width=win_width,
            height=win_height,
            resampling=Resampling.bilinear,
        )
        b11 = scale_s2_reflectance(b11_raw, processing_baseline, *meta.get("B11", (None, None)))
        del b11_raw
        ndmi_arr = _compute_masked_ratio(b08 - b11, b08 + b11, valid)
        del b11
        _emit("ndmi", ndmi_arr)
        del ndmi_arr

        b02_raw = _read_window_aligned(
            band_hrefs["B02"],
            dst_crs=ref_crs,
            dst_transform=win_transform,
            width=win_width,
            height=win_height,
            resampling=Resampling.bilinear,
        )
        b02 = scale_s2_reflectance(b02_raw, processing_baseline, *meta.get("B02", (None, None)))
        del b02_raw
        evi_arr = _compute_masked_ratio(
            np.float32(2.5) * (b08 - b04),
            b08 + np.float32(6.0) * b04 - np.float32(7.5) * b02 + np.float32(1.0),
            valid,
        )
        del b02, b04
        _emit("evi", evi_arr)
        del evi_arr

        b05_raw = _read_window_aligned(
            band_hrefs["B05"],
            dst_crs=ref_crs,
            dst_transform=win_transform,
            width=win_width,
            height=win_height,
            resampling=Resampling.bilinear,
        )
        b05 = scale_s2_reflectance(b05_raw, processing_baseline, *meta.get("B05", (None, None)))
        del b05_raw
        ndre_arr = _compute_masked_ratio(b08 - b05, b08 + b05, valid)
        del b05, b08
        _emit("ndre", ndre_arr)
        del ndre_arr

    if not summaries:
        return ProcessedSceneResult(
            status="unavailable_cloudy",
            scl_mask_version=SCL_MASK_VERSION,
            scl_result=scl_res,
            crs=ref_crs,
            transform=win_transform,
            output_resolution_m=output_resolution_m,
            indices={},
            unavailable_reason="No finite valid surface reflectance pixels inside parcel after SCL masking.",
        )

    return ProcessedSceneResult(
        status="ready",
        scl_mask_version=SCL_MASK_VERSION,
        scl_result=scl_res,
        crs=ref_crs,
        transform=win_transform,
        output_resolution_m=output_resolution_m,
        indices=summaries,
    )
