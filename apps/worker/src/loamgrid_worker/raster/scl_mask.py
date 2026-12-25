# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

SCL_MASK_VERSION = "scl-mask-v1.0"
SCL_EXCLUDED_CLASSES: tuple[int, ...] = (0, 1, 3, 8, 9, 10, 11)
SCL_CLOUD_SHADOW_CLASSES: tuple[int, ...] = (3, 8, 9, 10, 11)
SCL_NODATA_CLASSES: tuple[int, ...] = (0, 1)

_BASELINE_NUM_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)")


@dataclass(frozen=True, slots=True)
class SclMaskResult:
    """Parcel-clipped Sentinel-2 Scene Classification Layer (SCL) quality summary."""

    total_parcel_pixels: int
    valid_parcel_pixels: int
    valid_pixel_fraction: float
    cloud_shadow_fraction: float
    nodata_fraction: float
    valid_mask: npt.NDArray[np.bool_]


def parse_processing_baseline_version(processing_baseline: str | None) -> float | None:
    """Parse Sentinel-2 processing baseline string (e.g. '04.00', 'N0511', '05.11') to float."""
    if not processing_baseline:
        return None
    cleaned = processing_baseline.strip().lstrip("Nn")
    if cleaned.isdigit() and len(cleaned) == 4:
        return float(f"{cleaned[:2]}.{cleaned[2:]}")
    match = _BASELINE_NUM_RE.search(cleaned)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def scale_s2_reflectance(
    raw_dn: npt.NDArray[Any],
    processing_baseline: str | None,
    band_scale: float | None = None,
    band_offset: float | None = None,
) -> npt.NDArray[np.float32]:
    """Convert Sentinel-2 L2A DN integers into surface reflectance in [0.0, 1.0].

    Applies STAC `raster:bands` scale/offset when provided; otherwise applies
    ESA Processing Baseline 04.00+ (-1000 DN offset / 10000) when baseline >= 4.0,
    or DN / 10000 for pre-04.00 scenes. DN == 0 is treated as NoData (np.nan).
    """
    arr = np.asarray(raw_dn, dtype=np.float32)
    nodata_mask = np.isnan(arr) | (arr == 0.0)

    if band_scale is not None and band_offset is not None:
        scaled = arr * np.float32(band_scale) + np.float32(band_offset)
    elif band_scale is not None:
        scaled = arr * np.float32(band_scale)
    else:
        baseline_ver = parse_processing_baseline_version(processing_baseline)
        if baseline_ver is not None and baseline_ver >= 4.0:
            scaled = (arr - np.float32(1000.0)) / np.float32(10000.0)
        else:
            scaled = arr / np.float32(10000.0)

    scaled = np.clip(scaled, np.float32(0.0), np.float32(1.0))
    scaled = np.where(nodata_mask, np.float32(np.nan), scaled)
    return scaled.astype(np.float32, copy=False)


def compute_scl_parcel_mask(
    scl_array: npt.NDArray[Any],
    parcel_footprint_mask: npt.NDArray[np.bool_],
) -> SclMaskResult:
    """Evaluate SCL cloud/shadow/nodata fractions strictly inside the parcel footprint."""
    footprint = np.asarray(parcel_footprint_mask, dtype=np.bool_)
    scl = np.asarray(scl_array)
    if scl.shape != footprint.shape:
        raise ValueError(
            f"SCL array shape {scl.shape} does not match parcel footprint shape {footprint.shape}."
        )

    total_px = int(np.count_nonzero(footprint))
    if total_px == 0:
        empty_mask = np.zeros_like(footprint, dtype=np.bool_)
        return SclMaskResult(
            total_parcel_pixels=0,
            valid_parcel_pixels=0,
            valid_pixel_fraction=0.0,
            cloud_shadow_fraction=0.0,
            nodata_fraction=0.0,
            valid_mask=empty_mask,
        )

    cloud_shadow_mask = np.isin(scl, SCL_CLOUD_SHADOW_CLASSES)
    nodata_mask = np.isin(scl, SCL_NODATA_CLASSES)
    excluded_mask = np.isin(scl, SCL_EXCLUDED_CLASSES)

    valid_mask = footprint & (~excluded_mask)
    valid_px = int(np.count_nonzero(valid_mask))
    cloud_shadow_px = int(np.count_nonzero(footprint & cloud_shadow_mask))
    nodata_px = int(np.count_nonzero(footprint & nodata_mask))

    return SclMaskResult(
        total_parcel_pixels=total_px,
        valid_parcel_pixels=valid_px,
        valid_pixel_fraction=round(valid_px / total_px, 6),
        cloud_shadow_fraction=round(cloud_shadow_px / total_px, 6),
        nodata_fraction=round(nodata_px / total_px, 6),
        valid_mask=valid_mask,
    )
