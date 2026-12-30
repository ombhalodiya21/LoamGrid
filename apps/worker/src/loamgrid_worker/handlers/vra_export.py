# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import json
import logging
import re
import struct
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from geoalchemy2 import WKBElement
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from loamgrid_core.exports.manifest import NOTICE_ATTRIBUTIONS, render_attributions_txt
from loamgrid_core.models.exports import ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmQuota
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import RasterAsset
from loamgrid_core.models.scouting import Attachment, AttachmentStatus
from loamgrid_core.models.vra import (
    VraExportFormat,
    VraPrescription,
    VraPrescriptionStatus,
    VraZoneRate,
)
from loamgrid_core.models.zones import ZoneMap
from loamgrid_core.vra.calculations import (
    RATE_UNIT_SPECS,
    VRA_ADVISORY_BOUNDARY_NOTE,
    VRA_METHOD_VERSION,
    compute_prescription_totals,
    render_prescription_summary_txt,
    to_decimal,
)
from loamgrid_core.vra.isoxml_builder import (
    IsoxmlPrescriptionMeta,
    IsoxmlZoneInput,
    build_taskdata_xml,
    package_isoxml_zip,
)
from loamgrid_worker.raster.vra_shapefile import (
    ShapefileZoneRecord,
    build_vra_shapefile_zip,
)

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

logger = logging.getLogger(__name__)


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


def _decode_wkb_geojson(raw: bytes) -> dict[str, Any]:
    if len(raw) < 5:
        raise ValueError("WKB buffer too short.")
    endian = "<" if raw[0] == 1 else ">"
    (raw_type,) = struct.unpack_from(f"{endian}I", raw, 1)
    has_srid = bool(raw_type & 0x20000000)
    geom_type = raw_type & 0xFF
    offset = 9 if has_srid else 5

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
            sub_rings: list[list[list[float]]] = []
            for _ in range(num_rings):
                ring, offset = _read_wkb_ring(raw, offset, sub_endian)
                sub_rings.append(ring)
            polys.append(sub_rings)
        return {"type": "MultiPolygon", "coordinates": polys}
    raise ValueError(f"Unsupported WKB geometry type code: {geom_type}")


def _parse_wkt_pair(token: str) -> list[float]:
    parts = token.strip().split()
    if len(parts) < 2:
        raise ValueError(f"Invalid WKT coordinate: {token!r}")
    return [float(parts[0]), float(parts[1])]


def _decode_geometry(element: WKBElement | str | object) -> dict[str, Any]:
    if isinstance(element, WKBElement):
        data = element.data
        if isinstance(data, (bytes, bytearray, memoryview)):
            return _decode_wkb_geojson(bytes(data))
        if isinstance(data, str):
            try:
                return _decode_wkb_geojson(bytes.fromhex(data))
            except ValueError:
                element = data
    if isinstance(element, (bytes, bytearray, memoryview)):
        return _decode_wkb_geojson(bytes(element))

    cleaned = str(element).strip()
    if cleaned.upper().startswith("SRID="):
        _, _, cleaned = cleaned.partition(";")
        cleaned = cleaned.strip()

    upper = cleaned.upper()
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

    raise ValueError(f"Unsupported geometry format: {type(element).__name__}")


def _slug_stem(parcel_code: str, title: str, prescription_id: uuid.UUID) -> str:
    raw = f"{parcel_code}_{title}_{str(prescription_id)[:8]}".lower()
    clean = re.sub(r"[^a-z0-9_-]+", "_", raw).strip("._-")
    return (clean[:32] or f"vra_{str(prescription_id)[:8]}").rstrip("._-")


def _fail_prescription(
    session: Session,
    prescription_id: uuid.UUID,
    *,
    error_code: str,
    error_message: str,
) -> None:
    row = session.get(VraPrescription, prescription_id)
    if row is not None and row.archived_at is None:
        row.status = VraPrescriptionStatus.FAILED
        row.error_code = error_code[:64]
        row.error_message = error_message[:240]
        row.updated_at = datetime.now(UTC)
        session.commit()


