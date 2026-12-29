# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import math
import re
import struct
import uuid
from dataclasses import dataclass
from typing import Any

from geoalchemy2 import WKBElement
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError

_WKT_POINT_RE = re.compile(
    r"^\s*(?:SRID=\d+;)?\s*POINT\s*\(\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s+"
    r"([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*\)\s*$",
    re.IGNORECASE,
)


def _read_wkb_point(raw: bytes, offset: int, endian: str) -> tuple[list[float], int]:
    lon, lat = struct.unpack_from(f"{endian}dd", raw, offset)
    return [float(lon), float(lat)], offset + 16


def _read_wkb_ring(raw: bytes, offset: int, endian: str) -> tuple[list[list[float]], int]:
    (num_pts,) = struct.unpack_from(f"{endian}I", raw, offset)
    offset += 4
    pts: list[list[float]] = []
    for _ in range(num_pts):
        pt, offset = _read_wkb_point(raw, offset, endian)
        pts.append(pt)
    return pts, offset


def decode_wkb_to_geojson(raw: bytes) -> dict[str, Any]:
    """Decode standard PostGIS WKB/EWKB Point, LineString, or Polygon into GeoJSON."""
    if len(raw) < 5:
        raise ValueError("WKB buffer too short.")
    endian = "<" if raw[0] == 1 else ">"
    (raw_type,) = struct.unpack_from(f"{endian}I", raw, 1)
    has_srid = bool(raw_type & 0x20000000)
    geom_type = raw_type & 0xFF
    offset = 9 if has_srid else 5

    if geom_type == 1:
        coords, _ = _read_wkb_point(raw, offset, endian)
        return {"type": "Point", "coordinates": coords}
    if geom_type == 2:
        pts, _ = _read_wkb_ring(raw, offset, endian)
        return {"type": "LineString", "coordinates": pts}
    if geom_type == 3:
        (num_rings,) = struct.unpack_from(f"{endian}I", raw, offset)
        offset += 4
        rings: list[list[list[float]]] = []
        for _ in range(num_rings):
            ring, offset = _read_wkb_ring(raw, offset, endian)
            rings.append(ring)
        return {"type": "Polygon", "coordinates": rings}
    if geom_type == 6:
        (num_polys,) = struct.unpack_from(f"{endian}I", raw, offset)
        offset += 4
        polys: list[list[list[list[float]]]] = []
        for _ in range(num_polys):
            sub_endian = "<" if raw[offset] == 1 else ">"
            (sub_raw_type,) = struct.unpack_from(f"{sub_endian}I", raw, offset + 1)
            sub_has_srid = bool(sub_raw_type & 0x20000000)
            offset += 9 if sub_has_srid else 5
            (num_rings,) = struct.unpack_from(f"{sub_endian}I", raw, offset)
            offset += 4
            rings = []
            for _ in range(num_rings):
                ring, offset = _read_wkb_ring(raw, offset, sub_endian)
                rings.append(ring)
            polys.append(rings)
        return {"type": "MultiPolygon", "coordinates": polys}
    raise ValueError(f"Unsupported WKB geometry type code: {geom_type}")


def _parse_wkt_pair(token: str) -> list[float]:
    parts = token.strip().split()
    if len(parts) < 2:
        raise ValueError(f"Invalid WKT coordinate: {token!r}")
    return [float(parts[0]), float(parts[1])]


