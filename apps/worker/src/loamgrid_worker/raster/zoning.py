# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyproj
import rasterio
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.features import shapes as raster_shapes
from rasterio.io import MemoryFile
from rasterio.warp import reproject

from loamgrid_core.zones.validation import canonical_index_codes

MAX_ZONING_PIXELS = 1_500_000
INSUFFICIENT_VARIANCE_MSG = (
    "Insufficient spectral variance across parcel to separate distinct management zones"
)


class InsufficientVarianceError(RuntimeError):
    """Raised when parcel pixels lack variance or count for k-means clustering."""


@dataclass(frozen=True, slots=True)
class SceneCogInput:
    """Input Sentinel-2 scene COGs for multi-date management zone clustering."""

    scene_id: str
    stac_item_id: str
    acquired_at: datetime
    cogs_by_index: Mapping[str, bytes | str | Path]


@dataclass(slots=True)
class TemporalCompositeResult:
    """Aligned temporal median composite and standardized feature matrix."""

    crs: CRS
    transform: Affine
    width: int
    height: int
    output_resolution_m: int
    valid_mask: npt.NDArray[np.bool_]
    valid_composite_pixel_fraction: float
    index_grids: dict[str, npt.NDArray[np.float32]]
    feature_matrix: npt.NDArray[np.float32]
    raw_primary: npt.NDArray[np.float32]


@dataclass(frozen=True, slots=True)
class VectorizedZone:
    """Vectorized WGS84 MultiPolygon zone and per-index spectral statistics."""

    zone_rank: int
    pixel_count: int
    geometry_geojson: dict[str, Any]
    primary_index_mean: float | None
    primary_index_std: float | None
    primary_index_p10: float | None
    primary_index_p90: float | None
    index_stats: dict[str, dict[str, float]]


def _open_cog_source(source: bytes | str | Path) -> tuple[MemoryFile | None, rasterio.DatasetReader]:
    if isinstance(source, (bytes, bytearray, memoryview)):
        mem = MemoryFile(bytes(source))
        return mem, mem.open()
    return None, rasterio.open(source)