def _load_geojson_geometries(
    session: Session,
    *,
    parcel: Parcel,
    zone_rates: list[VraZoneRate],
) -> tuple[dict[str, Any], dict[uuid.UUID, dict[str, Any]]]:
    is_pg = session.bind is not None and session.bind.dialect.name == "postgresql"
    if is_pg:
        parcel_json: object = session.execute(
            text("SELECT ST_AsGeoJSON(boundary) FROM parcels WHERE id = :pid"),
            {"pid": parcel.id},
        ).scalar_one()
        parcel_geojson = json.loads(str(parcel_json))

        zone_rows = (
            session.execute(
                text(
                    "SELECT id, ST_AsGeoJSON(geometry) AS geojson "
                    "FROM vra_zone_rates WHERE prescription_id = :rx_id"
                ),
                {"rx_id": zone_rates[0].prescription_id},
            )
            .mappings()
            .all()
        )
        zone_geoms: dict[uuid.UUID, dict[str, Any]] = {}
        for row in zone_rows:
            zid = row["id"] if isinstance(row["id"], uuid.UUID) else uuid.UUID(str(row["id"]))
            zone_geoms[zid] = json.loads(str(row["geojson"]))
        return parcel_geojson, zone_geoms

    parcel_geojson = _decode_geometry(parcel.boundary)
    zone_geoms = {zr.id: _decode_geometry(zr.geometry) for zr in zone_rates}
    return parcel_geojson, zone_geoms


def _sum_other_storage_bytes(
    session: Session,
    *,
    farm_id: uuid.UUID,
    exclude_prescription_id: uuid.UUID,
    now: datetime,
) -> int:
    raster_bytes = session.execute(
        select(func.coalesce(func.sum(RasterAsset.byte_size), 0)).where(
            RasterAsset.farm_id == farm_id
        )
    ).scalar_one()
    export_bytes = session.execute(
        select(func.coalesce(func.sum(ResearchExport.byte_size), 0)).where(
            ResearchExport.farm_id == farm_id,
            ResearchExport.archived_at.is_(None),
            ResearchExport.status == ExportStatus.SUCCEEDED,
            or_(
                ResearchExport.expires_at.is_(None),
                ResearchExport.expires_at > now,
            ),
        )
    ).scalar_one()
    attachment_bytes = session.execute(
        select(func.coalesce(func.sum(Attachment.byte_size), 0)).where(
            Attachment.farm_id == farm_id,
            Attachment.archived_at.is_(None),
            Attachment.status == AttachmentStatus.READY,
        )
    ).scalar_one()
    other_vra_bytes = session.execute(
        select(
            func.coalesce(
                func.sum(VraPrescription.shapefile_byte_size + VraPrescription.isoxml_byte_size),
                0,
            )
        ).where(
            VraPrescription.farm_id == farm_id,
            VraPrescription.id != exclude_prescription_id,
            VraPrescription.archived_at.is_(None),
            VraPrescription.status == VraPrescriptionStatus.READY,
            or_(
                VraPrescription.expires_at.is_(None),
                VraPrescription.expires_at > now,
            ),
        )
    ).scalar_one()
    return (
        int(raster_bytes or 0)
        + int(export_bytes or 0)
        + int(attachment_bytes or 0)
        + int(other_vra_bytes or 0)
    )


