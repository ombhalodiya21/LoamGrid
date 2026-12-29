# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.zones import (
    ArchiveZoneMapResponse,
    CreateZoneMapRequest,
    GeoJsonMultiPolygon,
    IndexStatSummary,
    ManagementZoneItem,
    MergeZonesRequest,
    SourceSceneRef,
    UpdateManagementZoneRequest,
    UpdateZoneMapRequest,
    ZoneGeoJsonFeature,
    ZoneGeoJsonFeatureCollection,
    ZoneGeoJsonFeatureProperties,
    ZoneMapCreateData,
    ZoneMapCreateResponse,
    ZoneMapDetailData,
    ZoneMapDetailResponse,
    ZoneMapListData,
    ZoneMapListResponse,
    ZoneMapSummaryItem,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.geometry_service import decode_geometry_element
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.parcels import Parcel, Season
from loamgrid_core.models.zones import (
    ManagementZone,
    ZoneClusteringMethod,
    ZoneMap,
    ZoneMapStatus,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)
from loamgrid_core.zones.validation import (
    ZONE_METHOD_VERSION,
    canonical_index_codes,
    resolve_composite_resolution,
)

COPERNICUS_ATTRIBUTION = (
    "Contains modified Copernicus Sentinel data [2026]. "
    "ESA/Copernicus do not endorse derivative outputs."
)

ZONE_ADVISORY_BOUNDARY_NOTE = (
    "Management zones represent multi-date spectral clustering patterns to help decide what to "
    "inspect or sample next. They are NOT field measurements or variable-rate application prescriptions."
)


def _db_is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _build_zone_provenance(
    zone_map: ZoneMap,
    *,
    zones: list[ManagementZoneItem] | None = None,
) -> ProvenanceEnvelope:
    if zone_map.status == ZoneMapStatus.INSUFFICIENT_INPUTS:
        badge = EpistemicBadge.INSUFFICIENT_INPUTS
    elif zone_map.status == ZoneMapStatus.FAILED:
        badge = EpistemicBadge.UNAVAILABLE
    else:
        badge = EpistemicBadge.ESTIMATED

    native_res = float(zone_map.effective_native_resolution_m)
    resampling = (
        None
        if zone_map.resampling_method == "native_10m"
        else zone_map.resampling_method
    )
    scene_refs = zone_map.source_scene_ids_json or []
    stac_ids = [str(ref.get("stac_item_id", "")) for ref in scene_refs if ref.get("stac_item_id")]
    source_id = (
        f"zone_map:{zone_map.id} ({len(stac_ids)} scenes)"
        if stac_ids
        else f"zone_map:{zone_map.id}"
    )

    retrieved_at = _ensure_utc(zone_map.completed_at or zone_map.updated_at)
    observed_start = datetime.combine(zone_map.start_date, datetime.min.time(), tzinfo=UTC)
    observed_end = datetime.combine(zone_map.end_date, datetime.max.time(), tzinfo=UTC)

    missing_inputs: list[str] = []
    if zone_map.status == ZoneMapStatus.INSUFFICIENT_INPUTS:
        missing_inputs.append(
            f"sentinel2.ready_scenes>={zone_map.min_scenes_required}"
        )

    notes = (
        zone_map.status_reason
        if zone_map.status != ZoneMapStatus.READY and zone_map.status_reason
        else (
            f"Clustered from {zone_map.source_scene_count} SCL-masked Sentinel-2 passes "
            f"into {zone_map.actual_zone_count} zones ({native_res:.0f} m native resolution)."
        )
    )
    if zones and zone_map.is_user_edited:
        notes += " Includes user-edited zone labels, colors, or PostGIS merges."

    return ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=badge,
        source_name="Copernicus Sentinel-2 L2A Multi-Date Composite (Planetary Computer STAC)",
        source_identifier=source_id,
        source_citation=COPERNICUS_ATTRIBUTION,
        retrieved_at=retrieved_at,
        observed_at=ObservedTimeRange(start=observed_start, end=observed_end),
        method_name="Multi-Date Quantile-Seeded K-Means & 3x3 Morphological Despeckling",
        method_version=zone_map.method_version,
        spatial_resolution_m=native_res,
        resampling_method=resampling,
        uncertainty=UncertaintySpec(
            metric="valid_composite_pixel_fraction",
            value=zone_map.valid_composite_pixel_fraction,
            unit="fraction",
            valid_pixel_fraction=zone_map.valid_composite_pixel_fraction,
            missing_days=None,
            notes=notes,
        ),
        assumptions=list(zone_map.assumptions_json or []),
        missing_inputs=missing_inputs,
        advisory_boundary_note=ZONE_ADVISORY_BOUNDARY_NOTE,
    )