def decode_wkt_to_geojson(wkt_str: str) -> dict[str, Any]:
    """Decode Point, LineString, or Polygon WKT/EWKT into GeoJSON."""
    cleaned = wkt_str.strip()
    if cleaned.upper().startswith("SRID="):
        _, _, cleaned = cleaned.partition(";")
        cleaned = cleaned.strip()

    pt_match = _WKT_POINT_RE.match(cleaned)
    if pt_match:
        return {
            "type": "Point",
            "coordinates": [float(pt_match.group(1)), float(pt_match.group(2))],
        }

    upper = cleaned.upper()
    if upper.startswith("LINESTRING"):
        inner = cleaned[cleaned.find("(") + 1 : cleaned.rfind(")")]
        return {
            "type": "LineString",
            "coordinates": [_parse_wkt_pair(part) for part in inner.split(",") if part.strip()],
        }

    if upper.startswith("MULTIPOLYGON"):
        inner = cleaned[cleaned.find("(((") + 3 : cleaned.rfind(")))")]
        polys: list[list[list[list[float]]]] = []
        for raw_poly in re.split(r"\)\s*\)\s*,\s*\(\s*\(", inner):
            poly_rings: list[list[list[float]]] = []
            for raw_ring in re.split(r"\)\s*,\s*\(", raw_poly):
                ring_clean = raw_ring.strip().lstrip("(").rstrip(")")
                poly_rings.append(
                    [_parse_wkt_pair(part) for part in ring_clean.split(",") if part.strip()]
                )
            polys.append(poly_rings)
        return {"type": "MultiPolygon", "coordinates": polys}

    if upper.startswith("POLYGON"):
        inner = cleaned[cleaned.find("((") + 2 : cleaned.rfind("))")]
        raw_rings = inner.split("),(")
        rings: list[list[list[float]]] = []
        for raw_ring in raw_rings:
            ring_clean = raw_ring.strip().lstrip("(").rstrip(")")
            rings.append(
                [_parse_wkt_pair(part) for part in ring_clean.split(",") if part.strip()]
            )
        return {"type": "Polygon", "coordinates": rings}

    raise ValueError(f"Unsupported WKT geometry: {wkt_str!r}")


def decode_geometry_element(element: WKBElement | str) -> dict[str, Any]:
    """Decode a GeoAlchemy2 WKBElement or WKT string into a GeoJSON dict without C deps."""
    if isinstance(element, str):
        return decode_wkt_to_geojson(element)
    data = element.data
    if isinstance(data, (bytes, bytearray, memoryview)):
        return decode_wkb_to_geojson(bytes(data))
    if isinstance(data, str):
        try:
            return decode_wkb_to_geojson(bytes.fromhex(data))
        except ValueError:
            return decode_wkt_to_geojson(data)
    raise ValueError(f"Unsupported geometry element payload: {type(data)!r}")

MAX_GEOJSON_PAYLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_POLYGON_VERTICES = 5_000
MIN_PARCEL_AREA_HA = 0.01
_WGS84_AUTHALIC_RADIUS_M = 6_371_007.181


@dataclass(frozen=True, slots=True)
class ValidatedPolygonMetrics:
    """Normalized WGS84 polygon and PostGIS-computed geodesic/UTM metrics."""

    geojson: dict[str, Any]
    wkt: str
    area_ha: float
    perimeter_m: float
    perimeter_crs_epsg: int
    centroid_lon: float
    centroid_lat: float
    centroid_wkt: str
    bbox: list[float]
    label_point_lon: float
    label_point_lat: float


@dataclass(frozen=True, slots=True)
class ValidatedFeatureGeometry:
    """Normalized WGS84 geometry (Point, LineString, or Polygon) for farm features."""

    geometry_type: str
    geojson: dict[str, Any]
    wkt: str


def is_polar_latitude(lat: float) -> bool:
    """Return True when latitude lies outside valid UTM projection bounds [-80, 84]."""
    return lat < -80.0 or lat > 84.0


def compute_utm_epsg(lon: float, lat: float) -> int:
    """Derive local WGS84 UTM EPSG code from a (lon, lat) coordinate."""
    zone = max(1, min(60, int(math.floor((lon + 180.0) / 6.0)) + 1))
    return (32600 + zone) if lat >= 0.0 else (32700 + zone)


def _ensure_payload_size(geometry: Any) -> str:
    try:
        serialized = json.dumps(geometry, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Geometry must be valid JSON without NaN or Infinity values.",
        ) from exc

    if len(serialized.encode("utf-8")) > MAX_GEOJSON_PAYLOAD_BYTES:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="GeoJSON geometry payload exceeds the 2 MB limit.",
        )
    return serialized


def _validate_coord_pair(coord: Any) -> tuple[float, float]:
    if not isinstance(coord, (list, tuple)) or len(coord) != 2:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Each GeoJSON coordinate must be a 2D [longitude, latitude] pair.",
        )
    raw_lon, raw_lat = coord[0], coord[1]
    if isinstance(raw_lon, bool) or isinstance(raw_lat, bool):
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Coordinate values must be numeric, not booleans.",
        )
    if not isinstance(raw_lon, (int, float)) or not isinstance(raw_lat, (int, float)):
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Coordinate values must be finite numbers.",
        )
    lon = float(raw_lon)
    lat = float(raw_lat)
    if not (math.isfinite(lon) and math.isfinite(lat)):
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Coordinate values must be finite numbers.",
        )
    if lon < -180.0 or lon > 180.0:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Longitude {lon} is outside valid WGS84 range [-180, 180].",
        )
    if lat < -90.0 or lat > 90.0:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Latitude {lat} is outside valid WGS84 range [-90, 90].",
        )
    return lon, lat


