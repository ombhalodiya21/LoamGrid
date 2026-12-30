# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.vra import (
    ArchiveVraPrescriptionResponse,
    CloneVraPrescriptionRequest,
    CreateVraPrescriptionRequest,
    CurrencyEstimatedCostItem,
    ExportVraPrescriptionRequest,
    UpdateVraPrescriptionRequest,
    VraInventoryCheckResponse,
    VraInventorySanityItem,
    VraPrescriptionDetailData,
    VraPrescriptionDetailResponse,
    VraPrescriptionDownloadResponse,
    VraPrescriptionExportData,
    VraPrescriptionExportResponse,
    VraPrescriptionListData,
    VraPrescriptionListResponse,
    VraPrescriptionSummaryItem,
    VraRateGeoJsonFeature,
    VraRateGeoJsonFeatureCollection,
    VraRateGeoJsonFeatureProperties,
    VraZoneRateItem,
)
from loamgrid_api.schemas.zones import GeoJsonMultiPolygon
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.geometry_service import decode_geometry_element
from loamgrid_api.services.zone_service import COPERNICUS_ATTRIBUTION
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter, sanitize_download_filename
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.operations import InputCatalogItem, InventoryLot
from loamgrid_core.models.parcels import Parcel, Season
from loamgrid_core.models.vra import (
    VraExportFormat,
    VraPrescription,
    VraPrescriptionStatus,
    VraZoneRate,
)
from loamgrid_core.models.zones import ManagementZone, ZoneMap, ZoneMapStatus
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ProvenanceEnvelope,
    UncertaintySpec,
)
from loamgrid_core.vra.calculations import (
    RATE_UNIT_SPECS,
    VRA_ADVISORY_BOUNDARY_NOTE,
    VRA_METHOD_VERSION,
    InventoryLotInput,
    compute_prescription_totals,
    evaluate_inventory_sanity,
    quantize_qty,
    to_decimal,
)

logger = logging.getLogger(__name__)


def _db_is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _lock_prescription_for_update(db: Session, prescription_id: uuid.UUID) -> VraPrescription:
    stmt = select(VraPrescription).where(
        VraPrescription.id == prescription_id,
        VraPrescription.archived_at.is_(None),
    )
    if _db_is_postgresql(db):
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    locked = db.execute(stmt).scalar_one_or_none()
    if locked is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="VRA prescription not found.",
        )
    return locked


def _format_copy_title(source_title: str) -> str:
    suffix = " (Copy)"
    max_base = 140 - len(suffix)
    base = source_title.strip()[:max_base].rstrip()
    return f"{base}{suffix}" if base else "VRA Prescription (Copy)"


def _format_rate_number(val: Decimal) -> str:
    s = format(quantize_qty(val), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def _build_vra_provenance(
    *,
    parcel: Parcel,
    prescription: VraPrescription | None = None,
    zone_rates: list[VraZoneRate] | None = None,
    missing_inputs: list[str] | None = None,
) -> ProvenanceEnvelope:
    now_utc = datetime.now(UTC)
    if prescription is not None:
        native_res = float(prescription.effective_native_resolution_m)
        resampling = "bilinear" if prescription.effective_native_resolution_m == 20 else None
        retrieved_at = _ensure_utc(prescription.completed_at or prescription.updated_at)
        observed_at = _ensure_utc(prescription.approved_at or prescription.created_at)
        source_id = (
            f"vra_prescription:{prescription.id} (zone_map:{prescription.zone_map_id}, "
            f"{prescription.source_scene_count} scenes)"
        )
        badge = (
            EpistemicBadge.INSUFFICIENT_INPUTS
            if (zone_rates and any(z.target_rate_per_ha is None for z in zone_rates))
            else EpistemicBadge.ESTIMATED
        )
        notes = (
            f"Operator-assigned VRA rates over {prescription.source_scene_count}-scene "
            f"management zone snapshot ({native_res:.0f} m native resolution)."
        )
        if prescription.effective_native_resolution_m == 20:
            notes += " 20 m SWIR/red-edge zones resampled bilinearly; resampling does not add 10 m detail."
    else:
        native_res = None
        resampling = None
        retrieved_at = now_utc
        observed_at = now_utc
        source_id = f"parcel:{parcel.id}:vra_prescriptions"
        badge = EpistemicBadge.ESTIMATED
        notes = "Human-in-the-loop variable-rate application prescriptions."

    assumptions = [
        "All zone rates are explicitly authored by the operator; LoamGrid never auto-prescribes rates.",
        "Zone polygons and geodesic areas are snapshotted at prescription creation for immutability.",
        "Totals and inventory checks use exact Decimal arithmetic (ROUND_HALF_UP).",
    ]
    if prescription is not None and prescription.effective_native_resolution_m == 20:
        assumptions.append(
            "Source management zones incorporate 20 m native Sentinel-2 bands (NDMI/NDRE)."
        )

    return ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=badge,
        source_name="LoamGrid Human-in-the-Loop VRA Builder & Sentinel-2 Zone Snapshot",
        source_identifier=source_id,
        source_citation=COPERNICUS_ATTRIBUTION,
        retrieved_at=retrieved_at,
        observed_at=observed_at,
        method_name="Operator-Assigned VRA Prescription, Decimal Inventory Check & ISOXML/Shapefile Export",
        method_version=VRA_METHOD_VERSION,
        spatial_resolution_m=native_res,
        resampling_method=resampling,
        uncertainty=UncertaintySpec(
            metric="source_scene_count",
            value=float(prescription.source_scene_count) if prescription else None,
            unit="scenes",
            notes=notes,
        ),
        assumptions=assumptions,
        missing_inputs=list(missing_inputs or []),
        advisory_boundary_note=VRA_ADVISORY_BOUNDARY_NOTE,
    )