def handle_export_vra_prescription(
    job: Job,
    ctx: WorkerContext,
) -> dict[str, Any]:
    """Generate ESRI Shapefile ZIP and/or ISO 11783-10 ISOXML ZIP for an approved VRA prescription."""
    from loamgrid_worker.runner import PermanentJobError

    if ctx.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for VRA export.")

    raw_rx_id = job.payload.get("prescription_id") or job.resource_id
    if raw_rx_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="export.vra_prescription payload is missing prescription_id.",
        )

    rx_id = raw_rx_id if isinstance(raw_rx_id, uuid.UUID) else uuid.UUID(str(raw_rx_id))
    ctx.update_progress(job.id, progress_pct=15, stage_label="loading_prescription")

    with ctx.session_factory() as session:
        rx = session.get(VraPrescription, rx_id)
        if rx is None:
            raise PermanentJobError(
                error_code="vra_prescription_not_found",
                message=f"VRA prescription {rx_id} no longer exists.",
            )
        parcel = session.get(Parcel, rx.parcel_id)
        farm = session.get(Farm, rx.farm_id)
        zone_map = session.get(ZoneMap, rx.zone_map_id)
        if (
            rx.archived_at is not None
            or parcel is None
            or parcel.archived_at is not None
            or farm is None
            or farm.archived_at is not None
        ):
            logger.info("Skipping export.vra_prescription for archived prescription %s", rx_id)
            return {"prescription_id": str(rx_id), "status": "archived"}

        zone_rates = list(
            session.execute(
                select(VraZoneRate)
                .where(VraZoneRate.prescription_id == rx.id)
                .order_by(VraZoneRate.zone_rank.asc())
            )
            .scalars()
            .all()
        )
        if not zone_rates:
            _fail_prescription(
                session,
                rx_id,
                error_code="preflight_validation_failed",
                error_message="Prescription has no zone rate snapshots.",
            )
            raise PermanentJobError(
                error_code="preflight_validation_failed",
                message="Prescription has no zone rate snapshots.",
            )

        if not rx.label_safety_acknowledged:
            _fail_prescription(
                session,
                rx_id,
                error_code="preflight_validation_failed",
                error_message="Operator label-compliance acknowledgment is required before export.",
            )
            raise PermanentJobError(
                error_code="preflight_validation_failed",
                message="Operator label-compliance acknowledgment is required before export.",
            )

        for zr in zone_rates:
            if zr.target_rate_per_ha is None:
                _fail_prescription(
                    session,
                    rx_id,
                    error_code="preflight_validation_failed",
                    error_message=f"Zone {zr.zone_code} is missing an operator-assigned target rate.",
                )
                raise PermanentJobError(
                    error_code="preflight_validation_failed",
                    message=f"Zone {zr.zone_code} is missing an operator-assigned target rate.",
                )
            if rx.max_allowed_rate is not None and to_decimal(zr.target_rate_per_ha) > to_decimal(
                rx.max_allowed_rate
            ):
                _fail_prescription(
                    session,
                    rx_id,
                    error_code="preflight_validation_failed",
                    error_message=(
                        f"Zone {zr.zone_code} rate {zr.target_rate_per_ha} exceeds max_allowed_rate "
                        f"{rx.max_allowed_rate}."
                    ),
                )
                raise PermanentJobError(
                    error_code="preflight_validation_failed",
                    message=f"Zone {zr.zone_code} rate exceeds max_allowed_rate.",
                )

        rx.status = VraPrescriptionStatus.EXPORTING
        rx.error_code = None
        rx.error_message = None
        rx.updated_at = datetime.now(UTC)
        session.commit()

        totals = compute_prescription_totals(
            [(zr.area_ha, zr.target_rate_per_ha) for zr in zone_rates],
            rx.rate_unit,
        )
        parcel_geojson, zone_geoms = _load_geojson_geometries(
            session, parcel=parcel, zone_rates=zone_rates
        )

        farm_name = farm.name
        parcel_name = parcel.name
        parcel_code = parcel.parcel_code
        parcel_area_ha = to_decimal(parcel.area_ha)
        farm_country = farm.country_code
        farm_tz = farm.timezone
        source_scenes = list(zone_map.source_scene_ids_json or []) if zone_map else []
        export_format = rx.export_format
        rate_unit = rx.rate_unit
        operation_type = rx.operation_type
        title = rx.title
        product_name = rx.product_name
        default_rate = to_decimal(rx.default_out_of_zone_rate)
        max_allowed = to_decimal(rx.max_allowed_rate) if rx.max_allowed_rate is not None else None
        effective_native_res_m = int(rx.effective_native_resolution_m)
        source_scene_count = int(rx.source_scene_count)
        zone_map_id_str = str(rx.zone_map_id)
        approved_at_str = rx.approved_at.astimezone(UTC).isoformat().replace("+00:00", "Z") if rx.approved_at else None
        notes_str = rx.notes

        zone_summary_rows = [
            (
                zr.zone_code,
                zr.zone_label,
                to_decimal(zr.area_ha),
                to_decimal(zr.target_rate_per_ha) if zr.target_rate_per_ha is not None else None,
                totals.zone_total_quantities[idx],
                zr.rationale,
            )
            for idx, zr in enumerate(zone_rates)
        ]
        shapefile_records = [
            ShapefileZoneRecord(
                zone_rank=zr.zone_rank,
                zone_code=zr.zone_code,
                zone_label=zr.zone_label,
                target_rate_per_ha=to_decimal(zr.target_rate_per_ha or Decimal("0")),
                area_ha=to_decimal(zr.area_ha),
                zone_total_quantity=totals.zone_total_quantities[idx] or Decimal("0"),
                geometry_geojson=zone_geoms[zr.id],
            )
            for idx, zr in enumerate(zone_rates)
        ]
        isoxml_zones = [
            IsoxmlZoneInput(
                zone_rank=zr.zone_rank,
                zone_code=zr.zone_code,
                zone_label=zr.zone_label,
                target_rate_per_ha=to_decimal(zr.target_rate_per_ha or Decimal("0")),
                geometry_geojson=zone_geoms[zr.id],
            )
            for zr in zone_rates
        ]

    ctx.update_progress(job.id, progress_pct=45, stage_label="building_vra_archives")

    now = datetime.now(UTC)
    spec = RATE_UNIT_SPECS[rate_unit]
    stem = _slug_stem(parcel_code, title, rx_id)

    summary_txt = render_prescription_summary_txt(
        prescription_id=str(rx_id),
        title=title,
        farm_name=farm_name,
        parcel_name=parcel_name,
        zone_map_id=zone_map_id_str,
        operation_type=operation_type.value,
        product_name=product_name,
        rate_unit=rate_unit,
        default_out_of_zone_rate=default_rate,
        max_allowed_rate=max_allowed,
        total_area_ha=totals.total_area_ha,
        total_product_quantity=totals.total_product_quantity,
        weighted_avg_rate=totals.weighted_avg_rate,
        effective_native_resolution_m=effective_native_res_m,
        source_scene_count=source_scene_count,
        zone_rows=zone_summary_rows,
        approved_at_utc=approved_at_str,
        notes=notes_str,
    )

    manifest_dict: dict[str, Any] = {
        "export_id": str(rx_id),
        "prescription_id": str(rx_id),
        "schema_version": "1.0",
        "method_version": VRA_METHOD_VERSION,
        "generated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "unit_system": "SI (canonical)",
        "crs": "EPSG:4326 (WGS84)",
        "farm": {
            "id": str(rx.farm_id),
            "name": farm_name,
            "country_code": farm_country,
            "timezone": farm_tz,
        },
        "parcel": {
            "id": str(rx.parcel_id),
            "code": parcel_code,
            "name": parcel_name,
        },
        "source_zone_map": {
            "zone_map_id": zone_map_id_str,
            "source_scene_count": source_scene_count,
            "source_scene_ids": [
                str(ref.get("stac_item_id", ""))
                for ref in source_scenes
                if isinstance(ref, dict) and ref.get("stac_item_id")
            ],
            "effective_native_resolution_m": effective_native_res_m,
            "resolution_disclosure": (
                "Source zones include 20 m native Sentinel-2 SWIR/red-edge bands (NDMI/NDRE) "
                "bilinearly resampled to 10 m; resampling does not add 10 m spatial detail."
                if effective_native_res_m == 20
                else f"Source zones derived at {effective_native_res_m} m native resolution."
            ),
        },
        "prescription": {
            "title": title,
            "product_name": product_name,
            "operation_type": operation_type.value,
            "rate_unit": rate_unit.value,
            "display_unit": spec.display_label,
            "total_area_ha": str(totals.total_area_ha),
            "total_product_quantity": str(totals.total_product_quantity),
            "total_product_unit": totals.total_product_unit,
            "weighted_avg_rate": str(totals.weighted_avg_rate),
            "default_out_of_zone_rate": str(default_rate),
            "max_allowed_rate": str(max_allowed) if max_allowed is not None else None,
            "human_in_the_loop_verified": True,
            "approved_at_utc": approved_at_str,
        },
        "isoxml_encoding": {
            "standard": "ISO 11783-10 v4.3",
            "ddi_hex": spec.iso_ddi_hex,
            "base_unit": spec.iso_base_unit,
            "scale_resolution": str(spec.iso_resolution),
            "pdv_multiplier": str(spec.pdv_multiplier),
        },
        "epistemic_guarantees": {
            "human_in_the_loop_rates": (
                "All per-zone application rates were explicitly authored and verified by the "
                "operator against product label safety bounds; LoamGrid never auto-prescribes rates."
            ),
            "immutable_zone_snapshot": (
                "Zone geometries and geodesic areas were snapshotted at prescription creation so "
                "subsequent management zone merges cannot alter approved prescription boundaries."
            ),
        },
        "attributions": [dict(item) for item in NOTICE_ATTRIBUTIONS],
        "advisory_boundary_note": VRA_ADVISORY_BOUNDARY_NOTE,
    }
    manifest_bytes = json.dumps(manifest_dict, indent=2).encode("utf-8")
    attributions_txt = render_attributions_txt(manifest_dict)

    shp_bytes: bytes | None = None
    shp_filename: str | None = None
    shp_sha256: str | None = None
    iso_bytes: bytes | None = None
    iso_filename: str | None = None
    iso_sha256: str | None = None

    if export_format in (VraExportFormat.SHAPEFILE_ZIP, VraExportFormat.BOTH):
        shp_bytes = build_vra_shapefile_zip(
            stem=stem,
            product_name=product_name,
            rate_unit=rate_unit,
            zones=shapefile_records,
            summary_txt=summary_txt,
            manifest_json_bytes=manifest_bytes,
            attributions_txt=attributions_txt,
        )
        shp_filename = f"{stem}_shapefile.zip"
        shp_sha256 = hashlib.sha256(shp_bytes).hexdigest()

    if export_format in (VraExportFormat.ISOXML_ZIP, VraExportFormat.BOTH):
        taskdata_xml = build_taskdata_xml(
            IsoxmlPrescriptionMeta(
                farm_name=farm_name,
                parcel_name=parcel_name,
                parcel_area_ha=parcel_area_ha,
                title=title,
                operation_type=operation_type.value,
                product_name=product_name,
                rate_unit=rate_unit,
                default_out_of_zone_rate=default_rate,
            ),
            parcel_geojson,
            isoxml_zones,
        )
        iso_bytes = package_isoxml_zip(
            taskdata_xml,
            summary_txt,
            manifest_bytes,
            attributions_txt,
        )
        iso_filename = f"{stem}_isoxml.zip"
        iso_sha256 = hashlib.sha256(iso_bytes).hexdigest()

    new_total_bytes = (len(shp_bytes) if shp_bytes else 0) + (len(iso_bytes) if iso_bytes else 0)

    # Storage quota check BEFORE uploading to S3
    with ctx.session_factory() as session:
        quota = session.execute(
            select(FarmQuota).where(FarmQuota.farm_id == rx.farm_id)
        ).scalar_one_or_none()
        if quota is not None:
            existing_bytes = _sum_other_storage_bytes(
                session,
                farm_id=rx.farm_id,
                exclude_prescription_id=rx.id,
                now=now,
            )
            projected_mb = (existing_bytes + new_total_bytes) / (1024.0 * 1024.0)
            if projected_mb > float(quota.max_storage_mb):
                msg = (
                    f"VRA export ({new_total_bytes} bytes) would exceed farm storage quota "
                    f"({quota.max_storage_mb} MB)."
                )
                _fail_prescription(
                    session,
                    rx_id,
                    error_code="storage_quota_exceeded",
                    error_message=msg,
                )
                raise PermanentJobError(error_code="storage_quota_exceeded", message=msg)

    ctx.update_progress(job.id, progress_pct=75, stage_label="uploading_vra_archives")

    uploaded_keys: list[str] = []
    shp_key: str | None = None
    iso_key: str | None = None

    def _cleanup_uploaded() -> None:
        for key in uploaded_keys:
            try:
                ctx.storage_adapter.delete_object(key)
            except Exception:  # noqa: BLE001
                logger.warning("Failed to rollback VRA S3 object %s", key)

    try:
        if shp_bytes is not None and shp_filename is not None:
            shp_key = f"vra/{rx.farm_id}/{rx.id}/{shp_filename}"
            ctx.storage_adapter.put_bytes(shp_key, shp_bytes, content_type="application/zip")
            uploaded_keys.append(shp_key)

        if iso_bytes is not None and iso_filename is not None:
            iso_key = f"vra/{rx.farm_id}/{rx.id}/{iso_filename}"
            ctx.storage_adapter.put_bytes(iso_key, iso_bytes, content_type="application/zip")
            uploaded_keys.append(iso_key)

        expires_at = now + timedelta(days=ctx.settings.EXPORT_RETENTION_DAYS)

        with ctx.session_factory() as session:
            is_pg = session.bind is not None and session.bind.dialect.name == "postgresql"
            stmt = select(VraPrescription).where(VraPrescription.id == rx_id)
            if is_pg:
                stmt = stmt.with_for_update()
            locked_rx = session.execute(stmt).scalar_one_or_none()
            locked_parcel = session.get(Parcel, rx.parcel_id)
            if (
                locked_rx is None
                or locked_rx.archived_at is not None
                or locked_parcel is None
                or locked_parcel.archived_at is not None
            ):
                session.rollback()
                _cleanup_uploaded()
                return {"prescription_id": str(rx_id), "status": "archived"}

            quota_stmt = select(FarmQuota).where(FarmQuota.farm_id == rx.farm_id)
            if is_pg:
                quota_stmt = quota_stmt.with_for_update()
            locked_quota = session.execute(quota_stmt).scalar_one_or_none()
            if locked_quota is not None:
                existing_bytes = _sum_other_storage_bytes(
                    session,
                    farm_id=rx.farm_id,
                    exclude_prescription_id=rx.id,
                    now=now,
                )
                projected_mb = (existing_bytes + new_total_bytes) / (1024.0 * 1024.0)
                if projected_mb > float(locked_quota.max_storage_mb):
                    msg = (
                        f"VRA export ({new_total_bytes} bytes) would exceed farm storage quota "
                        f"({locked_quota.max_storage_mb} MB)."
                    )
                    session.rollback()
                    _cleanup_uploaded()
                    _fail_prescription(
                        session,
                        rx_id,
                        error_code="storage_quota_exceeded",
                        error_message=msg,
                    )
                    raise PermanentJobError(error_code="storage_quota_exceeded", message=msg)

            locked_rx.status = VraPrescriptionStatus.READY
            locked_rx.shapefile_object_key = shp_key
            locked_rx.shapefile_filename = shp_filename
            locked_rx.shapefile_byte_size = len(shp_bytes) if shp_bytes else 0
            locked_rx.shapefile_sha256 = shp_sha256
            locked_rx.isoxml_object_key = iso_key
            locked_rx.isoxml_filename = iso_filename
            locked_rx.isoxml_byte_size = len(iso_bytes) if iso_bytes else 0
            locked_rx.isoxml_sha256 = iso_sha256
            locked_rx.total_area_ha = totals.total_area_ha
            locked_rx.total_product_quantity = totals.total_product_quantity
            locked_rx.total_product_unit = totals.total_product_unit
            locked_rx.weighted_avg_rate = totals.weighted_avg_rate
            locked_rx.completed_at = now
            locked_rx.expires_at = expires_at
            locked_rx.error_code = None
            locked_rx.error_message = None
            locked_rx.updated_at = now
            session.commit()
    except PermanentJobError:
        _cleanup_uploaded()
        raise
    except Exception:
        _cleanup_uploaded()
        raise

    return {
        "prescription_id": str(rx_id),
        "status": VraPrescriptionStatus.READY.value,
        "export_format": export_format.value,
        "shapefile_byte_size": len(shp_bytes) if shp_bytes else 0,
        "isoxml_byte_size": len(iso_bytes) if iso_bytes else 0,
        "shapefile_sha256": shp_sha256,
        "isoxml_sha256": iso_sha256,
    }
