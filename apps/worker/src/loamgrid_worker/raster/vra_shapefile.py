# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import io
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


def ensure_esrifile_winding(
    ring: Sequence[Sequence[float]],
    *,
    is_hole: bool,
) -> list[list[float]]:
    """Enforce ESRI Shapefile ring orientation (CW for exterior, CCW for interior holes)."""
    pts = [[float(pt[0]), float(pt[1])] for pt in ring]
    if len(pts) < 3:
        raise ValueError("Shapefile polygon ring must have at least 3 vertices.")
    if pts[0] != pts[-1]:
        pts.append([pts[0][0], pts[0][1]])
    if len(pts) < 4:
        raise ValueError("Closed Shapefile polygon ring must have at least 4 coordinates.")

    area = _ring_signed_area(pts)
    if is_hole and area < 0.0 or not is_hole and area > 0.0:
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
        for ring_idx, raw_ring in enumerate(poly):
            parts.append(ensure_esrifile_winding(raw_ring, is_hole=(ring_idx > 0)))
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
    # Strict <= 10 character DBF field names
    writer.field("ZONE_ID", "C", size=16)
    writer.field("ZONE_RANK", "N", size=6, decimal=0)
    writer.field("ZONE_LBL", "C", size=80)
    writer.field("RATE_HA", "N", size=14, decimal=4)
    writer.field("RATE_UNIT", "C", size=16)
    writer.field("AREA_HA", "N", size=12, decimal=4)
    writer.field("TOT_QTY", "N", size=14, decimal=4)
    writer.field("PROD_NAME", "C", size=80)

    clean_prod = product_name.strip()[:80]
    for zone in sorted(zones, key=lambda z: z.zone_rank):
        parts = _extract_esrifile_parts(zone.geometry_geojson)
        writer.poly(parts)
        writer.record(
            zone.zone_code[:16],
            int(zone.zone_rank),
            zone.zone_label[:80],
            quantize_qty(zone.target_rate_per_ha),
            spec.display_label[:16],
            quantize_qty(zone.area_ha),
            quantize_qty(zone.zone_total_quantity),
            clean_prod,
        )

    writer.close()

    clean_stem = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in stem).strip("._-")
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