def _to_zone_map_summary(
    zone_map: ZoneMap,
    *,
    job_status: JobStatus | None = None,
) -> ZoneMapSummaryItem:
    raw_scenes = zone_map.source_scene_ids_json or []
    source_scenes = [
        SourceSceneRef(
            scene_id=str(item.get("scene_id", "")),
            stac_item_id=str(item.get("stac_item_id", "")),
            acquired_at=str(item.get("acquired_at", "")),
            valid_pixel_fraction=float(item.get("valid_pixel_fraction", 0.0)),
        )
        for item in raw_scenes
        if isinstance(item, dict)
    ]
    return ZoneMapSummaryItem(
        id=zone_map.id,
        farm_id=zone_map.farm_id,
        parcel_id=zone_map.parcel_id,
        season_id=zone_map.season_id,
        job_id=zone_map.job_id,
        title=zone_map.title,
        status=zone_map.status,
        clustering_method=zone_map.clustering_method,
        method_version=zone_map.method_version,
        target_zone_count=int(zone_map.target_zone_count),
        actual_zone_count=int(zone_map.actual_zone_count),
        index_codes=[str(c) for c in (zone_map.index_codes_json or [])],
        start_date=zone_map.start_date,
        end_date=zone_map.end_date,
        min_scenes_required=int(zone_map.min_scenes_required),
        min_valid_pixel_fraction=float(zone_map.min_valid_pixel_fraction),
        despeckle_passes=int(zone_map.despeckle_passes),
        min_zone_pixels=int(zone_map.min_zone_pixels),
        source_scene_count=int(zone_map.source_scene_count),
        source_scenes=source_scenes,
        effective_native_resolution_m=int(zone_map.effective_native_resolution_m),
        output_resolution_m=int(zone_map.output_resolution_m),
        resampling_method=zone_map.resampling_method,
        valid_composite_pixel_fraction=zone_map.valid_composite_pixel_fraction,
        is_user_edited=bool(zone_map.is_user_edited),
        status_reason=zone_map.status_reason,
        assumptions=[str(a) for a in (zone_map.assumptions_json or [])],
        job_status=job_status,
        completed_at=_ensure_utc(zone_map.completed_at) if zone_map.completed_at else None,
        created_at=_ensure_utc(zone_map.created_at),
        updated_at=_ensure_utc(zone_map.updated_at),
    )


