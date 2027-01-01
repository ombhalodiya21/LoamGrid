# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from loamgrid_core.analytics.rollups import (
    MULTI_SEASON_METHOD_VERSION,
    ParcelRotationSummary,
    RollupRefreshResult,
    RotationSeasonPoint,
    RotationStreak,
    analyze_parcel_crop_rotation,
    compute_trapezoidal_integrated_ndvi,
    compute_water_use_efficiency,
    compute_yoy_delta,
    infer_crop_family,
    normalize_crop_slug,
    recompute_season_rollups,
)
from loamgrid_core.analytics.stale_hooks import (
    delete_orphaned_season_rollups,
    mark_season_rollup_stale,
)

__all__ = [
    "MULTI_SEASON_METHOD_VERSION",
    "ParcelRotationSummary",
    "RollupRefreshResult",
    "RotationSeasonPoint",
    "RotationStreak",
    "analyze_parcel_crop_rotation",
    "compute_trapezoidal_integrated_ndvi",
    "compute_water_use_efficiency",
    "compute_yoy_delta",
    "delete_orphaned_season_rollups",
    "infer_crop_family",
    "mark_season_rollup_stale",
    "normalize_crop_slug",
    "recompute_season_rollups",
]
