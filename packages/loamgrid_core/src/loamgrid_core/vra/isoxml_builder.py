# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from loamgrid_core.models.vra import VraRateUnit
from loamgrid_core.vra.calculations import (
    RATE_UNIT_SPECS,
    compute_iso_pdv_value,
    to_decimal,
)

_ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
_INT32_MAX = 2_147_483_647
_MAX_DESIGNATOR_LEN = 32
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class IsoxmlPrescriptionMeta:
    """Metadata needed to serialize an ISO 11783-10 v4.3 TASKDATA.XML prescription."""

    farm_name: str
    parcel_name: str
    parcel_area_ha: Decimal
    title: str
    operation_type: str
    product_name: str
    rate_unit: VraRateUnit | str
    default_out_of_zone_rate: Decimal


@dataclass(frozen=True, slots=True)
class IsoxmlZoneInput:
    """Zone polygon geometry and operator-assigned target rate for ISOXML serialization."""

    zone_rank: int
    zone_code: str
    zone_label: str
    target_rate_per_ha: Decimal
    geometry_geojson: Mapping[str, Any]


def _clean_designator(value: str, fallback: str, max_len: int = _MAX_DESIGNATOR_LEN) -> str:
    """Strip ASCII control characters and enforce ISO 11783-10 <= 32-char designator bounds."""
    cleaned = _CONTROL_CHARS_RE.sub(" ", value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = _CONTROL_CHARS_RE.sub(" ", fallback).strip()
    return cleaned[:max_len]


def _normalize_ring(raw_ring: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    pts = [(float(pt[0]), float(pt[1])) for pt in raw_ring]
    if len(pts) < 3:
        raise ValueError("Polygon ring must contain at least 3 vertices.")
    for lon, lat in pts:
        if not (-180.0 <= lon <= 180.0) or not (-90.0 <= lat <= 90.0):
            raise ValueError(f"Coordinate ({lon}, {lat}) out of WGS84 bounds.")
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    if len(pts) < 4:
        raise ValueError("Closed polygon ring must contain at least 4 coordinates.")
    return pts


def _extract_polygons(geojson: Mapping[str, Any]) -> list[list[list[tuple[float, float]]]]:
    gtype = str(geojson.get("type", ""))
    coords = geojson.get("coordinates")
    if not isinstance(coords, list):
        raise ValueError("GeoJSON geometry is missing coordinates.")

    if gtype == "Polygon":
        return [[_normalize_ring(ring) for ring in coords]]
    if gtype == "MultiPolygon":
        return [[_normalize_ring(ring) for ring in poly] for poly in coords]
    raise ValueError(f"Unsupported GeoJSON geometry type for ISOXML polygon: {gtype!r}")


def _append_polygon_element(
    parent: ET.Element,
    *,
    pln_type: str,
    rings: list[list[tuple[float, float]]],
) -> None:
    pln = ET.SubElement(parent, "PLN", {"A": pln_type})
    for ring_idx, ring in enumerate(rings):
        lsg_type = "1" if ring_idx == 0 else "2"
        lsg = ET.SubElement(pln, "LSG", {"A": lsg_type})
        for lon, lat in ring:
            ET.SubElement(
                lsg,
                "PNT",
                {
                    "A": "1",
                    "C": f"{lat:.7f}",
                    "D": f"{lon:.7f}",
                },
            )


def _format_scale(scale: Decimal) -> str:
    normalized = scale.normalize()
    if normalized == normalized.to_integral():
        return str(int(normalized))
    return format(normalized, "f").rstrip("0").rstrip(".")


def _validate_serialized_taskdata(xml_bytes: bytes) -> None:
    root = ET.fromstring(xml_bytes)
    if root.tag != "ISO11783_TaskData":
        raise ValueError(f"Unexpected ISOXML root tag: {root.tag!r}")
    if root.attrib.get("VersionMajor") != "4" or root.attrib.get("VersionMinor") != "3":
        raise ValueError("ISOXML root must declare VersionMajor='4' and VersionMinor='3'.")

    designator_checks = (
        ("FRM", "B"),
        ("PFD", "C"),
        ("PGP", "B"),
        ("PDT", "B"),
        ("VPN", "E"),
        ("TSK", "B"),
        ("TZN", "B"),
    )
    for tag, attr in designator_checks:
        for el in root.iter(tag):
            val_str = el.attrib.get(attr, "")
            if len(val_str) > _MAX_DESIGNATOR_LEN:
                raise ValueError(
                    f"ISOXML <{tag} {attr}='{val_str}'> exceeds {_MAX_DESIGNATOR_LEN} characters."
                )

    for pdv in root.iter("PDV"):
        raw_b = pdv.attrib.get("B")
        if raw_b is None:
            raise ValueError("ISOXML <PDV> missing required B attribute.")
        val = int(raw_b)
        if val < 0 or val > _INT32_MAX:
            raise ValueError(f"ISOXML <PDV> value {val} out of int32 range.")

    lsgs = list(root.iter("LSG"))
    if not lsgs:
        raise ValueError("ISOXML TASKDATA.XML must include at least one <LSG> ring.")
    for lsg in lsgs:
        pts = list(lsg.findall("PNT"))
        if len(pts) < 4:
            raise ValueError(f"ISOXML <LSG> ring has {len(pts)} points; expected >= 4.")
        for pt in pts:
            lat = float(pt.attrib["C"])
            lon = float(pt.attrib["D"])
            if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
                raise ValueError(f"ISOXML <PNT> out of WGS84 range: C={lat}, D={lon}.")
        first = (pts[0].attrib.get("C"), pts[0].attrib.get("D"))
        last = (pts[-1].attrib.get("C"), pts[-1].attrib.get("D"))
        if first != last:
            raise ValueError("ISOXML <LSG> ring is not closed (first != last).")


def build_taskdata_xml(
    prescription_meta: IsoxmlPrescriptionMeta,
    parcel_boundary_geojson: Mapping[str, Any],
    zones_with_geojson_and_rates: Sequence[IsoxmlZoneInput],
) -> bytes:
    """Serialize a bare-tag ISO 11783-10 v4.3 TASKDATA.XML document and verify round-trip parse."""
    unit_enum = (
        prescription_meta.rate_unit
        if isinstance(prescription_meta.rate_unit, VraRateUnit)
        else VraRateUnit(str(prescription_meta.rate_unit))
    )
    spec = RATE_UNIT_SPECS[unit_enum]

    root = ET.Element(
        "ISO11783_TaskData",
        {
            "VersionMajor": "4",
            "VersionMinor": "3",
            "ManagementSoftwareManufacturer": "LoamGrid",
            "ManagementSoftwareVersion": "2.2.0",
            "DataTransferOrigin": "1",
        },
    )

    farm_name = _clean_designator(prescription_meta.farm_name, "LoamGrid Farm")
    parcel_name = _clean_designator(prescription_meta.parcel_name, "LoamGrid Parcel")
    area_m2_int = max(1, int((to_decimal(prescription_meta.parcel_area_ha) * Decimal("10000")).to_integral_value()))
    title = _clean_designator(prescription_meta.title, "VRA Prescription")
    op_type = _clean_designator(str(prescription_meta.operation_type), "fertilization")
    product_name = _clean_designator(prescription_meta.product_name, "Product")
    vpn_unit_label = _clean_designator(spec.display_label, "unit")

    ET.SubElement(root, "FRM", {"A": "FRM1", "B": farm_name})

    pfd = ET.SubElement(
        root,
        "PFD",
        {
            "A": "PFD1",
            "C": parcel_name,
            "D": str(area_m2_int),
            "F": "FRM1",
        },
    )
    for poly_rings in _extract_polygons(parcel_boundary_geojson):
        _append_polygon_element(pfd, pln_type="1", rings=poly_rings)

    ET.SubElement(root, "PGP", {"A": "PGP1", "B": op_type})
    ET.SubElement(root, "PDT", {"A": "PDT1", "B": product_name, "C": "PGP1"})
    ET.SubElement(
        root,
        "VPN",
        {
            "A": "VPN1",
            "B": "0",
            "C": _format_scale(spec.vpn_display_scale),
            "D": "2",
            "E": vpn_unit_label,
        },
    )

    tsk = ET.SubElement(
        root,
        "TSK",
        {
            "A": "TSK1",
            "B": title,
            "E": "FRM1",
            "F": "PFD1",
            "G": "1",
            "I": "0",
            "J": "0",
        },
    )
    ET.SubElement(tsk, "PAN", {"A": "PDT1", "C": "1"})

    # Default fail-closed out-of-zone treatment zone (TZN A="0")
    default_pdv = compute_iso_pdv_value(prescription_meta.default_out_of_zone_rate, unit_enum)
    tzn_default = ET.SubElement(tsk, "TZN", {"A": "0", "B": "Out of Zone Default"})
    ET.SubElement(
        tzn_default,
        "PDV",
        {
            "A": spec.iso_ddi_hex,
            "B": str(default_pdv),
            "C": "PDT1",
            "E": "VPN1",
        },
    )

    sorted_zones = sorted(zones_with_geojson_and_rates, key=lambda z: z.zone_rank)
    if not sorted_zones:
        raise ValueError("At least one zone is required to build ISOXML TASKDATA.XML.")

    for zone in sorted_zones:
        if zone.zone_rank <= 0:
            raise ValueError("Zone rank must be >= 1 so TZN A='0' remains reserved for out-of-zone default.")
        rate_pdv = compute_iso_pdv_value(zone.target_rate_per_ha, unit_enum)
        tzn_label = _clean_designator(
            f"{zone.zone_code} {zone.zone_label}",
            zone.zone_code or f"Zone {zone.zone_rank}",
        )
        tzn = ET.SubElement(tsk, "TZN", {"A": str(zone.zone_rank), "B": tzn_label})
        ET.SubElement(
            tzn,
            "PDV",
            {
                "A": spec.iso_ddi_hex,
                "B": str(rate_pdv),
                "C": "PDT1",
                "E": "VPN1",
            },
        )
        for poly_rings in _extract_polygons(zone.geometry_geojson):
            _append_polygon_element(tzn, pln_type="6", rings=poly_rings)

    ET.indent(root, space="  ")
    raw_xml = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    xml_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n' + bytes(raw_xml)
    _validate_serialized_taskdata(xml_bytes)
    return xml_bytes


def package_isoxml_zip(
    taskdata_xml_bytes: bytes,
    summary_txt: str,
    manifest_json_bytes: bytes,
    attributions_txt: str = "",
) -> bytes:
    """Package TASKDATA/TASKDATA.XML and provenance companion files into a deterministic ZIP."""
    _validate_serialized_taskdata(taskdata_xml_bytes)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        entries: list[tuple[str, bytes]] = [
            ("TASKDATA/TASKDATA.XML", taskdata_xml_bytes),
            ("PRESCRIPTION_SUMMARY.txt", summary_txt.encode("utf-8")),
            ("provenance_manifest.json", manifest_json_bytes),
            ("ATTRIBUTIONS.txt", attributions_txt.encode("utf-8")),
        ]
        for arcname, payload in entries:
            info = zipfile.ZipInfo(filename=arcname, date_time=_ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, payload)
    return buf.getvalue()