def _decode_rate_geojson_map(
    db: Session,
    zone_rates: list[VraZoneRate],
) -> dict[uuid.UUID, GeoJsonMultiPolygon]:
    if not zone_rates:
        return {}
    if _db_is_postgresql(db):
        rows = (
            db.execute(
                text(
                    """
                    SELECT id, ST_AsGeoJSON(geometry) AS geojson
                    FROM vra_zone_rates
                    WHERE id = ANY(:rate_ids)
                    """
                ),
                {"rate_ids": [zr.id for zr in zone_rates]},
            )
            .mappings()
            .all()
        )
        out: dict[uuid.UUID, GeoJsonMultiPolygon] = {}
        for row in rows:
            zid = row["id"] if isinstance(row["id"], uuid.UUID) else uuid.UUID(str(row["id"]))
            parsed = json.loads(str(row["geojson"]))
            if parsed.get("type") == "Polygon":
                parsed = {"type": "MultiPolygon", "coordinates": [parsed["coordinates"]]}
            out[zid] = GeoJsonMultiPolygon.model_validate(parsed)
        return out

    out_sqlite: dict[uuid.UUID, GeoJsonMultiPolygon] = {}
    for zr in zone_rates:
        decoded = decode_geometry_element(zr.geometry)
        if decoded.get("type") == "Polygon":
            decoded = {"type": "MultiPolygon", "coordinates": [decoded["coordinates"]]}
        out_sqlite[zr.id] = GeoJsonMultiPolygon.model_validate(decoded)
    return out_sqlite


def _compute_inventory_check_for_prescription(
    db: Session,
    *,
    farm: Farm,
    prescription: VraPrescription,
) -> VraInventorySanityItem:
    catalog_unit: str | None = None
    lot_inputs: list[InventoryLotInput] = []

    if prescription.input_item_id is not None:
        item = db.get(InputCatalogItem, prescription.input_item_id)
        if item is not None and item.farm_id == farm.id and item.archived_at is None:
            catalog_unit = item.unit.value
            lots = list(
                db.execute(
                    select(InventoryLot)
                    .where(
                        InventoryLot.farm_id == farm.id,
                        InventoryLot.input_item_id == item.id,
                        InventoryLot.archived_at.is_(None),
                    )
                    .order_by(InventoryLot.purchased_at.asc(), InventoryLot.batch_code.asc())
                )
                .scalars()
                .all()
            )
            lot_inputs = [
                InventoryLotInput(
                    lot_id=str(lot.id),
                    batch_code=lot.batch_code,
                    quantity_remaining=to_decimal(lot.quantity_remaining),
                    unit_cost=to_decimal(lot.unit_cost) if lot.unit_cost is not None else None,
                    currency_code=lot.currency_code,
                    purchased_at=lot.purchased_at,
                    expires_at=lot.expires_at,
                    archived=lot.archived_at is not None,
                )
                for lot in lots
            ]

    today_local = datetime.now(UTC).astimezone(_safe_zoneinfo(farm.timezone)).date()
    result = evaluate_inventory_sanity(
        required_quantity=prescription.total_product_quantity,
        total_unit=prescription.total_product_unit,
        catalog_item_unit=catalog_unit,
        active_lots=lot_inputs,
        today_local=today_local,
    )
    return VraInventorySanityItem(
        status=result.status,
        required_quantity=result.required_quantity,
        available_quantity=result.available_quantity,
        shortfall_quantity=result.shortfall_quantity,
        unit=result.unit,
        catalog_item_unit=result.catalog_item_unit,
        active_lot_count=result.active_lot_count,
        expiring_soon_lot_count=result.expiring_soon_lot_count,
        unpriced_lot_count=result.unpriced_lot_count,
        estimated_costs_by_currency=[
            CurrencyEstimatedCostItem(
                currency_code=c.currency_code,
                estimated_cost=c.estimated_cost,
                covered_quantity=c.covered_quantity,
                unit=c.unit,
            )
            for c in result.estimated_costs_by_currency
        ],
        note=result.note,
    )


def _to_summary_item(
    rx: VraPrescription,
    *,
    assigned_zone_count: int,
    total_zone_count: int,
    job_status: JobStatus | None = None,
) -> VraPrescriptionSummaryItem:
    spec = RATE_UNIT_SPECS[rx.rate_unit]
    now = datetime.now(UTC)
    not_expired = rx.expires_at is None or _ensure_utc(rx.expires_at) > now
    is_ready = rx.status == VraPrescriptionStatus.READY and not_expired

    return VraPrescriptionSummaryItem(
        id=rx.id,
        farm_id=rx.farm_id,
        parcel_id=rx.parcel_id,
        zone_map_id=rx.zone_map_id,
        season_id=rx.season_id,
        input_item_id=rx.input_item_id,
        title=rx.title,
        product_name=rx.product_name,
        operation_type=rx.operation_type,
        rate_unit=rx.rate_unit,
        rate_unit_label=spec.display_label,
        default_out_of_zone_rate=to_decimal(rx.default_out_of_zone_rate),
        max_allowed_rate=(
            to_decimal(rx.max_allowed_rate) if rx.max_allowed_rate is not None else None
        ),
        total_area_ha=to_decimal(rx.total_area_ha),
        total_product_quantity=(
            to_decimal(rx.total_product_quantity)
            if rx.total_product_quantity is not None
            else None
        ),
        total_product_unit=rx.total_product_unit,
        weighted_avg_rate=(
            to_decimal(rx.weighted_avg_rate) if rx.weighted_avg_rate is not None else None
        ),
        effective_native_resolution_m=int(rx.effective_native_resolution_m),
        source_scene_count=int(rx.source_scene_count),
        status=rx.status,
        export_format=rx.export_format,
        label_safety_acknowledged=bool(rx.label_safety_acknowledged),
        approved_by_user_id=rx.approved_by_user_id,
        approved_at=_ensure_utc(rx.approved_at) if rx.approved_at else None,
        job_id=rx.job_id,
        job_status=job_status,
        shapefile_ready=bool(is_ready and rx.shapefile_object_key),
        shapefile_filename=rx.shapefile_filename,
        shapefile_byte_size=int(rx.shapefile_byte_size or 0),
        shapefile_sha256=rx.shapefile_sha256,
        isoxml_ready=bool(is_ready and rx.isoxml_object_key),
        isoxml_filename=rx.isoxml_filename,
        isoxml_byte_size=int(rx.isoxml_byte_size or 0),
        isoxml_sha256=rx.isoxml_sha256,
        expires_at=_ensure_utc(rx.expires_at) if rx.expires_at else None,
        completed_at=_ensure_utc(rx.completed_at) if rx.completed_at else None,
        error_code=rx.error_code,
        error_message=rx.error_message,
        notes=rx.notes,
        assigned_zone_count=assigned_zone_count,
        total_zone_count=total_zone_count,
        created_at=_ensure_utc(rx.created_at),
        updated_at=_ensure_utc(rx.updated_at),
    )