def _validate_ring(ring: Any, *, ring_index: int) -> list[tuple[float, float]]:
    if not isinstance(ring, list) or len(ring) < 4:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Polygon linear ring {ring_index} must contain at least 4 coordinate pairs.",
        )
    coords = [_validate_coord_pair(pt) for pt in ring]
    if coords[0] != coords[-1]:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Polygon linear ring {ring_index} must be closed (first and last coordinate must match).",
        )
    return coords


def validate_polygon_structure(geometry: Any) -> tuple[list[list[tuple[float, float]]], str]:
    """Validate GeoJSON Polygon structure and bounds before hitting SQL/PostGIS."""
    if not isinstance(geometry, dict):
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Parcel boundary must be a GeoJSON Polygon object.",
        )

    serialized = _ensure_payload_size(geometry)
    geom_type = geometry.get("type")
    if geom_type != "Polygon":
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Parcel boundary must have GeoJSON type 'Polygon', got {geom_type!r}.",
        )

    raw_rings = geometry.get("coordinates")
    if not isinstance(raw_rings, list) or len(raw_rings) == 0:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="GeoJSON Polygon must contain at least one linear ring in 'coordinates'.",
        )

    rings: list[list[tuple[float, float]]] = []
    total_vertices = 0
    for idx, raw_ring in enumerate(raw_rings):
        ring_coords = _validate_ring(raw_ring, ring_index=idx)
        total_vertices += len(ring_coords)
        if total_vertices > MAX_POLYGON_VERTICES:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Polygon exceeds maximum allowed {MAX_POLYGON_VERTICES} vertices.",
            )
        rings.append(ring_coords)

    return rings, serialized


def _rings_to_wkt(rings: list[list[tuple[float, float]]]) -> str:
    ring_strs = [
        "(" + ", ".join(f"{lon} {lat}" for lon, lat in ring) + ")"
        for ring in rings
    ]
    return f"POLYGON({', '.join(ring_strs)})"


def _rings_to_geojson(rings: list[list[tuple[float, float]]]) -> dict[str, Any]:
    return {
        "type": "Polygon",
        "coordinates": [[[lon, lat] for lon, lat in ring] for ring in rings],
    }


def _db_is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


# ---------------------------------------------------------------------------
# Pure-Python fallback used ONLY when running unit tests against in-memory SQLite
# (PostgreSQL/PostGIS always runs the native PostGIS 18 SQL path below).
# ---------------------------------------------------------------------------


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return (
        min(ax, bx) - 1e-12 <= px <= max(ax, bx) + 1e-12
        and min(ay, by) - 1e-12 <= py <= max(ay, by) + 1e-12
    )


def _segments_intersect(
    p1: tuple[float, float],
    p2: tuple[float, float],
    q1: tuple[float, float],
    q2: tuple[float, float],
) -> bool:
    o1 = _orient(p1[0], p1[1], p2[0], p2[1], q1[0], q1[1])
    o2 = _orient(p1[0], p1[1], p2[0], p2[1], q2[0], q2[1])
    o3 = _orient(q1[0], q1[1], q2[0], q2[1], p1[0], p1[1])
    o4 = _orient(q1[0], q1[1], q2[0], q2[1], p2[0], p2[1])
    if (o1 > 1e-12 and o2 < -1e-12 or o1 < -1e-12 and o2 > 1e-12) and (
        o3 > 1e-12 and o4 < -1e-12 or o3 < -1e-12 and o4 > 1e-12
    ):
        return True
    if abs(o1) <= 1e-12 and _on_segment(p1[0], p1[1], p2[0], p2[1], q1[0], q1[1]):
        return True
    if abs(o2) <= 1e-12 and _on_segment(p1[0], p1[1], p2[0], p2[1], q2[0], q2[1]):
        return True
    if abs(o3) <= 1e-12 and _on_segment(q1[0], q1[1], q2[0], q2[1], p1[0], p1[1]):
        return True
    return bool(abs(o4) <= 1e-12 and _on_segment(q1[0], q1[1], q2[0], q2[1], p2[0], p2[1]))


