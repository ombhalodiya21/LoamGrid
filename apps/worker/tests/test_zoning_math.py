# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin

from loamgrid_core.zones.validation import (
    DAYLIGHT_ZONE_PALETTES,
    default_zone_label,
    resolve_composite_resolution,
    validate_hex_color,
)
from loamgrid_worker.raster.zoning import (
    InsufficientVarianceError,
    SceneCogInput,
    build_temporal_composite,
    cluster_and_vectorize_zones,
    despeckle_zone_grid,
    run_deterministic_kmeans,
    vectorize_zone_grid,
)


def _write_float32_cog(path: Path, array: np.ndarray, *, transform: object) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    height, width = array.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype="float32",
        crs=CRS.from_epsg(32642),
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(array.astype(np.float32), 1)
    return path.read_bytes()


def test_resolve_composite_resolution_and_validation_helpers() -> None:
    assert resolve_composite_resolution(["ndvi"]) == (10, "native_10m")
    assert resolve_composite_resolution(["ndvi", "evi"]) == (10, "native_10m")
    assert resolve_composite_resolution(["ndmi"]) == (20, "bilinear")
    assert resolve_composite_resolution(["ndvi", "ndmi"]) == (20, "bilinear")
    assert resolve_composite_resolution(["ndre"]) == (20, "bilinear")

    assert default_zone_label(1, 3, "ndvi") == "Zone 1 — Low NDVI"
    assert default_zone_label(2, 3, "ndvi") == "Zone 2 — Moderate NDVI"
    assert default_zone_label(3, 3, "ndvi") == "Zone 3 — High NDVI"

    assert validate_hex_color("#155734") == "#155734"
    assert validate_hex_color(" #c96d4b ") == "#C96D4B"
    with pytest.raises(ValueError):
        validate_hex_color("not-a-color")

    for k in (2, 3, 4, 5):
        assert len(DAYLIGHT_ZONE_PALETTES[k]) == k


def test_deterministic_kmeans_despeckling_and_vectorization(tmp_path: Path) -> None:
    """Build 3 synthetic UTM Float32 NDVI GeoTIFFs with 3 bands, speckles, and a NaN patch."""
    transform = from_origin(685000.0, 2468000.0, 10.0, 10.0)
    height, width = 18, 18

    base = np.full((height, width), np.float32(0.22), dtype=np.float32)
    base[6:12, :] = np.float32(0.50)
    base[12:18, :] = np.float32(0.78)

    # Inject 2 isolated single-pixel speckles that should be absorbed by despeckling
    base[2, 9] = np.float32(0.78)
    base[15, 4] = np.float32(0.22)

    scene1 = base.copy()
    scene2 = base.copy()
    # Cloud-masked NaN patch on scene 2 (valid in scenes 1 & 3 -> >= 50% valid obs)
    scene2[1:4, 1:4] = np.float32(np.nan)
    scene3 = base.copy()

    # Add tiny deterministic gradient so cluster variance is non-zero within bands
    rng_grid = np.linspace(-0.01, 0.01, width, dtype=np.float32)[None, :]
    scene1 = np.where(np.isfinite(scene1), scene1 + rng_grid, np.nan)
    scene2 = np.where(np.isfinite(scene2), scene2 + rng_grid, np.nan)
    scene3 = np.where(np.isfinite(scene3), scene3 + rng_grid, np.nan)

    scenes = [
        SceneCogInput(
            scene_id="s1",
            stac_item_id="S2A_1",
            acquired_at=datetime(2026, 12, 1, tzinfo=UTC),
            cogs_by_index={"ndvi": _write_float32_cog(tmp_path / "s1.tif", scene1, transform=transform)},
        ),
        SceneCogInput(
            scene_id="s2",
            stac_item_id="S2A_2",
            acquired_at=datetime(2026, 12, 6, tzinfo=UTC),
            cogs_by_index={"ndvi": _write_float32_cog(tmp_path / "s2.tif", scene2, transform=transform)},
        ),
        SceneCogInput(
            scene_id="s3",
            stac_item_id="S2A_3",
            acquired_at=datetime(2026, 12, 11, tzinfo=UTC),
            cogs_by_index={"ndvi": _write_float32_cog(tmp_path / "s3.tif", scene3, transform=transform)},
        ),
    ]

    composite = build_temporal_composite(scenes, ["ndvi"], target_zone_count=3)
    assert composite.valid_composite_pixel_fraction == pytest.approx(1.0, abs=1e-6)
    assert composite.output_resolution_m == 10

    # Verify k-means determinism across repeated invocations and strict low->high ranking
    labels_a = run_deterministic_kmeans(composite.feature_matrix, composite.raw_primary, k=3)
    labels_b = run_deterministic_kmeans(composite.feature_matrix, composite.raw_primary, k=3)
    assert np.array_equal(labels_a, labels_b)

    raw_grid = np.zeros((height, width), dtype=np.int32)
    raw_grid[composite.valid_mask] = labels_a
    # Speckles before despeckling
    assert raw_grid[2, 9] == 3
    assert raw_grid[15, 4] == 1

    clean_grid = despeckle_zone_grid(
        raw_grid,
        composite.index_grids["ndvi"],
        despeckle_passes=2,
        min_zone_pixels=9,
    )
    # Isolated speckles absorbed into surrounding bands without altering true bands
    assert clean_grid[2, 9] == 1
    assert clean_grid[15, 4] == 3
    assert np.all(clean_grid[0:6, :] == 1)
    assert np.all(clean_grid[6:12, :] == 2)
    assert np.all(clean_grid[12:18, :] == 3)

    zones = vectorize_zone_grid(
        clean_grid,
        composite.index_grids,
        "ndvi",
        transform=composite.transform,
        crs=composite.crs,
    )
    assert [z.zone_rank for z in zones] == [1, 2, 3]
    assert zones[0].primary_index_mean == pytest.approx(0.22, abs=0.02)
    assert zones[1].primary_index_mean == pytest.approx(0.50, abs=0.02)
    assert zones[2].primary_index_mean == pytest.approx(0.78, abs=0.02)
    assert zones[0].primary_index_mean < zones[1].primary_index_mean < zones[2].primary_index_mean  # type: ignore[operator]
    for z in zones:
        assert z.geometry_geojson["type"] == "MultiPolygon"
        assert len(z.geometry_geojson["coordinates"]) >= 1
        assert z.pixel_count == 6 * 18


def test_uniform_field_raises_insufficient_variance(tmp_path: Path) -> None:
    transform = from_origin(685000.0, 2468000.0, 10.0, 10.0)
    flat = np.full((10, 10), np.float32(0.45), dtype=np.float32)
    scenes = [
        SceneCogInput(
            scene_id=f"s{i}",
            stac_item_id=f"S2A_{i}",
            acquired_at=datetime(2026, 12, i + 1, tzinfo=UTC),
            cogs_by_index={"ndvi": _write_float32_cog(tmp_path / f"flat_{i}.tif", flat, transform=transform)},
        )
        for i in range(3)
    ]
    with pytest.raises(InsufficientVarianceError):
        cluster_and_vectorize_zones(scenes, index_codes=["ndvi"], target_zone_count=3)