def _build_detail_data(
    db: Session,
    *,
    farm: Farm,
    prescription: VraPrescription,
) -> tuple[VraPrescriptionDetailData, list[VraZoneRate]]:
    zone_rates = list(
        db.execute(
            select(VraZoneRate)
            .where(VraZoneRate.prescription_id == prescription.id)
            .order_by(VraZoneRate.zone_rank.asc())
        )
        .scalars()
        .all()
    )
    geom_map = _decode_rate_geojson_map(db, zone_rates)
    job = db.get(Job, prescription.job_id) if prescription.job_id is not None else None
    spec = RATE_UNIT_SPECS[prescription.rate_unit]

    zone_items: list[VraZoneRateItem] = []
    features: list[VraRateGeoJsonFeature] = []
    assigned_count = 0

    for zr in zone_rates:
        geom = geom_map[zr.id]
        rate_dec = to_decimal(zr.target_rate_per_ha) if zr.target_rate_per_ha is not None else None
        if rate_dec is not None:
            assigned_count += 1
            display_label = f"{zr.zone_code} · {_format_rate_number(rate_dec)} {spec.display_label}"
        else:
            display_label = f"{zr.zone_code} · Unassigned"

        zone_items.append(
            VraZoneRateItem(
                id=zr.id,
                prescription_id=zr.prescription_id,
                management_zone_id=zr.management_zone_id,
                zone_rank=zr.zone_rank,
                zone_code=zr.zone_code,
                zone_label=zr.zone_label,
                color_hex=zr.color_hex,
                area_ha=to_decimal(zr.area_ha),
                target_rate_per_ha=rate_dec,
                zone_total_quantity=(
                    to_decimal(zr.zone_total_quantity)
                    if zr.zone_total_quantity is not None
                    else None
                ),
                rationale=zr.rationale,
                geometry=geom,
                created_at=_ensure_utc(zr.created_at),
                updated_at=_ensure_utc(zr.updated_at),
            )
        )
        features.append(
            VraRateGeoJsonFeature(
                id=str(zr.id),
                properties=VraRateGeoJsonFeatureProperties(
                    id=str(zr.id),
                    zone_rate_id=str(zr.id),
                    prescription_id=str(prescription.id),
                    zone_rank=zr.zone_rank,
                    zone_code=zr.zone_code,
                    label=zr.zone_label,
                    color_hex=zr.color_hex,
                    area_ha=float(zr.area_ha),
                    target_rate_per_ha=float(rate_dec) if rate_dec is not None else None,
                    rate_unit=spec.display_label,
                    display_rate_label=display_label,
                ),
                geometry=geom,
            )
        )

    inventory_check = _compute_inventory_check_for_prescription(
        db, farm=farm, prescription=prescription
    )
    summary = _to_summary_item(
        prescription,
        assigned_zone_count=assigned_count,
        total_zone_count=len(zone_rates),
        job_status=job.status if job is not None else None,
    )
    return (
        VraPrescriptionDetailData(
            prescription=summary,
            zone_rates=zone_items,
            feature_collection=VraRateGeoJsonFeatureCollection(features=features),
            inventory_check=inventory_check,
        ),
        zone_rates,
    )


def _validate_max_cap(
    *,
    zone_rates_pairs: list[tuple[str, Decimal | None]],
    max_allowed_rate: Decimal | None,
) -> None:
    if max_allowed_rate is None:
        return
    cap = to_decimal(max_allowed_rate)
    for code, rate in zone_rates_pairs:
        if rate is not None and to_decimal(rate) > cap:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Zone {code} rate ({rate}) exceeds max_allowed_rate ({cap}).",
                details={
                    "reason": "rate_exceeds_max_cap",
                    "zone_code": code,
                    "rate": str(rate),
                    "max_allowed_rate": str(cap),
                },
            )