def _find_ring_self_intersection(ring: list[tuple[float, float]]) -> tuple[float, float] | None:
    n = len(ring) - 1
    if n < 3:
        return None
    for i in range(n):
        p1, p2 = ring[i], ring[i + 1]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            q1, q2 = ring[j], ring[j + 1]
            if _segments_intersect(p1, p2, q1, q2):
                return ((p1[0] + p2[0] + q1[0] + q2[0]) / 4.0, (p1[1] + p2[1] + q1[1] + q2[1]) / 4.0)
    return None


def _spherical_ring_area_m2(ring: list[tuple[float, float]]) -> float:
    if len(ring) < 4:
        return 0.0
    total = 0.0
    n = len(ring) - 1
    for i in range(n):
        lon1, lat1 = math.radians(ring[i][0]), math.radians(ring[i][1])
        lon2, lat2 = math.radians(ring[(i + 1) % n][0]), math.radians(ring[(i + 1) % n][1])
        total += (lon2 - lon1) * (2.0 + math.sin(lat1) + math.sin(lat2))
    return abs(total) * (_WGS84_AUTHALIC_RADIUS_M**2) / 2.0


def _geodesic_segment_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    sin_dlat = math.sin(dlat / 2.0)
    sin_dlon = math.sin(dlon / 2.0)
    h = sin_dlat**2 + math.cos(lat1) * math.cos(lat2) * (sin_dlon**2)
    return 2.0 * _WGS84_AUTHALIC_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def _ring_centroid(ring: list[tuple[float, float]]) -> tuple[float, float]:
    n = len(ring) - 1
    area2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[i + 1]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area2) < 1e-16:
        avg_x = sum(pt[0] for pt in ring[:-1]) / max(1, n)
        avg_y = sum(pt[1] for pt in ring[:-1]) / max(1, n)
        return avg_x, avg_y
    return cx / (3.0 * area2), cy / (3.0 * area2)


def _signed_ring_area(ring: list[tuple[float, float]]) -> float:
    n = len(ring) - 1
    total = 0.0
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[i + 1]
        total += x0 * y1 - x1 * y0
    return total / 2.0


def _normalize_rings_ccw(
    rings: list[list[tuple[float, float]]],
) -> list[list[tuple[float, float]]]:
    """Normalize exterior ring to CCW (positive area) and interior holes to CW (negative area)."""
    normalized: list[list[tuple[float, float]]] = []
    for idx, ring in enumerate(rings):
        area = _signed_ring_area(ring)
        if (idx == 0 and area < 0.0) or (idx > 0 and area > 0.0):
            normalized.append(list(reversed(ring)))
        else:
            normalized.append(ring)
    return normalized


def _compute_bbox_from_rings(rings: list[list[tuple[float, float]]]) -> list[float]:
    xs = [pt[0] for pt in rings[0]]
    ys = [pt[1] for pt in rings[0]]
    return [min(xs), min(ys), max(xs), max(ys)]


def _point_on_surface_from_rings(
    rings: list[list[tuple[float, float]]],
) -> tuple[float, float]:
    """Compute a deterministic interior point (equivalent to ST_PointOnSurface) for any simple polygon."""
    ys = sorted({pt[1] for ring in rings for pt in ring})
    if len(ys) < 2:
        return _ring_centroid(rings[0])

    bbox_mid_y = (ys[0] + ys[-1]) / 2.0
    candidate_ys = [(ys[i] + ys[i + 1]) / 2.0 for i in range(len(ys) - 1) if ys[i + 1] > ys[i]]
    candidate_ys.sort(key=lambda y: abs(y - bbox_mid_y))

    best_point: tuple[float, float] | None = None
    best_span = -1.0

    for y in candidate_ys:
        xs: list[float] = []
        for ring in rings:
            for i in range(len(ring) - 1):
                x0, y0 = ring[i]
                x1, y1 = ring[i + 1]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    t = (y - y0) / (y1 - y0)
                    xs.append(x0 + t * (x1 - x0))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            span = xs[k + 1] - xs[k]
            if span > best_span:
                best_span = span
                best_point = ((xs[k] + xs[k + 1]) / 2.0, y)
        if best_point is not None and best_span > 1e-12:
            return best_point

    return _ring_centroid(rings[0])