def _read_cog_aligned(
    source: bytes | str | Path,
    *,
    ref_crs: CRS,
    ref_transform: Affine,
    ref_width: int,
    ref_height: int,
) -> npt.NDArray[np.float32]:
    mem, src = _open_cog_source(source)
    try:
        if src.crs is None:
            raise ValueError("Input COG is missing CRS metadata.")
        raw = np.asarray(src.read(1), dtype=np.float32)
        invalid_mask = ~np.isfinite(raw) | (raw == np.float32(-9999.0))
        if src.nodata is not None:
            invalid_mask |= raw == np.float32(src.nodata)

        if (
            src.crs == ref_crs
            and src.transform == ref_transform
            and src.width == ref_width
            and src.height == ref_height
        ):
            raw[invalid_mask] = np.float32(np.nan)
            return raw

        raw_nodata = raw.copy()
        raw_nodata[invalid_mask] = np.float32(-9999.0)
        dst = np.full((ref_height, ref_width), np.float32(np.nan), dtype=np.float32)
        reproject(
            source=raw_nodata,
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=-9999.0,
            dst_transform=ref_transform,
            dst_crs=ref_crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        del raw, raw_nodata, invalid_mask
        dst[(~np.isfinite(dst)) | (dst == np.float32(-9999.0))] = np.float32(np.nan)
        return dst
    finally:
        src.close()
        if mem is not None:
            mem.close()


def _select_reference_grid(
    scenes: Sequence[SceneCogInput],
    normalized_codes: Sequence[str],
) -> tuple[CRS, Affine, int, int]:
    """Select the highest-resolution (tie-breaking newest) scene COG as reference UTM grid."""
    primary_code = normalized_codes[0]
    best_key: tuple[float, int, float] | None = None
    best_grid: tuple[CRS, Affine, int, int] | None = None

    for scene in scenes:
        for code in normalized_codes:
            src_item = scene.cogs_by_index.get(code)
            if src_item is None:
                continue
            mem, src = _open_cog_source(src_item)
            try:
                if src.crs is None:
                    raise ValueError(f"Scene {scene.stac_item_id} COG ({code}) is missing CRS.")
                px_area = abs(float(src.transform.a) * float(src.transform.e))
                # Prefer finest pixel resolution, then primary index, then newest acquisition
                candidate_key = (
                    round(px_area, 6),
                    0 if code == primary_code else 1,
                    -scene.acquired_at.timestamp(),
                )
                if best_key is None or candidate_key < best_key:
                    best_key = candidate_key
                    best_grid = (src.crs, src.transform, int(src.width), int(src.height))
            finally:
                src.close()
                if mem is not None:
                    mem.close()

    if best_grid is None:
        raise ValueError("No valid COG inputs found to determine reference grid.")

    ref_crs, ref_transform, ref_width, ref_height = best_grid
    total_pixels = ref_width * ref_height
    if total_pixels > MAX_ZONING_PIXELS:
        scale = math.sqrt(total_pixels / MAX_ZONING_PIXELS)
        new_w = max(1, int(math.floor(ref_width / scale)))
        new_h = max(1, int(math.floor(ref_height / scale)))
        ref_transform = Affine(
            ref_transform.a * (ref_width / new_w),
            ref_transform.b,
            ref_transform.c,
            ref_transform.d,
            ref_transform.e * (ref_height / new_h),
            ref_transform.f,
        )
        ref_width = new_w
        ref_height = new_h

    return ref_crs, ref_transform, ref_width, ref_height


def build_temporal_composite(
    scenes: Sequence[SceneCogInput],
    index_codes: Sequence[str],
    *,
    target_zone_count: int = 3,
) -> TemporalCompositeResult:
    """Align multi-date COGs onto the reference UTM grid and build a temporal median composite."""
    normalized_codes = canonical_index_codes(index_codes)
    if not scenes:
        raise ValueError("At least one scene is required to build a temporal composite.")

    primary_code = normalized_codes[0]

    with rasterio.Env(GDAL_CACHEMAX=64):
        ref_crs, ref_transform, ref_width, ref_height = _select_reference_grid(
            scenes, normalized_codes
        )
        output_resolution_m = max(1, int(round(abs(float(ref_transform.a)))))
        min_obs = max(2, math.ceil(len(scenes) * 0.5))

        parcel_footprint = np.zeros((ref_height, ref_width), dtype=bool)
        combined_valid = np.ones((ref_height, ref_width), dtype=bool)
        index_grids: dict[str, npt.NDArray[np.float32]] = {}

        # Process one spectral index at a time in float32 to bound peak worker RAM
        for code in normalized_codes:
            layers: list[npt.NDArray[np.float32]] = []
            for scene in scenes:
                src_item = scene.cogs_by_index.get(code)
                if src_item is None:
                    raise ValueError(
                        f"Scene {scene.stac_item_id} is missing COG for index {code!r}."
                    )
                layers.append(
                    _read_cog_aligned(
                        src_item,
                        ref_crs=ref_crs,
                        ref_transform=ref_transform,
                        ref_width=ref_width,
                        ref_height=ref_height,
                    )
                )

            stack = np.stack(layers, axis=0).astype(np.float32, copy=False)
            del layers

            obs_count = np.sum(np.isfinite(stack), axis=0)
            parcel_footprint |= obs_count >= 1
            valid_for_code = obs_count >= min_obs
            combined_valid &= valid_for_code

            med_grid = np.full((ref_height, ref_width), np.float32(np.nan), dtype=np.float32)
            if np.any(valid_for_code):
                med_grid[valid_for_code] = np.nanmedian(
                    stack[:, valid_for_code], axis=0
                ).astype(np.float32, copy=False)
            del stack, obs_count, valid_for_code
            index_grids[code] = med_grid

    if len(normalized_codes) > 1:
        for grid in index_grids.values():
            grid[~combined_valid] = np.float32(np.nan)

    footprint_pixels = int(np.count_nonzero(parcel_footprint))
    valid_pixels = int(np.count_nonzero(combined_valid))
    valid_fraction = round(valid_pixels / footprint_pixels, 6) if footprint_pixels > 0 else 0.0

    if valid_pixels < target_zone_count * 4:
        raise InsufficientVarianceError(
            f"Only {valid_pixels} composite pixels met the multi-date observation threshold; "
            f"at least {target_zone_count * 4} pixels are required for {target_zone_count} zones."
        )

    standardized_cols: list[npt.NDArray[np.float32]] = []
    col_stds: list[float] = []

    for code in normalized_codes:
        med_vals = index_grids[code][combined_valid].astype(np.float32, copy=False)
        col_mean = float(np.mean(med_vals))
        col_std = float(np.std(med_vals))
        col_stds.append(col_std)
        if col_std >= 1e-6:
            standardized_cols.append(((med_vals - col_mean) / col_std).astype(np.float32))
        else:
            standardized_cols.append(np.zeros_like(med_vals, dtype=np.float32))

    if all(s < 1e-4 for s in col_stds):
        raise InsufficientVarianceError(INSUFFICIENT_VARIANCE_MSG)

    feature_matrix = np.column_stack(standardized_cols).astype(np.float32, copy=False)
    raw_primary = index_grids[primary_code][combined_valid].astype(np.float32, copy=False)

    return TemporalCompositeResult(
        crs=ref_crs,
        transform=ref_transform,
        width=ref_width,
        height=ref_height,
        output_resolution_m=output_resolution_m,
        valid_mask=combined_valid,
        valid_composite_pixel_fraction=valid_fraction,
        index_grids=index_grids,
        feature_matrix=feature_matrix,
        raw_primary=raw_primary,
    )


def run_deterministic_kmeans(
    features: npt.NDArray[np.float32],
    raw_primary: npt.NDArray[np.float32],
    k: int,
    *,
    max_iter: int = 50,
    tol: float = 1e-4,
) -> npt.NDArray[np.int32]:
    """Run deterministic quantile-seeded pure-NumPy Lloyd k-means (ranks 1..k low->high)."""
    if k < 2 or k > 5:
        raise ValueError(f"Supported zone count k is 2..5, got {k}.")
    n_samples = int(features.shape[0])
    if n_samples < k * 4:
        raise InsufficientVarianceError(
            f"Insufficient valid pixels ({n_samples}) for k={k} clusters."
        )
    if bool(np.all(np.std(features, axis=0) < 1e-4)):
        raise InsufficientVarianceError(INSUFFICIENT_VARIANCE_MSG)

    # Deterministic quantile seeding along primary index
    quantiles = np.linspace(0.5 / k, 1.0 - 0.5 / k, k)
    q_targets = np.quantile(raw_primary, quantiles)
    seed_bins = np.argmin(np.abs(raw_primary[:, None] - q_targets[None, :]), axis=1)

    if all(np.any(seed_bins == c) for c in range(k)):
        centroids = np.vstack(
            [np.mean(features[seed_bins == c], axis=0) for c in range(k)]
        ).astype(np.float32, copy=False)
    else:
        sorted_idx = np.argsort(raw_primary, kind="stable")
        chunks = np.array_split(sorted_idx, k)
        centroids = np.vstack(
            [np.mean(features[ch], axis=0) for ch in chunks]
        ).astype(np.float32, copy=False)

    labels = np.zeros(n_samples, dtype=np.int32)
    for _ in range(max_iter):
        dists = np.sum((features[:, None, :] - centroids[None, :, :]) ** 2, axis=2)
        labels = np.argmin(dists, axis=1).astype(np.int32, copy=False)
        min_dists = dists[np.arange(n_samples), labels]

        # Recover empty clusters deterministically by splitting the farthest sample
        for c in range(k):
            if not np.any(labels == c):
                farthest = int(np.argmax(min_dists))
                labels[farthest] = c
                min_dists[farthest] = 0.0

        new_centroids = np.vstack(
            [np.mean(features[labels == c], axis=0) for c in range(k)]
        ).astype(np.float32, copy=False)

        shift = float(np.max(np.linalg.norm(new_centroids - centroids, axis=1)))
        centroids = new_centroids
        if shift < tol:
            break

    # Relabel deterministically 1..k in ascending order of primary index mean
    cluster_means: list[tuple[float, int]] = []
    for c in range(k):
        mask = labels == c
        mean_val = float(np.mean(raw_primary[mask])) if np.any(mask) else float("inf")
        cluster_means.append((mean_val, c))
    cluster_means.sort(key=lambda item: (item[0], item[1]))

    ranked = np.zeros(n_samples, dtype=np.int32)
    for rank_idx, (_mean_val, orig_cluster) in enumerate(cluster_means, start=1):
        ranked[labels == orig_cluster] = rank_idx
    return ranked


def despeckle_zone_grid(
    zone_grid: npt.NDArray[np.int32],
    primary_grid: npt.NDArray[np.float32],
    *,
    despeckle_passes: int = 2,
    min_zone_pixels: int = 9,
) -> npt.NDArray[np.int32]:
    """Apply pure-NumPy 3x3 majority despeckling and small-region absorption."""
    grid = np.asarray(zone_grid, dtype=np.int32).copy()
    height, width = grid.shape
    valid_mask = grid > 0
    if not np.any(valid_mask):
        return grid

    max_label = int(np.max(grid))

    # Pass 1: Iterative 3x3 strict-majority neighbor filter (count >= 5 of 8 neighbors)
    for _ in range(max(0, int(despeckle_passes))):
        padded = np.pad(grid, pad_width=1, mode="constant", constant_values=0)
        counts = np.zeros((max_label, height, width), dtype=np.uint8)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                if dy == 1 and dx == 1:
                    continue
                sl = padded[dy : dy + height, dx : dx + width]
                for lbl in range(1, max_label + 1):
                    counts[lbl - 1] += sl == lbl
        del padded
        best_idx = np.argmax(counts, axis=0)
        best_count = np.max(counts, axis=0)
        del counts
        majority_label = best_idx + 1

        replace_mask = valid_mask & (grid != majority_label) & (best_count >= 5)
        if not np.any(replace_mask):
            break
        grid[replace_mask] = majority_label[replace_mask]

    # Pass 2: Absorb connected components smaller than min_zone_pixels into most frequent neighbor
    if min_zone_pixels > 1:
        visited = np.zeros((height, width), dtype=bool)
        for r0 in range(height):
            for c0 in range(width):
                lbl = int(grid[r0, c0])
                if lbl <= 0 or visited[r0, c0]:
                    continue

                comp: list[tuple[int, int]] = []
                neighbor_counts: Counter[int] = Counter()
                queue: deque[tuple[int, int]] = deque([(r0, c0)])
                visited[r0, c0] = True

                while queue:
                    r, c = queue.popleft()
                    comp.append((r, c))
                    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < height and 0 <= nc < width:
                            nlbl = int(grid[nr, nc])
                            if nlbl == lbl:
                                if not visited[nr, nc]:
                                    visited[nr, nc] = True
                                    queue.append((nr, nc))
                            elif nlbl > 0:
                                neighbor_counts[nlbl] += 1

                if len(comp) < min_zone_pixels and neighbor_counts:
                    # Deterministic tie-break: highest count, then lowest label id
                    target_lbl = min(
                        neighbor_counts.items(),
                        key=lambda kv: (-kv[1], kv[0]),
                    )[0]
                    for pr, pc in comp:
                        grid[pr, pc] = target_lbl

    # Re-rank surviving non-empty labels consecutively 1..actual_k (low -> high primary mean)
    surviving = sorted(int(v) for v in np.unique(grid) if v > 0)
    if not surviving:
        return grid

    label_means: list[tuple[float, int]] = []
    for lbl in surviving:
        mask = (grid == lbl) & np.isfinite(primary_grid)
        mean_val = float(np.mean(primary_grid[mask])) if np.any(mask) else float("inf")
        label_means.append((mean_val, lbl))
    label_means.sort(key=lambda item: (item[0], item[1]))

    remapped = np.zeros_like(grid, dtype=np.int32)
    for new_rank, (_mean_val, old_lbl) in enumerate(label_means, start=1):
        remapped[grid == old_lbl] = new_rank
    return remapped


def vectorize_zone_grid(
    zone_grid: npt.NDArray[np.int32],
    index_grids: dict[str, npt.NDArray[np.float32]],
    primary_index: str,
    *,
    transform: Affine,
    crs: CRS,
) -> list[VectorizedZone]:
    """Polygonize raster zone labels into WGS84 MultiPolygons with per-index zonal stats."""
    transformer = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)

    def _reproject_ring(ring: Sequence[Sequence[float]]) -> list[list[float]]:
        out: list[list[float]] = []
        for pt in ring:
            lon, lat = transformer.transform(float(pt[0]), float(pt[1]))
            out.append([float(lon), float(lat)])
        return out

    polygons_by_rank: dict[int, list[list[list[list[float]]]]] = {}
    for geom_dict, raw_val in raster_shapes(
        zone_grid.astype(np.int32, copy=False),
        mask=(zone_grid > 0),
        transform=transform,
    ):
        rank = int(raw_val)
        if rank <= 0:
            continue
        if geom_dict.get("type") == "Polygon":
            reprojected_rings = [_reproject_ring(ring) for ring in geom_dict["coordinates"]]
            polygons_by_rank.setdefault(rank, []).append(reprojected_rings)
        elif geom_dict.get("type") == "MultiPolygon":
            for poly_rings in geom_dict["coordinates"]:
                reprojected_rings = [_reproject_ring(ring) for ring in poly_rings]
                polygons_by_rank.setdefault(rank, []).append(reprojected_rings)

    zones: list[VectorizedZone] = []
    for rank in sorted(polygons_by_rank):
        zone_mask = zone_grid == rank
        pixel_count = int(np.count_nonzero(zone_mask))
        index_stats: dict[str, dict[str, float]] = {}

        for code, grid in index_grids.items():
            vals = grid[zone_mask & np.isfinite(grid)]
            if vals.size == 0:
                continue
            p10, p90 = np.percentile(vals, [10, 90])
            index_stats[code] = {
                "mean": round(float(np.mean(vals)), 6),
                "std": round(float(np.std(vals)), 6),
                "p10": round(float(p10), 6),
                "p90": round(float(p90), 6),
            }

        primary_stats = index_stats.get(primary_index)
        zones.append(
            VectorizedZone(
                zone_rank=rank,
                pixel_count=pixel_count,
                geometry_geojson={
                    "type": "MultiPolygon",
                    "coordinates": polygons_by_rank[rank],
                },
                primary_index_mean=primary_stats["mean"] if primary_stats else None,
                primary_index_std=primary_stats["std"] if primary_stats else None,
                primary_index_p10=primary_stats["p10"] if primary_stats else None,
                primary_index_p90=primary_stats["p90"] if primary_stats else None,
                index_stats=index_stats,
            )
        )

    return zones