def _decode_zone_geojson_map(
    db: Session,
    zones: list[ManagementZone],
) -> dict[uuid.UUID, GeoJsonMultiPolygon]:
    if not zones:
        return {}
    if _db_is_postgresql(db):
        rows = (
            db.execute(
                text(
                    """
                    SELECT id, ST_AsGeoJSON(geometry) AS geojson
                    FROM management_zones
                    WHERE id = ANY(:zone_ids)
                    """
                ),
                {"zone_ids": [z.id for z in zones]},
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
    for z in zones:
        decoded = decode_geometry_element(z.geometry)
        if decoded.get("type") == "Polygon":
            decoded = {"type": "MultiPolygon", "coordinates": [decoded["coordinates"]]}
        out_sqlite[z.id] = GeoJsonMultiPolygon.model_validate(decoded)
    return out_sqlite


def _to_management_zone_item(
    zone: ManagementZone,
    geometry: GeoJsonMultiPolygon,
) -> ManagementZoneItem:
    raw_stats = zone.index_stats_json or {}
    parsed_stats: dict[str, IndexStatSummary] = {}
    for k, v in raw_stats.items():
        if isinstance(v, dict) and {"mean", "std"}.issubset(v.keys()):
            parsed_stats[str(k)] = IndexStatSummary(
                mean=float(v["mean"]),
                std=float(v["std"]),
                p10=float(v["p10"]) if v.get("p10") is not None else None,
                p90=float(v["p90"]) if v.get("p90") is not None else None,
            )
    return ManagementZoneItem(
        id=zone.id,
        zone_map_id=zone.zone_map_id,
        parcel_id=zone.parcel_id,
        farm_id=zone.farm_id,
        zone_rank=int(zone.zone_rank),
        zone_code=zone.zone_code,
        label=zone.label,
        color_hex=zone.color_hex,
        area_ha=float(zone.area_ha),
        area_pct=float(zone.area_pct),
        pixel_count=int(zone.pixel_count),
        primary_index_mean=zone.primary_index_mean,
        primary_index_std=zone.primary_index_std,
        primary_index_p10=zone.primary_index_p10,
        primary_index_p90=zone.primary_index_p90,
        index_stats=parsed_stats,
        is_user_edited=bool(zone.is_user_edited),
        merged_from_codes=[str(c) for c in (zone.merged_from_codes_json or [])],
        notes=zone.notes,
        geometry=geometry,
        created_at=_ensure_utc(zone.created_at),
        updated_at=_ensure_utc(zone.updated_at),
    )


def create_zone_map(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CreateZoneMapRequest,
    request_id: str,
    ip_address: str | None,
    dispatcher: JobDispatcher,
) -> ZoneMapCreateResponse:
    """Create a queued ZoneMap and enqueue async zones.generate_map job."""
    today_utc = datetime.now(UTC).date()
    end_date = payload.end_date or today_utc
    start_date = payload.start_date or (end_date - timedelta(days=180))
    if end_date < start_date:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="end_date must be on or after start_date.",
        )

    if payload.season_id is not None:
        season = db.get(Season, payload.season_id)
        if season is None or season.archived_at is not None or season.parcel_id != parcel.id:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Season not found for this parcel.",
            )

    index_codes = canonical_index_codes([c.value for c in payload.index_codes])
    native_res_m, resampling_method = resolve_composite_resolution(index_codes)
    default_title = (
        f"{'+'.join(c.upper() for c in index_codes)} {payload.target_zone_count}-Zone Map"
    )
    title = payload.title or default_title

    canonical_payload = json.dumps(
        {
            "parcel_id": str(parcel.id),
            "target_zone_count": payload.target_zone_count,
            "index_codes": index_codes,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "min_valid_pixel_fraction": round(payload.min_valid_pixel_fraction, 3),
            "despeckle_passes": payload.despeckle_passes,
        },
        sort_keys=True,
    )
    canonical_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()[:24]
    dedupe_key = f"zones:{parcel.id}:{canonical_hash}"

    existing_active_job = (
        db.execute(
            select(Job)
            .where(
                Job.dedupe_key == dedupe_key,
                Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
            .limit(1)
        )
        .scalars()
        .first()
    )
    if existing_active_job is not None:
        existing_zm = (
            db.get(ZoneMap, existing_active_job.resource_id)
            if existing_active_job.resource_id is not None
            else None
        )
        if existing_zm is not None and existing_zm.archived_at is None:
            summary = _to_zone_map_summary(existing_zm, job_status=existing_active_job.status)
            return ZoneMapCreateResponse(
                data=ZoneMapCreateData(
                    zone_map=summary,
                    job_id=existing_active_job.id,
                    deduplicated=True,
                ),
                provenance=_build_zone_provenance(existing_zm),
            )
        # Prior zone map was archived while its job was queued/running; release dedupe key
        existing_active_job.dedupe_key = None
        db.flush()

    now_utc = datetime.now(UTC)
    zone_map = ZoneMap(
        farm_id=farm.id,
        parcel_id=parcel.id,
        season_id=payload.season_id,
        title=title,
        status=ZoneMapStatus.QUEUED,
        clustering_method=ZoneClusteringMethod.KMEANS_QUANTILE_SEEDED,
        method_version=ZONE_METHOD_VERSION,
        target_zone_count=payload.target_zone_count,
        actual_zone_count=0,
        index_codes_json=index_codes,
        start_date=start_date,
        end_date=end_date,
        min_scenes_required=3,
        min_valid_pixel_fraction=payload.min_valid_pixel_fraction,
        despeckle_passes=payload.despeckle_passes,
        min_zone_pixels=9,
        effective_native_resolution_m=native_res_m,
        output_resolution_m=10,
        resampling_method=resampling_method,
        created_by_user_id=actor.id,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(zone_map)
    db.flush()

    job, existed = dispatcher.enqueue_unique(
        db,
        job_type="zones.generate_map",
        dedupe_key=dedupe_key,
        payload={"zone_map_id": str(zone_map.id)},
        farm_id=farm.id,
        resource_type="zone_map",
        resource_id=zone_map.id,
        triggered_by_user_id=actor.id,
        stage_label="queued",
    )
    zone_map.job_id = job.id

    record_audit_event(
        db,
        action="zone_map.create",
        resource_type="zone_map",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(zone_map.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "target_zone_count": payload.target_zone_count,
            "index_codes": index_codes,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
    )
    db.commit()
    db.refresh(zone_map)
    dispatcher.dispatch_pending([job])

    summary = _to_zone_map_summary(zone_map, job_status=job.status)
    return ZoneMapCreateResponse(
        data=ZoneMapCreateData(
            zone_map=summary,
            job_id=job.id,
            deduplicated=existed,
        ),
        provenance=_build_zone_provenance(zone_map),
    )


def list_parcel_zone_maps(
    db: Session,
    *,
    parcel: Parcel,
    limit: int = 20,
    offset: int = 0,
) -> ZoneMapListResponse:
    """List non-archived management zone maps for a parcel newest-first."""
    total = int(
        db.execute(
            select(func.count(ZoneMap.id)).where(
                ZoneMap.parcel_id == parcel.id,
                ZoneMap.archived_at.is_(None),
            )
        ).scalar_one()
        or 0
    )

    rows = list(
        db.execute(
            select(ZoneMap)
            .where(
                ZoneMap.parcel_id == parcel.id,
                ZoneMap.archived_at.is_(None),
            )
            .order_by(ZoneMap.created_at.desc(), ZoneMap.id.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )

    job_ids = [r.job_id for r in rows if r.job_id is not None]
    jobs_by_id: dict[uuid.UUID, JobStatus] = {}
    if job_ids:
        for j in db.execute(select(Job).where(Job.id.in_(job_ids))).scalars().all():
            jobs_by_id[j.id] = j.status

    items = [
        _to_zone_map_summary(
            r,
            job_status=jobs_by_id.get(r.job_id) if r.job_id else None,
        )
        for r in rows
    ]

    if rows:
        prov = _build_zone_provenance(rows[0])
    else:
        now_utc = datetime.now(UTC)
        prov = ProvenanceEnvelope(
            data_kind=DataKind.SATELLITE_DERIVED,
            epistemic_badge=EpistemicBadge.INSUFFICIENT_INPUTS,
            source_name="Copernicus Sentinel-2 L2A Multi-Date Composite (Planetary Computer STAC)",
            source_identifier=f"parcel:{parcel.id}:zone_maps",
            source_citation=COPERNICUS_ATTRIBUTION,
            retrieved_at=now_utc,
            observed_at=now_utc,
            method_name="Multi-Date Quantile-Seeded K-Means & 3x3 Morphological Despeckling",
            method_version=ZONE_METHOD_VERSION,
            spatial_resolution_m=10.0,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="zone_map_count",
                value=0,
                unit="maps",
                valid_pixel_fraction=None,
                missing_days=None,
                notes="No management zone maps generated for this parcel yet.",
            ),
            assumptions=[],
            missing_inputs=["zone_map.generated"],
            advisory_boundary_note=ZONE_ADVISORY_BOUNDARY_NOTE,
        )

    return ZoneMapListResponse(
        data=ZoneMapListData(
            parcel_id=parcel.id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        ),
        provenance=prov,
    )


def get_zone_map_detail(
    db: Session,
    *,
    zone_map: ZoneMap,
) -> ZoneMapDetailResponse:
    """Return full ZoneMap detail with ordered ManagementZones and RFC 7946 FeatureCollection."""
    job_status: JobStatus | None = None
    if zone_map.job_id is not None:
        job_row = db.get(Job, zone_map.job_id)
        if job_row is not None:
            job_status = job_row.status

    zone_rows = list(
        db.execute(
            select(ManagementZone)
            .where(ManagementZone.zone_map_id == zone_map.id)
            .order_by(ManagementZone.zone_rank.asc(), ManagementZone.id.asc())
        )
        .scalars()
        .all()
    )
    geom_map = _decode_zone_geojson_map(db, zone_rows)
    zone_items = [
        _to_management_zone_item(
            z,
            geom_map.get(z.id, GeoJsonMultiPolygon(coordinates=[])),
        )
        for z in zone_rows
    ]

    features = [
        ZoneGeoJsonFeature(
            id=str(z.id),
            properties=ZoneGeoJsonFeatureProperties(
                id=str(z.id),
                zone_id=str(z.id),
                zone_map_id=str(z.zone_map_id),
                zone_rank=z.zone_rank,
                zone_code=z.zone_code,
                label=z.label,
                color_hex=z.color_hex,
                area_ha=z.area_ha,
                area_pct=z.area_pct,
                primary_index_mean=z.primary_index_mean,
                is_user_edited=z.is_user_edited,
            ),
            geometry=z.geometry,
        )
        for z in zone_items
    ]

    return ZoneMapDetailResponse(
        data=ZoneMapDetailData(
            zone_map=_to_zone_map_summary(zone_map, job_status=job_status),
            zones=zone_items,
            feature_collection=ZoneGeoJsonFeatureCollection(features=features),
        ),
        provenance=_build_zone_provenance(zone_map, zones=zone_items),
    )


def update_zone_map_title(
    db: Session,
    *,
    zone_map: ZoneMap,
    farm: Farm,
    actor: User,
    payload: UpdateZoneMapRequest,
    request_id: str,
    ip_address: str | None,
) -> ZoneMapDetailResponse:
    """Update ZoneMap title cleanly and audit."""
    zone_map.title = payload.title
    zone_map.updated_at = datetime.now(UTC)
    record_audit_event(
        db,
        action="zone_map.update",
        resource_type="zone_map",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(zone_map.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"title": payload.title},
    )
    db.commit()
    db.refresh(zone_map)
    return get_zone_map_detail(db, zone_map=zone_map)


def archive_zone_map(
    db: Session,
    *,
    zone_map: ZoneMap,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str | None,
) -> ArchiveZoneMapResponse:
    """Soft-archive a ZoneMap and release any active job dedupe key."""
    now_utc = datetime.now(UTC)
    zone_map.archived_at = now_utc
    zone_map.updated_at = now_utc
    if zone_map.job_id is not None:
        linked_job = db.get(Job, zone_map.job_id)
        if linked_job is not None and linked_job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
            linked_job.dedupe_key = None
    record_audit_event(
        db,
        action="zone_map.archive",
        resource_type="zone_map",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(zone_map.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"parcel_id": str(zone_map.parcel_id)},
    )
    db.commit()
    return ArchiveZoneMapResponse(archived=True, zone_map_id=zone_map.id)


def update_management_zone(
    db: Session,
    *,
    zone_map: ZoneMap,
    zone_id: uuid.UUID,
    farm: Farm,
    actor: User,
    payload: UpdateManagementZoneRequest,
    request_id: str,
    ip_address: str | None,
) -> ZoneMapDetailResponse:
    """Relabel, recolor, or annotate a single ManagementZone."""
    zone = db.execute(
        select(ManagementZone).where(
            ManagementZone.id == zone_id,
            ManagementZone.zone_map_id == zone_map.id,
        )
    ).scalar_one_or_none()
    if zone is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Management zone not found in this zone map.",
        )

    changed: dict[str, Any] = {}
    if payload.label is not None:
        zone.label = payload.label
        changed["label"] = payload.label
    if payload.color_hex is not None:
        zone.color_hex = payload.color_hex
        changed["color_hex"] = payload.color_hex
    if "notes" in payload.model_fields_set:
        zone.notes = payload.notes
        changed["notes"] = payload.notes

    now_utc = datetime.now(UTC)
    zone.is_user_edited = True
    zone.updated_at = now_utc
    zone_map.is_user_edited = True
    zone_map.updated_at = now_utc

    record_audit_event(
        db,
        action="management_zone.update",
        resource_type="management_zone",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(zone.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"zone_map_id": str(zone_map.id), **changed},
    )
    db.commit()
    db.refresh(zone_map)
    return get_zone_map_detail(db, zone_map=zone_map)


MERGE_QUANTILES_OMITTED_ASSUMPTION = (
    "Quantiles (p10/p90) omitted after manual polygon merge to avoid approximate quantile averaging"
)


def _merge_stat_pair(
    t_stats: dict[str, Any] | None,
    s_stats: dict[str, Any] | None,
    w_t: float,
    w_s: float,
) -> dict[str, float | None] | None:
    if not t_stats and not s_stats:
        return None
    if not t_stats and s_stats:
        return {
            "mean": float(s_stats["mean"]),
            "std": float(s_stats["std"]),
            "p10": None,
            "p90": None,
        }
    if t_stats and not s_stats:
        return {
            "mean": float(t_stats["mean"]),
            "std": float(t_stats["std"]),
            "p10": None,
            "p90": None,
        }
    assert t_stats is not None and s_stats is not None
    w_total = w_t + w_s
    if w_total <= 0.0:
        w_t = 0.5
        w_s = 0.5
        w_total = 1.0

    mu_t = float(t_stats["mean"])
    mu_s = float(s_stats["mean"])
    mu = (w_t * mu_t + w_s * mu_s) / w_total
    std_t = float(t_stats["std"])
    std_s = float(s_stats["std"])
    var = (
        w_t * (std_t**2 + (mu_t - mu) ** 2) + w_s * (std_s**2 + (mu_s - mu) ** 2)
    ) / w_total
    return {
        "mean": round(mu, 6),
        "std": round(math.sqrt(max(0.0, var)), 6),
        "p10": None,
        "p90": None,
    }


def _sqlite_union_multipolygon(
    db: Session,
    target: ManagementZone,
    source: ManagementZone,
) -> tuple[str, float]:
    geom_map = _decode_zone_geojson_map(db, [target, source])
    t_coords = geom_map[target.id].coordinates
    s_coords = geom_map[source.id].coordinates
    merged_coords = [*t_coords, *s_coords]
    poly_strs: list[str] = []
    for poly in merged_coords:
        ring_strs = [
            "(" + ", ".join(f"{float(pt[0])} {float(pt[1])}" for pt in ring) + ")"
            for ring in poly
        ]
        poly_strs.append(f"({', '.join(ring_strs)})")
    ewkt = f"SRID=4326;MULTIPOLYGON({', '.join(poly_strs)})"
    return ewkt, round(float(target.area_ha) + float(source.area_ha), 4)


def merge_management_zones(
    db: Session,
    *,
    zone_map: ZoneMap,
    farm: Farm,
    actor: User,
    payload: MergeZonesRequest,
    request_id: str,
    ip_address: str | None,
) -> ZoneMapDetailResponse:
    """Merge source_zone_id into target_zone_id atomically via PostGIS ST_Union."""
    if payload.source_zone_id == payload.target_zone_id:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="source_zone_id and target_zone_id must be different zones.",
        )

    is_pg = _db_is_postgresql(db)
    zm_stmt = select(ZoneMap).where(ZoneMap.id == zone_map.id)
    if is_pg:
        zm_stmt = zm_stmt.with_for_update()
    locked_zm = db.execute(zm_stmt).scalar_one_or_none()
    if locked_zm is None or locked_zm.archived_at is not None:
        raise AppError(status_code=404, code="not_found", message="Zone map not found.")

    if locked_zm.status != ZoneMapStatus.READY:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Only ready zone maps can merge zones.",
        )

    zones_stmt = (
        select(ManagementZone)
        .where(ManagementZone.zone_map_id == locked_zm.id)
        .order_by(ManagementZone.zone_rank.asc(), ManagementZone.id.asc())
    )
    if is_pg:
        zones_stmt = zones_stmt.with_for_update()
    zones = list(db.execute(zones_stmt).scalars().all())

    by_id = {z.id: z for z in zones}
    source_zone = by_id.get(payload.source_zone_id)
    target_zone = by_id.get(payload.target_zone_id)
    if source_zone is None or target_zone is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Both source and target zones must belong to this zone map.",
        )

    if len(zones) <= 2:
        raise AppError(
            status_code=422,
            code="minimum_two_zones_required",
            message="At least two management zones are required; cannot merge below 2 zones.",
        )

    if is_pg:
        union_row = (
            db.execute(
                text(
                    """
                    WITH merged AS (
                        SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(
                            ST_Union(
                                ST_SnapToGrid(t.geometry, 1e-7),
                                ST_SnapToGrid(s.geometry, 1e-7)
                            )
                        ), 3)) AS geom
                        FROM management_zones t, management_zones s
                        WHERE t.id = :target_id AND s.id = :source_id
                    )
                    SELECT
                        ST_IsValid(geom) AS is_valid,
                        ST_Area(geom::geography) / 10000.0 AS area_ha,
                        ST_AsEWKT(geom) AS ewkt
                    FROM merged
                    """
                ),
                {"target_id": target_zone.id, "source_id": source_zone.id},
            )
            .mappings()
            .one()
        )
        merged_area_ha = round(float(union_row["area_ha"] or 0.0), 4)
        if not bool(union_row["is_valid"]) or merged_area_ha <= 0.0:
            raise AppError(
                status_code=422,
                code="invalid_geometry",
                message="Merged zone geometry is invalid or empty after PostGIS union.",
            )
        merged_ewkt = str(union_row["ewkt"])
    else:
        merged_ewkt, merged_area_ha = _sqlite_union_multipolygon(db, target_zone, source_zone)

    total_px = int(target_zone.pixel_count) + int(source_zone.pixel_count)
    w_t = float(target_zone.pixel_count) if total_px > 0 else float(target_zone.area_ha)
    w_s = float(source_zone.pixel_count) if total_px > 0 else float(source_zone.area_ha)

    # Merge primary stats (exact weighted mean and pooled std; p10/p90 omitted honestly)
    if target_zone.primary_index_mean is not None and source_zone.primary_index_mean is not None:
        merged_primary = _merge_stat_pair(
            {
                "mean": target_zone.primary_index_mean,
                "std": target_zone.primary_index_std or 0.0,
            },
            {
                "mean": source_zone.primary_index_mean,
                "std": source_zone.primary_index_std or 0.0,
            },
            w_t,
            w_s,
        )
        if merged_primary is not None:
            target_zone.primary_index_mean = merged_primary["mean"]
            target_zone.primary_index_std = merged_primary["std"]
    target_zone.primary_index_p10 = None
    target_zone.primary_index_p90 = None

    # Merge per-index stats dict
    t_stats_map = target_zone.index_stats_json or {}
    s_stats_map = source_zone.index_stats_json or {}
    all_keys = list(dict.fromkeys([*t_stats_map.keys(), *s_stats_map.keys()]))
    merged_index_stats: dict[str, Any] = {}
    for k in all_keys:
        combined = _merge_stat_pair(t_stats_map.get(k), s_stats_map.get(k), w_t, w_s)
        if combined is not None:
            merged_index_stats[k] = combined

    t_codes = list(target_zone.merged_from_codes_json or [target_zone.zone_code])
    s_codes = list(source_zone.merged_from_codes_json or [source_zone.zone_code])
    merged_codes = list(dict.fromkeys([*t_codes, *s_codes]))

    now_utc = datetime.now(UTC)
    target_zone.geometry = merged_ewkt  # type: ignore[assignment]
    target_zone.area_ha = merged_area_ha
    target_zone.pixel_count = total_px
    target_zone.index_stats_json = merged_index_stats
    target_zone.merged_from_codes_json = merged_codes
    target_zone.is_user_edited = True
    target_zone.updated_at = now_utc
    if payload.merged_label is not None:
        target_zone.label = payload.merged_label
    if payload.merged_color_hex is not None:
        target_zone.color_hex = payload.merged_color_hex

    source_code_deleted = source_zone.zone_code
    db.delete(source_zone)
    db.flush()

    surviving = [z for z in zones if z.id != source_zone.id]
    total_area_ha = sum(float(z.area_ha) for z in surviving)

    # Temporarily shift zone_rank by +1000 to guarantee zero uq_management_zones_map_rank collisions on renumber
    for idx, z in enumerate(surviving, start=1):
        z.zone_rank = idx + 1000
    db.flush()

    running_pct = 0.0
    count_surviving = len(surviving)
    for idx, z in enumerate(surviving, start=1):
        z.zone_rank = idx
        z.zone_code = f"Z{idx}"
        if idx == count_surviving:
            z.area_pct = round(max(0.0, 100.0 - running_pct), 2)
        else:
            pct = round((float(z.area_ha) / total_area_ha) * 100.0, 2) if total_area_ha > 0 else 0.0
            z.area_pct = pct
            running_pct += pct
        z.updated_at = now_utc

    existing_assumptions = list(locked_zm.assumptions_json or [])
    if MERGE_QUANTILES_OMITTED_ASSUMPTION not in existing_assumptions:
        existing_assumptions.append(MERGE_QUANTILES_OMITTED_ASSUMPTION)
    locked_zm.assumptions_json = existing_assumptions
    locked_zm.actual_zone_count = count_surviving
    locked_zm.is_user_edited = True
    locked_zm.updated_at = now_utc

    record_audit_event(
        db,
        action="zone_map.merge_zones",
        resource_type="zone_map",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(locked_zm.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "source_zone_id": str(payload.source_zone_id),
            "source_zone_code": source_code_deleted,
            "target_zone_id": str(payload.target_zone_id),
            "resulting_zone_count": count_surviving,
        },
    )
    db.commit()
    db.refresh(locked_zm)
    return get_zone_map_detail(db, zone_map=locked_zm)