def _sqlite_validate_and_measure_polygon(
    rings: list[list[tuple[float, float]]],
) -> ValidatedPolygonMetrics:
    for idx, ring in enumerate(rings):
        hit = _find_ring_self_intersection(ring)
        if hit is not None:
            raise AppError(
                status_code=400,
                code="invalid_geometry",
                message=f"Polygon geometry is invalid: Self-intersection[{hit[0]:.6f} {hit[1]:.6f}] (ring {idx}).",
                details={"reason": f"Self-intersection[{hit[0]:.6f} {hit[1]:.6f}]"},
            )

    normalized_rings = _normalize_rings_ccw(rings)
    outer_area_m2 = _spherical_ring_area_m2(normalized_rings[0])
    holes_area_m2 = sum(_spherical_ring_area_m2(r) for r in normalized_rings[1:])
    area_ha = max(0.0, (outer_area_m2 - holes_area_m2) / 10_000.0)
    if area_ha < MIN_PARCEL_AREA_HA:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=(
                f"Polygon geodesic area ({area_ha:.6f} ha) is below the minimum "
                f"required {MIN_PARCEL_AREA_HA:.2f} ha."
            ),
            details={"area_ha": area_ha, "min_area_ha": MIN_PARCEL_AREA_HA},
        )

    perimeter_m = sum(
        _geodesic_segment_m(ring[i], ring[i + 1])
        for ring in normalized_rings
        for i in range(len(ring) - 1)
    )
    centroid_lon, centroid_lat = _ring_centroid(normalized_rings[0])
    perimeter_crs_epsg = (
        4326
        if is_polar_latitude(centroid_lat)
        else compute_utm_epsg(centroid_lon, centroid_lat)
    )
    bbox = _compute_bbox_from_rings(normalized_rings)
    label_lon, label_lat = _point_on_surface_from_rings(normalized_rings)
    return ValidatedPolygonMetrics(
        geojson=_rings_to_geojson(normalized_rings),
        wkt=_rings_to_wkt(normalized_rings),
        area_ha=round(area_ha, 6),
        perimeter_m=round(perimeter_m, 3),
        perimeter_crs_epsg=perimeter_crs_epsg,
        centroid_lon=centroid_lon,
        centroid_lat=centroid_lat,
        centroid_wkt=f"POINT({centroid_lon} {centroid_lat})",
        bbox=bbox,
        label_point_lon=label_lon,
        label_point_lat=label_lat,
    )