def cluster_and_vectorize_zones(
    scenes: Sequence[SceneCogInput],
    *,
    index_codes: Sequence[str],
    target_zone_count: int,
    despeckle_passes: int = 2,
    min_zone_pixels: int = 9,
) -> tuple[TemporalCompositeResult, list[VectorizedZone]]:
    """Run full composite -> deterministic k-means -> despeckle -> WGS84 vectorize pipeline."""
    normalized_codes = canonical_index_codes(index_codes)
    primary_code = normalized_codes[0]

    composite = build_temporal_composite(
        scenes,
        normalized_codes,
        target_zone_count=target_zone_count,
    )
    ranked_1d = run_deterministic_kmeans(
        composite.feature_matrix,
        composite.raw_primary,
        k=target_zone_count,
    )

    raw_zone_grid = np.zeros((composite.height, composite.width), dtype=np.int32)
    raw_zone_grid[composite.valid_mask] = ranked_1d

    clean_grid = despeckle_zone_grid(
        raw_zone_grid,
        composite.index_grids[primary_code],
        despeckle_passes=despeckle_passes,
        min_zone_pixels=min_zone_pixels,
    )

    vectorized = vectorize_zone_grid(
        clean_grid,
        composite.index_grids,
        primary_code,
        transform=composite.transform,
        crs=composite.crs,
    )
    if len(vectorized) < 2:
        raise InsufficientVarianceError(INSUFFICIENT_VARIANCE_MSG)
    return composite, vectorized