def create_prescription(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CreateVraPrescriptionRequest,
    request_id: str,
    ip_address: str,
) -> VraPrescriptionDetailResponse:
    """Create a draft VRA prescription with immutable zone geometry snapshots and zero auto-rates."""
    zone_map = db.get(ZoneMap, payload.zone_map_id)
    if (
        zone_map is None
        or zone_map.archived_at is not None
        or zone_map.parcel_id != parcel.id
    ):
        raise AppError(
            status_code=404,
            code="not_found",
            message="Management zone map not found for this parcel.",
        )
    if zone_map.status != ZoneMapStatus.READY:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="VRA prescriptions require a ready management zone map.",
        )

    if payload.season_id is not None:
        season = db.get(Season, payload.season_id)
        if season is None or season.archived_at is not None or season.parcel_id != parcel.id:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Season not found for this parcel.",
            )

    resolved_product_name = payload.product_name
    if payload.input_item_id is not None:
        item = db.get(InputCatalogItem, payload.input_item_id)
        if item is None or item.archived_at is not None or item.farm_id != farm.id:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Catalog input item not found for this farm.",
            )
        if not resolved_product_name:
            resolved_product_name = item.name

    if not resolved_product_name:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Provide either input_item_id or an explicit product_name.",
        )

    zones = list(
        db.execute(
            select(ManagementZone)
            .where(ManagementZone.zone_map_id == zone_map.id)
            .order_by(ManagementZone.zone_rank.asc())
        )
        .scalars()
        .all()
    )
    if not zones:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Selected management zone map contains no zones.",
        )

    zones_by_id = {z.id: z for z in zones}
    provided_by_zone_id: dict[uuid.UUID, tuple[Decimal | None, str | None]] = {}
    for entry in payload.zone_rates:
        if entry.management_zone_id not in zones_by_id:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"management_zone_id {entry.management_zone_id} does not belong to zone_map_id.",
            )
        if entry.management_zone_id in provided_by_zone_id:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Duplicate management_zone_id {entry.management_zone_id} in zone_rates.",
            )
        provided_by_zone_id[entry.management_zone_id] = (
            quantize_qty(to_decimal(entry.target_rate_per_ha))
            if entry.target_rate_per_ha is not None
            else None,
            entry.rationale,
        )

    # Validate max cap if provided
    rate_pairs_for_cap = [
        (
            z.zone_code,
            provided_by_zone_id.get(z.id, (None, None))[0],
        )
        for z in zones
    ]
    _validate_max_cap(
        zone_rates_pairs=rate_pairs_for_cap,
        max_allowed_rate=payload.max_allowed_rate,
    )

    area_and_rate_inputs = [
        (
            quantize_qty(to_decimal(z.area_ha)),
            provided_by_zone_id.get(z.id, (None, None))[0],
        )
        for z in zones
    ]
    totals = compute_prescription_totals(area_and_rate_inputs, payload.rate_unit)

    # Load authoritative EWKT on PostgreSQL so snapshot geometry is verbatim PostGIS MultiPolygon
    ewkt_by_zone_id: dict[uuid.UUID, object] = {}
    if _db_is_postgresql(db):
        rows = (
            db.execute(
                text(
                    "SELECT id, ST_AsEWKT(geometry) AS ewkt "
                    "FROM management_zones WHERE zone_map_id = :zm_id"
                ),
                {"zm_id": zone_map.id},
            )
            .mappings()
            .all()
        )
        for r in rows:
            zid = r["id"] if isinstance(r["id"], uuid.UUID) else uuid.UUID(str(r["id"]))
            ewkt_by_zone_id[zid] = str(r["ewkt"])
    else:
        for z in zones:
            decoded = decode_geometry_element(z.geometry)
            if decoded.get("type") == "Polygon":
                decoded = {"type": "MultiPolygon", "coordinates": [decoded["coordinates"]]}
            poly_strs = []
            for poly in decoded.get("coordinates", []):
                ring_strs = [
                    "(" + ", ".join(f"{float(pt[0])} {float(pt[1])}" for pt in ring) + ")"
                    for ring in poly
                ]
                poly_strs.append(f"({', '.join(ring_strs)})")
            ewkt_by_zone_id[z.id] = f"SRID=4326;MULTIPOLYGON({', '.join(poly_strs)})"

    now = datetime.now(UTC)
    rx = VraPrescription(
        farm_id=farm.id,
        parcel_id=parcel.id,
        zone_map_id=zone_map.id,
        season_id=payload.season_id,
        input_item_id=payload.input_item_id,
        title=payload.title,
        product_name=resolved_product_name[:140],
        operation_type=payload.operation_type,
        rate_unit=payload.rate_unit,
        default_out_of_zone_rate=quantize_qty(to_decimal(payload.default_out_of_zone_rate)),
        max_allowed_rate=(
            quantize_qty(to_decimal(payload.max_allowed_rate))
            if payload.max_allowed_rate is not None
            else None
        ),
        total_area_ha=totals.total_area_ha,
        total_product_quantity=totals.total_product_quantity,
        total_product_unit=totals.total_product_unit,
        weighted_avg_rate=totals.weighted_avg_rate,
        effective_native_resolution_m=int(zone_map.effective_native_resolution_m),
        source_scene_count=int(zone_map.source_scene_count),
        status=VraPrescriptionStatus.DRAFT,
        export_format=VraExportFormat.BOTH,
        label_safety_acknowledged=False,
        notes=payload.notes,
        created_by_user_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(rx)
    db.flush()

    for idx, z in enumerate(zones):
        rate_val, rationale_val = provided_by_zone_id.get(z.id, (None, None))
        db.add(
            VraZoneRate(
                prescription_id=rx.id,
                management_zone_id=z.id,
                zone_rank=z.zone_rank,
                zone_code=z.zone_code,
                zone_label=z.label,
                color_hex=z.color_hex,
                geometry=ewkt_by_zone_id[z.id],
                area_ha=quantize_qty(to_decimal(z.area_ha)),
                target_rate_per_ha=rate_val,
                zone_total_quantity=totals.zone_total_quantities[idx],
                rationale=rationale_val,
                created_at=now,
                updated_at=now,
            )
        )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="vra_prescription.create",
        resource_type="vra_prescription",
        resource_id=str(rx.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "zone_map_id": str(zone_map.id),
            "operation_type": payload.operation_type.value,
            "rate_unit": payload.rate_unit.value,
            "zone_count": len(zones),
        },
    )
    db.commit()
    db.refresh(rx)

    detail_data, zone_rates = _build_detail_data(db, farm=farm, prescription=rx)
    missing_inputs = [
        f"zone_rate:{zr.zone_code}" for zr in zone_rates if zr.target_rate_per_ha is None
    ]
    return VraPrescriptionDetailResponse(
        data=detail_data,
        provenance=_build_vra_provenance(
            parcel=parcel,
            prescription=rx,
            zone_rates=zone_rates,
            missing_inputs=missing_inputs,
        ),
    )


