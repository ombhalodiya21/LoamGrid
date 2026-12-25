# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from affine import Affine
from PIL import Image
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.transform import array_bounds
from rasterio.warp import calculate_default_transform, reproject, transform_bounds

from loamgrid_worker.raster.indices import SpectralCode

COLOR_RAMP_VERSION = "daylight-ramp-v1.0"
COG_NODATA_VALUE = -9999.0


@dataclass(frozen=True, slots=True)
class EncodedRasterAsset:
    """In-memory encoded COG or WebP raster asset ready for StorageAdapter upload."""

    content: bytes
    mime_type: str
    byte_size: int
    sha256_checksum: str
    crs_epsg: int
    bounds_wgs84: list[float]
    width_px: int
    height_px: int
    nodata_value: float | None
    color_ramp_version: str | None


_COLOR_RAMPS: dict[
    SpectralCode,
    tuple[list[float], list[tuple[int, int, int]]],
] = {
    "ndvi": (
        [-0.20, 0.20, 0.50, 0.85],
        [
            (0xC8, 0x5A, 0x32),  # #C85A32 clay
            (0xEA, 0xB3, 0x08),  # #EAB308 ochre
            (0x84, 0xCC, 0x16),  # #84CC16 sage-lime
            (0x15, 0x80, 0x3D),  # #15803D chlorophyll
        ],
    ),
    "ndmi": (
        [-0.40, 0.00, 0.25, 0.60],
        [
            (0xD9, 0x77, 0x06),  # #D97706 dry amber
            (0xE5, 0xE7, 0xEB),  # #E5E7EB neutral
            (0x02, 0x84, 0xC7),  # #0284C7 sky
            (0x1E, 0x3A, 0x8A),  # #1E3A8A cobalt
        ],
    ),
    "evi": (
        [-0.20, 0.15, 0.40, 0.75],
        [
            (0xB4, 0x53, 0x09),  # #B45309
            (0xFA, 0xCC, 0x15),  # #FACC15
            (0x65, 0xA3, 0x0D),  # #65A30D
            (0x16, 0x65, 0x34),  # #166534
        ],
    ),
    "ndre": (
        [-0.20, 0.15, 0.40, 0.75],
        [
            (0xB4, 0x53, 0x09),  # #B45309
            (0xFA, 0xCC, 0x15),  # #FACC15
            (0x65, 0xA3, 0x0D),  # #65A30D
            (0x16, 0x65, 0x34),  # #166534
        ],
    ),
}


def _colorize_rgba(
    values: npt.NDArray[np.float32],
    index_code: SpectralCode,
) -> npt.NDArray[np.uint8]:
    stops, palette = _COLOR_RAMPS[index_code]
    height, width = values.shape
    rgba = np.zeros((height, width, 4), dtype=np.uint8)

    finite_mask = np.isfinite(values)
    if not np.any(finite_mask):
        return rgba

    valid_vals = values[finite_mask]
    stop_arr = np.asarray(stops, dtype=np.float32)
    r_stops = np.asarray([rgb[0] for rgb in palette], dtype=np.float32)
    g_stops = np.asarray([rgb[1] for rgb in palette], dtype=np.float32)
    b_stops = np.asarray([rgb[2] for rgb in palette], dtype=np.float32)

    r = np.clip(np.interp(valid_vals, stop_arr, r_stops), 0, 255).astype(np.uint8)
    g = np.clip(np.interp(valid_vals, stop_arr, g_stops), 0, 255).astype(np.uint8)
    b = np.clip(np.interp(valid_vals, stop_arr, b_stops), 0, 255).astype(np.uint8)

    rgba[finite_mask, 0] = r
    rgba[finite_mask, 1] = g
    rgba[finite_mask, 2] = b
    rgba[finite_mask, 3] = 255
    return rgba