def validate_and_measure_polygon(db: Session, geometry: Any) -> ValidatedPolygonMetrics:
    """Validate GeoJSON Polygon topology and compute geodesic area + UTM/geodesic perimeter in PostGIS 18."""
    rings, serialized = validate_polygon_structure(geometry)

    if not _db_is_postgresql(db):
        return _sqlite_validate_and_measure_polygon(rings)

    # Step 1: Parse, force 2D SRID 4326, validate topology (never auto-repair with ST_MakeValid),
    # normalize ring orientation with ST_ForcePolygonCCW, and compute geodesic area + bbox + label point.
    row = db.execute(
        text(
            """
            WITH parsed AS (
                SELECT ST_Force2D(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)) AS raw_geom
            ),
            normalized AS (
                SELECT
                    raw_geom,
                    ST_IsValid(raw_geom) AS is_valid,
                    ST_IsValidReason(raw_geom) AS valid_reason,
                    ST_ForcePolygonCCW(raw_geom) AS geom
                FROM parsed
            )
            SELECT
                is_valid,
                valid_reason,
                ST_Area(geom::geography) / 10000.0 AS area_ha,
                ST_Perimeter(geom::geography) AS geodesic_perimeter_m,
                ST_X(ST_Centroid(geom)) AS centroid_lon,
                ST_Y(ST_Centroid(geom)) AS centroid_lat,
                ST_AsText(ST_Centroid(geom)) AS centroid_wkt,
                ST_XMin(geom) AS min_lon,
                ST_YMin(geom) AS min_lat,
                ST_XMax(geom) AS max_lon,
                ST_YMax(geom) AS max_lat,
                ST_X(ST_PointOnSurface(geom)) AS label_lon,
                ST_Y(ST_PointOnSurface(geom)) AS label_lat,
                ST_AsText(geom) AS geom_wkt,
                ST_AsGeoJSON(geom) AS normalized_geojson
            FROM normalized
            """
        ),
        {"geojson": serialized},
    ).mappings().one()

    if not bool(row["is_valid"]):
        reason = str(row["valid_reason"] or "Invalid polygon topology.")
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Polygon geometry is invalid: {reason}",
            details={"reason": reason},
        )

    area_ha = float(row["area_ha"] or 0.0)
    if area_ha < MIN_PARCEL_AREA_HA:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=(
                f"Polygon geodesic area ({area_ha:.6f} ha) is below the minimum "
                f"required {MIN_PARCEL_AREA_HA:.2f} ha."
            ),
            details={"area_ha": area_ha, "min_area_ha": MIN_PARCEL_AREA_HA},
        )

    centroid_lon = float(row["centroid_lon"])
    centroid_lat = float(row["centroid_lat"])

    # Step 2: Guard polar latitudes outside [-80, 84] with geodesic perimeter + EPSG:4326 fallback.
    if is_polar_latitude(centroid_lat):
        perimeter_crs_epsg = 4326
        perimeter_m = float(row["geodesic_perimeter_m"] or 0.0)
    else:
        perimeter_crs_epsg = compute_utm_epsg(centroid_lon, centroid_lat)
        perimeter_row = db.execute(
            text(
                """
                SELECT ST_Perimeter(
                    ST_Transform(
                        ST_ForcePolygonCCW(ST_Force2D(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326))),
                        CAST(:utm_epsg AS INTEGER)
                    )
                ) AS perimeter_m
                """
            ),
            {"geojson": serialized, "utm_epsg": perimeter_crs_epsg},
        ).mappings().one()
        perimeter_m = float(perimeter_row["perimeter_m"] or 0.0)

    normalized_geojson = json.loads(str(row["normalized_geojson"]))
    bbox = [
        float(row["min_lon"]),
        float(row["min_lat"]),
        float(row["max_lon"]),
        float(row["max_lat"]),
    ]

    return ValidatedPolygonMetrics(
        geojson=normalized_geojson,
        wkt=str(row["geom_wkt"]),
        area_ha=round(area_ha, 6),
        perimeter_m=round(perimeter_m, 3),
        perimeter_crs_epsg=perimeter_crs_epsg,
        centroid_lon=centroid_lon,
        centroid_lat=centroid_lat,
        centroid_wkt=str(row["centroid_wkt"]),
        bbox=bbox,
        label_point_lon=float(row["label_lon"]),
        label_point_lat=float(row["label_lat"]),
    )


def compute_parcel_spatial_anchors(
    db: Session,
    *,
    parcel_ids: list[uuid.UUID],
    boundaries_by_id: dict[uuid.UUID, dict[str, Any]],
) -> dict[uuid.UUID, tuple[list[float], tuple[float, float]]]:
    """Compute [min_lon, min_lat, max_lon, max_lat] bbox and ST_PointOnSurface label anchors."""
    if not parcel_ids:
        return {}

    if _db_is_postgresql(db):
        rows = db.execute(
            text(
                """
                SELECT
                    id,
                    ST_XMin(boundary) AS min_lon,
                    ST_YMin(boundary) AS min_lat,
                    ST_XMax(boundary) AS max_lon,
                    ST_YMax(boundary) AS max_lat,
                    ST_X(ST_PointOnSurface(boundary)) AS label_lon,
                    ST_Y(ST_PointOnSurface(boundary)) AS label_lat
                FROM parcels
                WHERE id IN :parcel_ids
                """
            ).bindparams(bindparam("parcel_ids", expanding=True)),
            {"parcel_ids": parcel_ids},
        ).mappings().all()
        anchors: dict[uuid.UUID, tuple[list[float], tuple[float, float]]] = {}
        for row in rows:
            pid = row["id"] if isinstance(row["id"], uuid.UUID) else uuid.UUID(str(row["id"]))
            anchors[pid] = (
                [
                    float(row["min_lon"]),
                    float(row["min_lat"]),
                    float(row["max_lon"]),
                    float(row["max_lat"]),
                ],
                (float(row["label_lon"]), float(row["label_lat"])),
            )
        return anchors

    anchors = {}
    for pid in parcel_ids:
        gj = boundaries_by_id.get(pid)
        if not gj:
            continue
        raw_rings = gj.get("coordinates", [])
        rings = [[(float(pt[0]), float(pt[1])) for pt in ring] for ring in raw_rings]
        if not rings or not rings[0]:
            continue
        anchors[pid] = (
            _compute_bbox_from_rings(rings),
            _point_on_surface_from_rings(rings),
        )
    return anchors