def list_parcel_prescriptions(
    db: Session,
    *,
    parcel: Parcel,
    limit: int,
    offset: int,
) -> VraPrescriptionListResponse:
    """List non-archived VRA prescriptions for a parcel newest-first."""
    base_where = (
        VraPrescription.parcel_id == parcel.id,
        VraPrescription.archived_at.is_(None),
    )
    total = int(
        db.execute(select(func.count(VraPrescription.id)).where(*base_where)).scalar_one() or 0
    )
    rows = list(
        db.execute(
            select(VraPrescription)
            .where(*base_where)
            .order_by(VraPrescription.created_at.desc(), VraPrescription.id.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    rx_ids = [r.id for r in rows]
    job_ids = [r.job_id for r in rows if r.job_id is not None]

    jobs_by_id = (
        {j.id: j for j in db.execute(select(Job).where(Job.id.in_(job_ids))).scalars().all()}
        if job_ids
        else {}
    )

    counts_by_rx: dict[uuid.UUID, tuple[int, int]] = {}
    if rx_ids:
        zr_rows = db.execute(
            select(VraZoneRate.prescription_id, VraZoneRate.target_rate_per_ha).where(
                VraZoneRate.prescription_id.in_(rx_ids)
            )
        ).all()
        tot_map: dict[uuid.UUID, int] = {}
        assigned_map: dict[uuid.UUID, int] = {}
        for rx_id, rate in zr_rows:
            tot_map[rx_id] = tot_map.get(rx_id, 0) + 1
            if rate is not None:
                assigned_map[rx_id] = assigned_map.get(rx_id, 0) + 1
        for rx_id in rx_ids:
            counts_by_rx[rx_id] = (assigned_map.get(rx_id, 0), tot_map.get(rx_id, 0))

    items = [
        _to_summary_item(
            r,
            assigned_zone_count=counts_by_rx.get(r.id, (0, 0))[0],
            total_zone_count=counts_by_rx.get(r.id, (0, 0))[1],
            job_status=jobs_by_id[r.job_id].status if r.job_id and r.job_id in jobs_by_id else None,
        )
        for r in rows
    ]
    return VraPrescriptionListResponse(
        data=VraPrescriptionListData(
            parcel_id=parcel.id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        ),
        provenance=_build_vra_provenance(parcel=parcel),
    )


def get_prescription_detail(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    prescription: VraPrescription,
) -> VraPrescriptionDetailResponse:
    """Return full VRA prescription detail, snapshotted zones, GeoJSON, and live inventory check."""
    detail_data, zone_rates = _build_detail_data(db, farm=farm, prescription=prescription)
    missing_inputs = [
        f"zone_rate:{zr.zone_code}" for zr in zone_rates if zr.target_rate_per_ha is None
    ]
    return VraPrescriptionDetailResponse(
        data=detail_data,
        provenance=_build_vra_provenance(
            parcel=parcel,
            prescription=prescription,
            zone_rates=zone_rates,
            missing_inputs=missing_inputs,
        ),
    )


def update_prescription(
    db: Session,
    *,
    prescription: VraPrescription,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: UpdateVraPrescriptionRequest,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str,
) -> VraPrescriptionDetailResponse:
    """Update draft prescription metadata/rates, enforcing post-export immutability."""
    prescription = _lock_prescription_for_update(db, prescription.id)
    locked_statuses = (
        VraPrescriptionStatus.APPROVED,
        VraPrescriptionStatus.EXPORTING,
        VraPrescriptionStatus.READY,
    )
    if prescription.status in locked_statuses and not payload.reopen_as_draft:
        raise AppError(
            status_code=409,
            code="prescription_locked_after_export",
            message=(
                "Approved or exported prescriptions are locked against edits. "
                "Reopen as draft (clears exported files) or create a new prescription."
            ),
        )

    if payload.reopen_as_draft and prescription.status == VraPrescriptionStatus.EXPORTING:
        raise AppError(
            status_code=409,
            code="prescription_locked_after_export",
            message="Prescription is currently exporting; wait for export completion before reopening.",
        )

    if payload.reopen_as_draft or prescription.status in (
        VraPrescriptionStatus.FAILED,
        VraPrescriptionStatus.EXPIRED,
    ):
        for key in (prescription.shapefile_object_key, prescription.isoxml_object_key):
            if key:
                try:
                    storage.delete_object(key)
                except Exception:  # noqa: BLE001
                    logger.warning("Best-effort S3 delete failed for reopened VRA %s", prescription.id)
        prescription.status = VraPrescriptionStatus.DRAFT
        prescription.label_safety_acknowledged = False
        prescription.approved_by_user_id = None
        prescription.approved_at = None
        prescription.shapefile_object_key = None
        prescription.shapefile_filename = None
        prescription.shapefile_byte_size = 0
        prescription.shapefile_sha256 = None
        prescription.isoxml_object_key = None
        prescription.isoxml_filename = None
        prescription.isoxml_byte_size = 0
        prescription.isoxml_sha256 = None
        prescription.expires_at = None
        prescription.completed_at = None
        prescription.error_code = None
        prescription.error_message = None

    if payload.title is not None:
        prescription.title = payload.title
    if payload.clear_input_item:
        prescription.input_item_id = None
    elif payload.input_item_id is not None:
        item = db.get(InputCatalogItem, payload.input_item_id)
        if item is None or item.archived_at is not None or item.farm_id != farm.id:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Catalog input item not found for this farm.",
            )
        prescription.input_item_id = item.id
        if payload.product_name is None:
            prescription.product_name = item.name

    if payload.product_name is not None:
        prescription.product_name = payload.product_name
    if payload.operation_type is not None:
        prescription.operation_type = payload.operation_type
    if payload.rate_unit is not None:
        prescription.rate_unit = payload.rate_unit
    if payload.default_out_of_zone_rate is not None:
        prescription.default_out_of_zone_rate = quantize_qty(
            to_decimal(payload.default_out_of_zone_rate)
        )
    if payload.clear_max_allowed_rate:
        prescription.max_allowed_rate = None
    elif payload.max_allowed_rate is not None:
        prescription.max_allowed_rate = quantize_qty(to_decimal(payload.max_allowed_rate))
    if payload.notes is not None:
        prescription.notes = payload.notes
    if payload.label_safety_acknowledged is not None and not payload.reopen_as_draft:
        prescription.label_safety_acknowledged = bool(payload.label_safety_acknowledged)

    zone_rates = list(
        db.execute(
            select(VraZoneRate)
            .where(VraZoneRate.prescription_id == prescription.id)
            .order_by(VraZoneRate.zone_rank.asc())
        )
        .scalars()
        .all()
    )
    zr_by_id = {zr.id: zr for zr in zone_rates}
    now = datetime.now(UTC)

    if payload.zone_rates is not None:
        for upd in payload.zone_rates:
            target_zr = zr_by_id.get(upd.zone_rate_id)
            if target_zr is None:
                raise AppError(
                    status_code=404,
                    code="not_found",
                    message=f"Zone rate {upd.zone_rate_id} does not belong to this prescription.",
                )
            if "target_rate_per_ha" in upd.model_fields_set:
                target_zr.target_rate_per_ha = (
                    quantize_qty(to_decimal(upd.target_rate_per_ha))
                    if upd.target_rate_per_ha is not None
                    else None
                )
            if "rationale" in upd.model_fields_set:
                target_zr.rationale = upd.rationale
            target_zr.updated_at = now

    max_cap = (
        to_decimal(prescription.max_allowed_rate)
        if prescription.max_allowed_rate is not None
        else None
    )
    _validate_max_cap(
        zone_rates_pairs=[
            (
                zr.zone_code,
                to_decimal(zr.target_rate_per_ha) if zr.target_rate_per_ha is not None else None,
            )
            for zr in zone_rates
        ],
        max_allowed_rate=max_cap,
    )

    totals = compute_prescription_totals(
        [
            (
                to_decimal(zr.area_ha),
                to_decimal(zr.target_rate_per_ha) if zr.target_rate_per_ha is not None else None,
            )
            for zr in zone_rates
        ],
        prescription.rate_unit,
    )
    for idx, zr in enumerate(zone_rates):
        zr.zone_total_quantity = totals.zone_total_quantities[idx]
        zr.updated_at = now

    prescription.total_area_ha = totals.total_area_ha
    prescription.total_product_quantity = totals.total_product_quantity
    prescription.total_product_unit = totals.total_product_unit
    prescription.weighted_avg_rate = totals.weighted_avg_rate
    prescription.updated_at = now

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="vra_prescription.update",
        resource_type="vra_prescription",
        resource_id=str(prescription.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "reopen_as_draft": payload.reopen_as_draft,
            "rate_unit": prescription.rate_unit.value,
            "total_product_quantity": (
                str(prescription.total_product_quantity)
                if prescription.total_product_quantity is not None
                else None
            ),
        },
    )
    db.commit()
    db.refresh(prescription)

    detail_data, refreshed_rates = _build_detail_data(db, farm=farm, prescription=prescription)
    missing_inputs = [
        f"zone_rate:{zr.zone_code}" for zr in refreshed_rates if zr.target_rate_per_ha is None
    ]
    return VraPrescriptionDetailResponse(
        data=detail_data,
        provenance=_build_vra_provenance(
            parcel=parcel,
            prescription=prescription,
            zone_rates=refreshed_rates,
            missing_inputs=missing_inputs,
        ),
    )


def get_inventory_check(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    prescription: VraPrescription,
) -> VraInventoryCheckResponse:
    """Return live Phase 13 inventory sanity check for a VRA prescription."""
    zone_rates = list(
        db.execute(
            select(VraZoneRate)
            .where(VraZoneRate.prescription_id == prescription.id)
            .order_by(VraZoneRate.zone_rank.asc())
        )
        .scalars()
        .all()
    )
    check = _compute_inventory_check_for_prescription(db, farm=farm, prescription=prescription)
    missing_inputs = [
        f"zone_rate:{zr.zone_code}" for zr in zone_rates if zr.target_rate_per_ha is None
    ]
    return VraInventoryCheckResponse(
        data=check,
        provenance=_build_vra_provenance(
            parcel=parcel,
            prescription=prescription,
            zone_rates=zone_rates,
            missing_inputs=missing_inputs,
        ),
    )


def approve_and_export(
    db: Session,
    *,
    prescription: VraPrescription,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: ExportVraPrescriptionRequest,
    dispatcher: JobDispatcher,
    request_id: str,
    ip_address: str,
) -> VraPrescriptionExportResponse:
    """Enforce human-in-the-loop safety gates, approve prescription, and enqueue worker export."""
    prescription = _lock_prescription_for_update(db, prescription.id)
    if not payload.label_safety_acknowledged:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                "Explicit operator label-compliance acknowledgment is required before "
                "approving and exporting a VRA prescription."
            ),
            details={"reason": "label_acknowledgment_required"},
        )

    zone_rates = list(
        db.execute(
            select(VraZoneRate)
            .where(VraZoneRate.prescription_id == prescription.id)
            .order_by(VraZoneRate.zone_rank.asc())
        )
        .scalars()
        .all()
    )
    if not zone_rates:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Prescription has no zone rate rows.",
            details={"reason": "incomplete_zone_rates"},
        )

    missing_codes = [zr.zone_code for zr in zone_rates if zr.target_rate_per_ha is None]
    if missing_codes:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                f"Every zone requires an explicit operator-assigned rate before export "
                f"(missing: {', '.join(missing_codes)})."
            ),
            details={"reason": "incomplete_zone_rates", "missing_zones": missing_codes},
        )

    max_cap = (
        to_decimal(prescription.max_allowed_rate)
        if prescription.max_allowed_rate is not None
        else None
    )
    _validate_max_cap(
        zone_rates_pairs=[
            (
                zr.zone_code,
                to_decimal(zr.target_rate_per_ha) if zr.target_rate_per_ha is not None else None,
            )
            for zr in zone_rates
        ],
        max_allowed_rate=max_cap,
    )

    dedupe_key = f"vra_export:{prescription.id}"
    existing_job = db.execute(
        select(Job)
        .where(
            Job.dedupe_key == dedupe_key,
            Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
        )
        .limit(1)
    ).scalar_one_or_none()
    if existing_job is not None:
        summary = _to_summary_item(
            prescription,
            assigned_zone_count=len(zone_rates),
            total_zone_count=len(zone_rates),
            job_status=existing_job.status,
        )
        return VraPrescriptionExportResponse(
            data=VraPrescriptionExportData(
                prescription=summary,
                job_id=existing_job.id,
                deduplicated=True,
            ),
            provenance=_build_vra_provenance(
                parcel=parcel,
                prescription=prescription,
                zone_rates=zone_rates,
            ),
        )

    now = datetime.now(UTC)
    prescription.status = VraPrescriptionStatus.APPROVED
    prescription.export_format = payload.export_format
    prescription.label_safety_acknowledged = True
    prescription.approved_by_user_id = actor.id
    prescription.approved_at = now
    prescription.error_code = None
    prescription.error_message = None
    prescription.updated_at = now

    job, deduplicated = dispatcher.enqueue_unique(
        db,
        job_type="export.vra_prescription",
        dedupe_key=dedupe_key,
        farm_id=farm.id,
        resource_type="vra_prescription",
        resource_id=prescription.id,
        triggered_by_user_id=actor.id,
        stage_label="queued",
        progress_pct=0,
        payload={"prescription_id": str(prescription.id)},
    )
    prescription.job_id = job.id

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="vra_prescription.export",
        resource_type="vra_prescription",
        resource_id=str(prescription.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "export_format": payload.export_format.value,
            "job_id": str(job.id),
            "label_safety_acknowledged": True,
        },
    )
    db.commit()
    dispatcher.dispatch_pending([job])
    db.refresh(prescription)
    db.refresh(job)

    summary = _to_summary_item(
        prescription,
        assigned_zone_count=len(zone_rates),
        total_zone_count=len(zone_rates),
        job_status=job.status,
    )
    return VraPrescriptionExportResponse(
        data=VraPrescriptionExportData(
            prescription=summary,
            job_id=job.id,
            deduplicated=deduplicated,
        ),
        provenance=_build_vra_provenance(
            parcel=parcel,
            prescription=prescription,
            zone_rates=zone_rates,
        ),
    )


