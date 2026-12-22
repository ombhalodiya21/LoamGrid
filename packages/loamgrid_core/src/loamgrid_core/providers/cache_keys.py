# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import date, datetime


def _snap_grid(value: float, step: float, decimals: int) -> float:
    snapped = round(round(float(value) / step) * step, decimals)
    # Normalize -0.0 to +0.0 for deterministic string keys.
    return 0.0 if snapped == 0.0 else snapped


def _format_date(value: date | datetime | str) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def weather_cache_key(
    provider: str,
    lat: float,
    lon: float,
    start_date: date | datetime | str,
    end_date: date | datetime | str,
    kind: str,
) -> str:
    """Build deterministic weather cache key snapping coordinates to a 0.05 deg (~5 km) grid."""
    lat_snap = _snap_grid(lat, 0.05, 2)
    lon_snap = _snap_grid(lon, 0.05, 2)
    start_str = _format_date(start_date)
    end_str = _format_date(end_date)
    return (
        f"weather:{provider.strip().lower()}:{kind.strip().lower()}:"
        f"lat={lat_snap:+.2f}:lon={lon_snap:+.2f}:{start_str}:{end_str}"
    )


def soilgrids_cache_key(
    lat: float,
    lon: float,
    properties: Sequence[str],
    depths: Sequence[str],
) -> str:
    """Build deterministic SoilGrids key snapped to ~250 m (0.0025 deg) cell."""
    lat_snap = _snap_grid(lat, 0.0025, 4)
    lon_snap = _snap_grid(lon, 0.0025, 4)
    norm_props = sorted({p.strip().lower() for p in properties if p.strip()})
    norm_depths = sorted({d.strip().lower() for d in depths if d.strip()})
    spec = f"props={','.join(norm_props)}|depths={','.join(norm_depths)}"
    spec_hash = hashlib.sha256(spec.encode("utf-8")).hexdigest()[:16]
    return f"soilgrids:v2:lat={lat_snap:+.4f}:lon={lon_snap:+.4f}:spec={spec_hash}"


def stac_discovery_cache_key(
    bbox: Sequence[float],
    start_date: date | datetime | str,
    end_date: date | datetime | str,
    collection: str = "sentinel-2-l2a",
) -> str:
    """Build deterministic STAC discovery cache key rounding bbox to 0.001 deg."""
    if len(bbox) != 4:
        raise ValueError("STAC bbox must contain exactly 4 coordinates [west, south, east, north].")
    w, s, e, n = (round(float(coord), 3) for coord in bbox)
    w = 0.0 if w == 0.0 else w
    s = 0.0 if s == 0.0 else s
    e = 0.0 if e == 0.0 else e
    n = 0.0 if n == 0.0 else n
    start_str = _format_date(start_date)
    end_str = _format_date(end_date)
    coll = collection.strip().lower()
    return f"stac:{coll}:bbox={w:+.3f},{s:+.3f},{e:+.3f},{n:+.3f}:{start_str}:{end_str}"