def validate_feature_geometry(
    db: Session,
    geometry: Any,
    *,
    expected_geometry_type: str | None = None,
) -> ValidatedFeatureGeometry:
    """Validate Point, LineString, or Polygon GeoJSON for permanent farm features."""
    if not isinstance(geometry, dict):
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Feature geometry must be a valid GeoJSON geometry object.",
        )

    serialized = _ensure_payload_size(geometry)
    geom_type = geometry.get("type")
    if geom_type not in ("Point", "LineString", "Polygon"):
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message="Feature geometry type must be one of Point, LineString, or Polygon.",
        )

    if expected_geometry_type is not None and geom_type != expected_geometry_type:
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Feature geometry type {geom_type!r} does not match expected {expected_geometry_type!r}.",
        )

    coords = geometry.get("coordinates")
    if geom_type == "Point":
        lon, lat = _validate_coord_pair(coords)
        wkt = f"POINT({lon} {lat})"
        normalized: dict[str, Any] = {"type": "Point", "coordinates": [lon, lat]}
    elif geom_type == "LineString":
        if not isinstance(coords, list) or len(coords) < 2:
            raise AppError(
                status_code=400,
                code="invalid_geometry",
                message="LineString geometry must contain at least 2 coordinate pairs.",
            )
        if len(coords) > MAX_POLYGON_VERTICES:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"LineString exceeds maximum allowed {MAX_POLYGON_VERTICES} vertices.",
            )
        parsed_line = [_validate_coord_pair(pt) for pt in coords]
        if len(set(parsed_line)) < 2:
            raise AppError(
                status_code=400,
                code="invalid_geometry",
                message="LineString geometry must have at least two distinct coordinates.",
            )
        wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in parsed_line) + ")"
        normalized = {
            "type": "LineString",
            "coordinates": [[lon, lat] for lon, lat in parsed_line],
        }
    else:
        rings, _ = validate_polygon_structure(geometry)
        normalized_rings = _normalize_rings_ccw(rings)
        wkt = _rings_to_wkt(normalized_rings)
        normalized = _rings_to_geojson(normalized_rings)

    if not _db_is_postgresql(db):
        if geom_type == "Polygon":
            poly_rings, _ = validate_polygon_structure(geometry)
            for idx, ring in enumerate(poly_rings):
                hit = _find_ring_self_intersection(ring)
                if hit is not None:
                    raise AppError(
                        status_code=400,
                        code="invalid_geometry",
                        message=(
                            f"Feature polygon is invalid: Self-intersection"
                            f"[{hit[0]:.6f} {hit[1]:.6f}] (ring {idx})."
                        ),
                    )
        return ValidatedFeatureGeometry(
            geometry_type=str(geom_type),
            geojson=normalized,
            wkt=wkt,
        )

    row = db.execute(
        text(
            """
            WITH parsed AS (
                SELECT ST_Force2D(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)) AS raw_geom
            ),
            normalized AS (
                SELECT
                    raw_geom,
                    ST_IsValid(raw_geom) AS is_valid,
                    ST_IsValidReason(raw_geom) AS valid_reason,
                    CASE
                        WHEN GeometryType(raw_geom) = 'POLYGON' THEN ST_ForcePolygonCCW(raw_geom)
                        ELSE raw_geom
                    END AS geom
                FROM parsed
            )
            SELECT
                is_valid,
                valid_reason,
                ST_AsText(geom) AS geom_wkt,
                ST_AsGeoJSON(geom) AS normalized_geojson
            FROM normalized
            """
        ),
        {"geojson": serialized},
    ).mappings().one()

    if not bool(row["is_valid"]):
        reason = str(row["valid_reason"] or "Invalid geometry topology.")
        raise AppError(
            status_code=400,
            code="invalid_geometry",
            message=f"Feature geometry is invalid: {reason}",
            details={"reason": reason},
        )

    return ValidatedFeatureGeometry(
        geometry_type=str(geom_type),
        geojson=json.loads(str(row["normalized_geojson"])),
        wkt=str(row["geom_wkt"]),
    )