def get_prescription_download(
    db: Session,
    *,
    prescription: VraPrescription,
    artifact: Literal["shapefile", "isoxml"],
    actor: User,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str,
) -> VraPrescriptionDownloadResponse:
    """Issue short-lived presigned GET URL for an exported VRA Shapefile or ISOXML ZIP."""
    now = datetime.now(UTC)
    if prescription.status == VraPrescriptionStatus.EXPIRED or (
        prescription.expires_at is not None and _ensure_utc(prescription.expires_at) <= now
    ):
        raise AppError(
            status_code=410,
            code="export_expired",
            message="This VRA prescription export has expired and is no longer available.",
        )

    if prescription.status != VraPrescriptionStatus.READY:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="VRA prescription export is not ready for download.",
            details={"status": prescription.status.value},
        )

    if artifact == "shapefile":
        obj_key = prescription.shapefile_object_key
        filename = prescription.shapefile_filename
        byte_size = int(prescription.shapefile_byte_size or 0)
        sha256 = prescription.shapefile_sha256
    else:
        obj_key = prescription.isoxml_object_key
        filename = prescription.isoxml_filename
        byte_size = int(prescription.isoxml_byte_size or 0)
        sha256 = prescription.isoxml_sha256

    if not obj_key or not filename or not sha256:
        raise AppError(
            status_code=404,
            code="not_found",
            message=f"Requested '{artifact}' archive was not generated for this prescription.",
        )

    expires_in_seconds = 300
    safe_name = sanitize_download_filename(filename, fallback_key=obj_key)
    download_url = storage.presign_get(
        obj_key,
        expires_in=expires_in_seconds,
        download_filename=safe_name,
    )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=prescription.farm_id,
        action="vra_prescription.download",
        resource_type="vra_prescription",
        resource_id=str(prescription.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "artifact": artifact,
            "filename": filename,
            "byte_size": byte_size,
            "sha256_checksum": sha256,
        },
    )
    db.commit()

    return VraPrescriptionDownloadResponse(
        prescription_id=prescription.id,
        artifact=artifact,
        filename=filename,
        mime_type="application/zip",
        byte_size=byte_size,
        sha256_checksum=sha256,
        download_url=download_url,
        expires_in_seconds=expires_in_seconds,
    )


