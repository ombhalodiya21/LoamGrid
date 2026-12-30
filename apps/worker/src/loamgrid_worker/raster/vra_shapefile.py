# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import shapefile  # type: ignore[import-untyped]

from loamgrid_core.models.vra import VraRateUnit
from loamgrid_core.vra.calculations import RATE_UNIT_SPECS, quantize_qty

WGS84_PRJ_WKT = (
    'GEOGCS["GCS_WGS_1984",'
    'DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433]]'
)
_ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
_MAX_STEM_LEN = 32
_DBF_FIELD_SPECS: tuple[tuple[str, str, int, int], ...] = (
    ("ZONE_ID", "C", 16, 0),
    ("ZONE_RANK", "N", 6, 0),
    ("ZONE_LBL", "C", 40, 0),
    ("RATE_HA", "N", 14, 4),
    ("RATE_UNIT", "C", 16, 0),
    ("AREA_HA", "N", 12, 4),
    ("TOT_QTY", "N", 14, 4),
    ("PROD_NAME", "C", 40, 0),
)


@dataclass(frozen=True, slots=True)
class ShapefileZoneRecord:
    """Zone geometry and tabular attributes for ESRI Shapefile serialization."""

    zone_rank: int
    zone_code: str
    zone_label: str
    target_rate_per_ha: Decimal
    area_ha: Decimal
    zone_total_quantity: Decimal
    geometry_geojson: Mapping[str, Any]


def _ring_signed_area(ring: Sequence[Sequence[float]]) -> float:
    """Compute planar shoelace signed area (>0 is CCW, <0 is CW)."""
    if len(ring) < 4:
        return 0.0
    total = 0.0
    for idx in range(len(ring) - 1):
        x1, y1 = float(ring[idx][0]), float(ring[idx][1])
        x2, y2 = float(ring[idx + 1][0]), float(ring[idx + 1][1])
        total += x1 * y2 - x2 * y1
    return total * 0.5


def truncate_utf8_bytes(text: str, max_bytes: int) -> str:
    """Truncate text cleanly at UTF-8 byte boundaries so encoded length <= max_bytes."""
    if max_bytes <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    truncated = encoded[:max_bytes]
    while truncated:
        try:
            return truncated.decode("utf-8")
        except UnicodeDecodeError:
            truncated = truncated[:-1]
    return ""


def ensure_esrifile_winding(
    ring: Sequence[Sequence[float]],
    *,
    is_hole: bool,
) -> list[list[float]]:
    """Enforce ESRI Shapefile ring orientation (CW for exterior, CCW for interior holes).

    Explicitly closes unclosed rings and returns [] for degenerate rings with < 4 vertices.
    """
    pts = [[float(pt[0]), float(pt[1])] for pt in ring]
    if len(pts) < 3:
        return []
    if pts[0] != pts[-1]:
        pts.append([pts[0][0], pts[0][1]])
    if len(pts) < 4:
        return []

    area = _ring_signed_area(pts)
    if (is_hole and area < 0.0) or (not is_hole and area > 0.0):
        pts.reverse()
    return pts


def _extract_esrifile_parts(geojson: Mapping[str, Any]) -> list[list[list[float]]]:
    gtype = str(geojson.get("type", ""))
    coords = geojson.get("coordinates")
    if not isinstance(coords, list):
        raise ValueError("Zone GeoJSON geometry is missing coordinates.")

    if gtype == "Polygon":
        polygons = [coords]
    elif gtype == "MultiPolygon":
        polygons = coords
    else:
        raise ValueError(f"Unsupported Shapefile zone geometry type: {gtype!r}")

    parts: list[list[list[float]]] = []
    for poly in polygons:
        if not poly:
            continue
        exterior = ensure_esrifile_winding(poly[0], is_hole=False)
        if not exterior:
            continue
        parts.append(exterior)
        for hole_ring in poly[1:]:
            wound_hole = ensure_esrifile_winding(hole_ring, is_hole=True)
            if wound_hole:
                parts.append(wound_hole)
    if not parts:
        raise ValueError("Zone geometry contains no valid polygon rings.")
    return parts


def build_vra_shapefile_zip(
    *,
    stem: str,
    product_name: str,
    rate_unit: VraRateUnit | str,
    zones: Sequence[ShapefileZoneRecord],
    summary_txt: str,
    manifest_json_bytes: bytes,
    attributions_txt: str = "",
) -> bytes:
    """Write a WGS84 ESRI Shapefile (.shp/.shx/.dbf/.prj/.cpg) + provenance into a deterministic ZIP."""
    if not zones:
        raise ValueError("At least one zone is required to build a VRA Shapefile.")

    unit_enum = rate_unit if isinstance(rate_unit, VraRateUnit) else VraRateUnit(str(rate_unit))
    spec = RATE_UNIT_SPECS[unit_enum]

    shp_buf = io.BytesIO()
    shx_buf = io.BytesIO()
    dbf_buf = io.BytesIO()

    writer = shapefile.Writer(
        shp=shp_buf,
        shx=shx_buf,
        dbf=dbf_buf,
        shapeType=shapefile.POLYGON,
        encoding="utf-8",
    )
    for field_name, field_type, size, decimal in _DBF_FIELD_SPECS:
        assert field_name.isascii() and field_name.isupper() and len(field_name) <= 10
        writer.field(field_name, field_type, size=size, decimal=decimal)

    clean_prod = truncate_utf8_bytes(product_name.strip(), 40)
    clean_unit = truncate_utf8_bytes(spec.display_label.strip(), 16)
    for zone in sorted(zones, key=lambda z: z.zone_rank):
        parts = _extract_esrifile_parts(zone.geometry_geojson)
        writer.poly(parts)
        writer.record(
            truncate_utf8_bytes(zone.zone_code.strip(), 16),
            int(zone.zone_rank),
            truncate_utf8_bytes(zone.zone_label.strip(), 40),
            quantize_qty(zone.target_rate_per_ha),
            clean_unit,
            quantize_qty(zone.area_ha),
            quantize_qty(zone.zone_total_quantity),
            clean_prod,
        )

    writer.close()

    clean_stem = (
        re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("._-")[:_MAX_STEM_LEN].rstrip("._-")
    )
    if not clean_stem:
        clean_stem = "loamgrid_vra"

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        entries: list[tuple[str, bytes]] = [
            (f"{clean_stem}.shp", shp_buf.getvalue()),
            (f"{clean_stem}.shx", shx_buf.getvalue()),
            (f"{clean_stem}.dbf", dbf_buf.getvalue()),
            (f"{clean_stem}.prj", WGS84_PRJ_WKT.encode("ascii")),
            (f"{clean_stem}.cpg", b"UTF-8"),
            ("PRESCRIPTION_SUMMARY.txt", summary_txt.encode("utf-8")),
            ("provenance_manifest.json", manifest_json_bytes),
            ("ATTRIBUTIONS.txt", attributions_txt.encode("utf-8")),
        ]
        for arcname, payload in entries:
            info = zipfile.ZipInfo(filename=arcname, date_time=_ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, payload)

    return zip_buf.getvalue()