def encode_masked_cog_bytes(
    index_array: npt.NDArray[np.float32],
    *,
    transform: Affine,
    crs: CRS,
    index_code: SpectralCode,
) -> EncodedRasterAsset:
    """Encode a parcel-masked Float32 GeoTIFF with DEFLATE tiling and WGS84 bounds."""
    height, width = index_array.shape
    filled = np.where(np.isfinite(index_array), index_array, np.float32(COG_NODATA_VALUE)).astype(
        np.float32,
        copy=False,
    )

    left, bottom, right, top = array_bounds(height, width, transform)
    bounds_wgs84 = [
        round(float(coord), 7)
        for coord in transform_bounds(crs, "EPSG:4326", left, bottom, right, top, densify_pts=21)
    ]

    block_x = min(256, max(16, ((width + 15) // 16) * 16))
    block_y = min(256, max(16, ((height + 15) // 16) * 16))

    with MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff",
            height=height,
            width=width,
            count=1,
            dtype="float32",
            crs=crs,
            transform=transform,
            nodata=COG_NODATA_VALUE,
            tiled=True,
            blockxsize=block_x,
            blockysize=block_y,
            compress="DEFLATE",
        ) as dst:
            dst.write(filled, 1)
            del filled
            dst.update_tags(1, index_code=index_code.upper())
            if width >= 64 and height >= 64:
                dst.build_overviews([2], Resampling.average)
                dst.update_tags(ns="rio_overview", resampling="average")
        payload = memfile.read()

    epsg = crs.to_epsg() or 4326
    checksum = hashlib.sha256(payload).hexdigest()
    return EncodedRasterAsset(
        content=payload,
        mime_type="image/tiff; application=geotiff; profile=cloud-optimized",
        byte_size=len(payload),
        sha256_checksum=checksum,
        crs_epsg=int(epsg),
        bounds_wgs84=bounds_wgs84,
        width_px=width,
        height_px=height,
        nodata_value=COG_NODATA_VALUE,
        color_ramp_version=None,
    )


def encode_overlay_webp_bytes(
    index_array: npt.NDArray[np.float32],
    *,
    src_transform: Affine,
    src_crs: CRS,
    index_code: SpectralCode,
) -> EncodedRasterAsset:
    """Warp clipped index into EPSG:3857 and encode transparent RGBA WebP for MapLibre."""
    src_height, src_width = index_array.shape
    src_left, src_bottom, src_right, src_top = array_bounds(src_height, src_width, src_transform)

    dst_crs = CRS.from_epsg(3857)
    dst_transform, dst_width, dst_height = calculate_default_transform(
        src_crs,
        dst_crs,
        src_width,
        src_height,
        src_left,
        src_bottom,
        src_right,
        src_top,
    )
    dst_width = max(1, int(dst_width))
    dst_height = max(1, int(dst_height))

    dst_array = np.full((dst_height, dst_width), np.float32(np.nan), dtype=np.float32)
    reproject(
        source=np.asarray(index_array, dtype=np.float32),
        destination=dst_array,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=np.nan,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        dst_nodata=np.nan,
        resampling=Resampling.nearest,
    )

    dst_left, dst_bottom, dst_right, dst_top = array_bounds(dst_height, dst_width, dst_transform)
    bounds_wgs84 = [
        round(float(coord), 7)
        for coord in transform_bounds(
            dst_crs,
            "EPSG:4326",
            dst_left,
            dst_bottom,
            dst_right,
            dst_top,
            densify_pts=21,
        )
    ]

    rgba = _colorize_rgba(dst_array, index_code)
    del dst_array
    img = Image.fromarray(rgba, mode="RGBA")
    del rgba
    buf = io.BytesIO()
    img.save(buf, format="WEBP", lossless=True, method=4)
    img.close()
    payload = buf.getvalue()
    buf.close()

    checksum = hashlib.sha256(payload).hexdigest()
    return EncodedRasterAsset(
        content=payload,
        mime_type="image/webp",
        byte_size=len(payload),
        sha256_checksum=checksum,
        crs_epsg=3857,
        bounds_wgs84=bounds_wgs84,
        width_px=dst_width,
        height_px=dst_height,
        nodata_value=None,
        color_ramp_version=COLOR_RAMP_VERSION,
    )