def clone_prescription(
    db: Session,
    *,
    prescription: VraPrescription,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CloneVraPrescriptionRequest | None,
    request_id: str,
    ip_address: str,
) -> VraPrescriptionDetailResponse:
    """Non-destructively clone any non-archived prescription into a new editable draft."""
    source_rx = _lock_prescription_for_update(db, prescription.id)
    source_zones = list(
        db.execute(
            select(VraZoneRate)
            .where(VraZoneRate.prescription_id == source_rx.id)
            .order_by(VraZoneRate.zone_rank.asc())
        )
        .scalars()
        .all()
    )
    if not source_zones:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Source prescription has no zone rate snapshots to clone.",
        )

    ewkt_by_rate_id: dict[uuid.UUID, object] = {}
    if _db_is_postgresql(db):
        rows = (
            db.execute(
                text(
                    "SELECT id, ST_AsEWKT(geometry) AS ewkt "
                    "FROM vra_zone_rates WHERE prescription_id = :rx_id"
                ),
                {"rx_id": source_rx.id},
            )
            .mappings()
            .all()
        )
        for r in rows:
            zid = r["id"] if isinstance(r["id"], uuid.UUID) else uuid.UUID(str(r["id"]))
            ewkt_by_rate_id[zid] = str(r["ewkt"])
    else:
        for zr in source_zones:
            decoded = decode_geometry_element(zr.geometry)
            if decoded.get("type") == "Polygon":
                decoded = {"type": "MultiPolygon", "coordinates": [decoded["coordinates"]]}
            poly_strs = []
            for poly in decoded.get("coordinates", []):
                ring_strs = [
                    "(" + ", ".join(f"{float(pt[0])} {float(pt[1])}" for pt in ring) + ")"
                    for ring in poly
                ]
                poly_strs.append(f"({', '.join(ring_strs)})")
            ewkt_by_rate_id[zr.id] = f"SRID=4326;MULTIPOLYGON({', '.join(poly_strs)})"

    new_title = (
        payload.title[:140]
        if payload is not None and payload.title is not None
        else _format_copy_title(source_rx.title)
    )
    totals = compute_prescription_totals(
        [
            (
                to_decimal(zr.area_ha),
                to_decimal(zr.target_rate_per_ha) if zr.target_rate_per_ha is not None else None,
            )
            for zr in source_zones
        ],
        source_rx.rate_unit,
    )

    now = datetime.now(UTC)
    cloned = VraPrescription(
        farm_id=farm.id,
        parcel_id=parcel.id,
        zone_map_id=source_rx.zone_map_id,
        season_id=source_rx.season_id,
        input_item_id=source_rx.input_item_id,
        title=new_title,
        product_name=source_rx.product_name,
        operation_type=source_rx.operation_type,
        rate_unit=source_rx.rate_unit,
        default_out_of_zone_rate=quantize_qty(to_decimal(source_rx.default_out_of_zone_rate)),
        max_allowed_rate=(
            quantize_qty(to_decimal(source_rx.max_allowed_rate))
            if source_rx.max_allowed_rate is not None
            else None
        ),
        total_area_ha=totals.total_area_ha,
        total_product_quantity=totals.total_product_quantity,
        total_product_unit=totals.total_product_unit,
        weighted_avg_rate=totals.weighted_avg_rate,
        effective_native_resolution_m=int(source_rx.effective_native_resolution_m),
        source_scene_count=int(source_rx.source_scene_count),
        status=VraPrescriptionStatus.DRAFT,
        export_format=VraExportFormat.BOTH,
        label_safety_acknowledged=False,
        approved_by_user_id=None,
        approved_at=None,
        job_id=None,
        shapefile_object_key=None,
        shapefile_filename=None,
        shapefile_byte_size=0,
        shapefile_sha256=None,
        isoxml_object_key=None,
        isoxml_filename=None,
        isoxml_byte_size=0,
        isoxml_sha256=None,
        expires_at=None,
        completed_at=None,
        error_code=None,
        error_message=None,
        notes=source_rx.notes,
        created_by_user_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(cloned)
    db.flush()

    for idx, zr in enumerate(source_zones):
        rate_val = (
            quantize_qty(to_decimal(zr.target_rate_per_ha))
            if zr.target_rate_per_ha is not None
            else None
        )
        db.add(
            VraZoneRate(
                prescription_id=cloned.id,
                management_zone_id=zr.management_zone_id,
                zone_rank=zr.zone_rank,
                zone_code=zr.zone_code,
                zone_label=zr.zone_label,
                color_hex=zr.color_hex,
                geometry=ewkt_by_rate_id[zr.id],
                area_ha=quantize_qty(to_decimal(zr.area_ha)),
                target_rate_per_ha=rate_val,
                zone_total_quantity=totals.zone_total_quantities[idx],
                rationale=zr.rationale,
                created_at=now,
                updated_at=now,
            )
        )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="vra_prescription.clone",
        resource_type="vra_prescription",
        resource_id=str(cloned.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "source_prescription_id": str(source_rx.id),
            "source_status": source_rx.status.value,
            "parcel_id": str(parcel.id),
            "zone_map_id": str(source_rx.zone_map_id),
            "zone_count": len(source_zones),
        },
    )
    db.commit()
    db.refresh(cloned)

    detail_data, cloned_rates = _build_detail_data(db, farm=farm, prescription=cloned)
    missing_inputs = [
        f"zone_rate:{zr.zone_code}" for zr in cloned_rates if zr.target_rate_per_ha is None
    ]
    return VraPrescriptionDetailResponse(
        data=detail_data,
        provenance=_build_vra_provenance(
            parcel=parcel,
            prescription=cloned,
            zone_rates=cloned_rates,
            missing_inputs=missing_inputs,
        ),
    )


def archive_prescription(
    db: Session,
    *,
    prescription: VraPrescription,
    farm: Farm,
    actor: User,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str,
) -> ArchiveVraPrescriptionResponse:
    """Delete any S3 VRA ZIP artifacts and soft-archive the prescription."""
    prescription = _lock_prescription_for_update(db, prescription.id)
    for key in (prescription.shapefile_object_key, prescription.isoxml_object_key):
        if key:
            try:
                storage.delete_object(key)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Best-effort S3 delete failed for archived VRA prescription %s",
                    prescription.id,
                )

    now = datetime.now(UTC)
    prescription.shapefile_object_key = None
    prescription.shapefile_byte_size = 0
    prescription.isoxml_object_key = None
    prescription.isoxml_byte_size = 0
    prescription.archived_at = now
    prescription.updated_at = now

    if prescription.job_id is not None:
        linked_job = db.get(Job, prescription.job_id)
        if linked_job is not None and linked_job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
            linked_job.dedupe_key = None

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="vra_prescription.archive",
        resource_type="vra_prescription",
        resource_id=str(prescription.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"title": prescription.title},
    )
    db.commit()

    return ArchiveVraPrescriptionResponse(
        archived=True,
        prescription_id=prescription.id,
    )
