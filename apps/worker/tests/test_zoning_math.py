# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyproj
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


def _write_float32_cog(
    path: Path,
    array: np.ndarray,
    *,
    transform: object,
    crs_epsg: int = 32642,
) -> bytes:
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
        crs=CRS.from_epsg(crs_epsg),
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


def test_cross_utm_and_mixed_resolution_cog_alignment(tmp_path: Path) -> None:
    """Align 2 EPSG:32643 (10m) scenes and 1 adjacent EPSG:32642 (20m) scene covering same WGS84 parcel."""
    # Parcel straddling the 72.0E UTM 42N / 43N meridian
    min_lon, min_lat, max_lon, max_lat = 71.9985, 22.3000, 72.0015, 22.3030
    to_43 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)
    to_42 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:32642", always_xy=True)

    # 10m reference grid in EPSG:32643
    x0_43, y1_43 = to_43.transform(min_lon, max_lat)
    x1_43, y0_43 = to_43.transform(max_lon, min_lat)
    w43 = max(24, int(math.ceil((x1_43 - x0_43) / 10.0)))
    h43 = max(24, int(math.ceil((y1_43 - y0_43) / 10.0)))
    t43 = from_origin(x0_43, y1_43, 10.0, 10.0)

    def _fill_bands_43() -> np.ndarray:
        arr = np.full((h43, w43), np.float32(0.20), dtype=np.float32)
        arr[h43 // 3 : (2 * h43) // 3, :] = np.float32(0.50)
        arr[(2 * h43) // 3 :, :] = np.float32(0.80)
        arr += np.linspace(-0.008, 0.008, w43, dtype=np.float32)[None, :]
        return arr

    # 20m grid in adjacent EPSG:32642 padded around the same WGS84 parcel, including -9999 nodata border
    x0_42, y1_42 = to_42.transform(min_lon - 0.0005, max_lat + 0.0005)
    x1_42, y0_42 = to_42.transform(max_lon + 0.0005, min_lat - 0.0005)
    w42 = max(16, int(math.ceil((x1_42 - x0_42) / 20.0)))
    h42 = max(16, int(math.ceil((y1_42 - y0_42) / 20.0)))
    t42 = from_origin(x0_42, y1_42, 20.0, 20.0)

    # Evaluate lat-band signal at each EPSG:32642 pixel center so spatial bands match WGS84 parcel
    from_42_to_43 = pyproj.Transformer.from_crs("EPSG:32642", "EPSG:4326", always_xy=True)
    cols42 = x0_42 + (np.arange(w42) + 0.5) * 20.0
    rows42 = y1_42 - (np.arange(h42) + 0.5) * 20.0
    xx42, yy42 = np.meshgrid(cols42, rows42)
    _lons42, lats42 = from_42_to_43.transform(xx42, yy42)
    arr42 = np.full((h42, w42), np.float32(0.20), dtype=np.float32)
    lat_span = max_lat - min_lat
    arr42[lats42 < (max_lat - lat_span / 3.0)] = np.float32(0.50)
    arr42[lats42 < (max_lat - (2.0 * lat_span) / 3.0)] = np.float32(0.80)
    arr42[:, 0] = np.float32(-9999.0)  # nodata edge must not bleed into valid pixels

    scenes = [
        SceneCogInput(
            scene_id="s42",
            stac_item_id="S2A_42N_20M",
            acquired_at=datetime(2026, 12, 1, tzinfo=UTC),
            cogs_by_index={
                "ndvi": _write_float32_cog(
                    tmp_path / "s42.tif", arr42, transform=t42, crs_epsg=32642
                )
            },
        ),
        SceneCogInput(
            scene_id="s43_1",
            stac_item_id="S2A_43N_10M_1",
            acquired_at=datetime(2026, 12, 6, tzinfo=UTC),
            cogs_by_index={
                "ndvi": _write_float32_cog(
                    tmp_path / "s43_1.tif", _fill_bands_43(), transform=t43, crs_epsg=32643
                )
            },
        ),
        SceneCogInput(
            scene_id="s43_2",
            stac_item_id="S2A_43N_10M_2",
            acquired_at=datetime(2026, 12, 11, tzinfo=UTC),
            cogs_by_index={
                "ndvi": _write_float32_cog(
                    tmp_path / "s43_2.tif", _fill_bands_43(), transform=t43, crs_epsg=32643
                )
            },
        ),
    ]

    composite, zones = cluster_and_vectorize_zones(
        scenes,
        index_codes=["ndvi"],
        target_zone_count=3,
    )
    # Reference grid must auto-select the finest 10m EPSG:32643 grid even when scenes[0] is 20m EPSG:32642
    assert composite.crs == CRS.from_epsg(32643)
    assert composite.output_resolution_m == 10
    assert [z.zone_rank for z in zones] == [1, 2, 3]
    assert zones[0].primary_index_mean == pytest.approx(0.20, abs=0.05)
    assert zones[1].primary_index_mean == pytest.approx(0.50, abs=0.05)
    assert zones[2].primary_index_mean == pytest.approx(0.80, abs=0.05)
    for z in zones:
        assert np.isfinite(z.primary_index_mean or np.nan)
        assert (z.primary_index_mean or 0.0) > -1.0


def test_500x500_zoning_peak_memory_under_100mb(tmp_path: Path) -> None:
    """Benchmark 5 synthetic 500x500 px scenes through full pipeline with tracemalloc < 100 MB."""
    transform = from_origin(685000.0, 2468000.0, 10.0, 10.0)
    h, w = 500, 500
    base = np.full((h, w), np.float32(0.22), dtype=np.float32)
    base[h // 3 : (2 * h) // 3, :] = np.float32(0.52)
    base[(2 * h) // 3 :, :] = np.float32(0.81)
    base += np.linspace(-0.01, 0.01, w, dtype=np.float32)[None, :]

    cog_bytes = _write_float32_cog(tmp_path / "bench.tif", base, transform=transform)
    scenes = [
        SceneCogInput(
            scene_id=f"bench-{i}",
            stac_item_id=f"S2A_BENCH_{i}",
            acquired_at=datetime(2026, 12, i + 1, tzinfo=UTC),
            cogs_by_index={"ndvi": cog_bytes},
        )
        for i in range(5)
    ]

    tracemalloc.start()
    try:
        composite, zones = cluster_and_vectorize_zones(
            scenes,
            index_codes=["ndvi"],
            target_zone_count=3,
        )
        _current_b, peak_b = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert composite.width == 500 and composite.height == 500
    assert len(zones) == 3
    peak_mb = peak_b / (1024 * 1024)
    assert peak_mb < 100.0, f"Peak Python memory {peak_mb:.2f} MB exceeded 100 MB ceiling"
