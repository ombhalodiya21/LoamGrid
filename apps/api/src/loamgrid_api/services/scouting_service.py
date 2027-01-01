# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import math
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Literal, cast

from geoalchemy2 import WKBElement, WKTElement
from sqlalchemy import bindparam, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.scouting import (
    ArchiveFieldEventResponse,
    AttachmentDownloadResponse,
    AttachmentItem,
    CreateFieldEventRequest,
    DeleteAttachmentResponse,
    FieldEventDetailResponse,
    FieldEventItem,
    FieldEventListData,
    FieldEventListResponse,
    FieldEventMutationData,
    FieldEventMutationResponse,
    PresignAttachmentRequest,
    PresignAttachmentResponse,
    UpdateFieldEventRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_api.services.geometry_service import decode_geometry_element
from loamgrid_api.services.quota_service import QuotaService
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.parcels import Parcel, Season
from loamgrid_core.models.scouting import (
    Attachment,
    AttachmentStatus,
    FieldEvent,
    FieldEventCategory,
    FieldEventSeverity,
    LocationSource,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)
from loamgrid_core.scouting.validation import (
    ALLOWED_IMAGE_MIME_TYPES,
    sanitize_attachment_filename,
    sniff_image_mime_type,
    validate_gps_accuracy_m,
    validate_observed_at_utc,
    validate_scouting_tags,
)

logger = logging.getLogger(__name__)

SCOUTING_PROXIMITY_METERS = 50.0
SCOUTING_METHOD_VERSION = "field-scouting-v1.0"
SCOUTING_ADVISORY_NOTE = (
    "Field scouting entries capture on-site observations and optional GPS coordinates; "
    "verify pest, disease, or irrigation findings physically before chemical or operational intervention."
)


def _db_is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    n = len(ring)
    for i in range(n - 1):
        x1, y1 = float(ring[i][0]), float(ring[i][1])
        x2, y2 = float(ring[i + 1][0]), float(ring[i + 1][1])
        if (y1 > lat) != (y2 > lat):
            x_intersect = (x2 - x1) * (lat - y1) / ((y2 - y1) or 1e-18) + x1
            if lon < x_intersect:
                inside = not inside
    return inside


def _point_to_segment_distance_m(
    lon: float,
    lat: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> float:
    lat_scale = 111_320.0
    lon_scale = 111_320.0 * max(0.05, math.cos(math.radians(lat)))
    px, py = lon * lon_scale, lat * lat_scale
    x1, y1 = ax * lon_scale, ay * lat_scale
    x2, y2 = bx * lon_scale, by * lat_scale
    dx, dy = x2 - x1, y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg_len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _check_event_spatial_proximity(
    db: Session,
    *,
    parcel: Parcel,
    lon: float,
    lat: float,
) -> tuple[bool, bool]:
    """Verify (within_parcel_boundary, within_50m) via PostGIS ST_Contains / ST_DWithin."""
    if _db_is_postgresql(db):
        row = db.execute(
            text(
                """
                SELECT
                    ST_Contains(boundary, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) AS within_boundary,
                    ST_DWithin(
                        boundary::geography,
                        ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,
                        :dist_m
                    ) AS within_50m
                FROM parcels
                WHERE id = :parcel_id
                """
            ).bindparams(
                bindparam("lon", lon),
                bindparam("lat", lat),
                bindparam("dist_m", SCOUTING_PROXIMITY_METERS),
                bindparam("parcel_id", parcel.id),
            )
        ).one()
        return bool(row.within_boundary), bool(row.within_50m)

    geojson = decode_geometry_element(parcel.boundary)
    rings = geojson.get("coordinates", [])
    if not rings:
        return False, False
    outer_ring = rings[0]
    inside_outer = _point_in_ring(lon, lat, outer_ring)
    inside_hole = any(_point_in_ring(lon, lat, hole) for hole in rings[1:])
    within_boundary = inside_outer and not inside_hole
    if within_boundary:
        return True, True

    min_dist = float("inf")
    for ring in rings:
        for i in range(len(ring) - 1):
            d = _point_to_segment_distance_m(
                lon,
                lat,
                float(ring[i][0]),
                float(ring[i][1]),
                float(ring[i + 1][0]),
                float(ring[i + 1][1]),
            )
            if d < min_dist:
                min_dist = d
    return False, min_dist <= SCOUTING_PROXIMITY_METERS


def _assert_event_within_50m(
    db: Session,
    *,
    parcel: Parcel,
    lon: float,
    lat: float,
) -> bool:
    if not (math.isfinite(lon) and math.isfinite(lat)):
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Event coordinates must be finite WGS84 longitude/latitude.",
        )
    within_boundary, within_50m = _check_event_spatial_proximity(
        db, parcel=parcel, lon=lon, lat=lat
    )
    if not within_50m:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Field event coordinates must be inside or within 50 m of the parcel boundary.",
            details={
                "reason": "event_point_outside_parcel",
                "max_distance_m": SCOUTING_PROXIMITY_METERS,
            },
        )
    return within_boundary


def _validate_season_for_parcel(
    db: Session,
    *,
    parcel_id: uuid.UUID,
    season_id: uuid.UUID | None,
) -> uuid.UUID | None:
    if season_id is None:
        return None
    season = db.get(Season, season_id)
    if season is None or season.archived_at is not None or season.parcel_id != parcel_id:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Referenced season does not belong to this parcel or is archived.",
            details={"field": "season_id"},
        )
    return season.id


def _serialize_attachment(
    att: Attachment,
    *,
    storage: StorageAdapter | None = None,
) -> AttachmentItem:
    thumbnail_url: str | None = None
    if (
        storage is not None
        and att.status == AttachmentStatus.READY
        and att.exif_stripped
        and att.thumbnail_object_key
    ):
        thumbnail_url = storage.presign_get(att.thumbnail_object_key, expires_in=300)

    return AttachmentItem(
        id=att.id,
        field_event_id=att.field_event_id,
        client_attachment_id=att.client_attachment_id,
        status=att.status,
        original_filename=att.original_filename,
        declared_mime_type=att.declared_mime_type,
        verified_mime_type=att.verified_mime_type,
        byte_size=int(att.byte_size or 0),
        width_px=att.width_px,
        height_px=att.height_px,
        sha256_checksum=att.sha256_checksum,
        exif_stripped=bool(att.exif_stripped),
        exif_stripped_at=_ensure_utc(att.exif_stripped_at) if att.exif_stripped_at else None,
        rejection_reason=att.rejection_reason,
        thumbnail_url=thumbnail_url,
        created_at=_ensure_utc(att.created_at),
        updated_at=_ensure_utc(att.updated_at),
    )


def _extract_event_lon_lat(db: Session, event_row: FieldEvent) -> tuple[float, float]:
    if _db_is_postgresql(db):
        coords = db.execute(
            select(
                func.ST_X(FieldEvent.location).label("lon"),
                func.ST_Y(FieldEvent.location).label("lat"),
            ).where(FieldEvent.id == event_row.id)
        ).one()
        return float(coords.lon), float(coords.lat)
    pt = parse_point_element(event_row.location)
    if pt is None:
        return 0.0, 0.0
    return float(pt.lon), float(pt.lat)


def _serialize_event(
    event_row: FieldEvent,
    *,
    lon: float,
    lat: float,
    attachments: list[Attachment],
    storage: StorageAdapter | None = None,
) -> FieldEventItem:
    return FieldEventItem(
        id=event_row.id,
        farm_id=event_row.farm_id,
        parcel_id=event_row.parcel_id,
        season_id=event_row.season_id,
        client_event_id=event_row.client_event_id,
        version=int(event_row.version),
        category=event_row.category,
        severity=event_row.severity,
        title=event_row.title,
        notes=event_row.notes,
        tags=[str(t) for t in (event_row.tags_json or [])],
        longitude=round(float(lon), 7),
        latitude=round(float(lat), 7),
        within_parcel_boundary=bool(event_row.within_parcel_boundary),
        gps_accuracy_m=event_row.gps_accuracy_m,
        location_source=event_row.location_source,
        observed_at=_ensure_utc(event_row.observed_at),
        synced_at=_ensure_utc(event_row.synced_at),
        created_by_user_id=event_row.created_by_user_id,
        updated_by_user_id=event_row.updated_by_user_id,
        attachments=[
            _serialize_attachment(att, storage=storage) for att in attachments
        ],
        created_at=_ensure_utc(event_row.created_at),
        updated_at=_ensure_utc(event_row.updated_at),
    )


def _build_scouting_provenance(
    *,
    parcel: Parcel,
    source_identifier: str,
    observed_at: datetime | ObservedTimeRange,
    retrieved_at: datetime,
    gps_accuracy_m: float | None = None,
    location_source: LocationSource | None = None,
) -> ProvenanceEnvelope:
    source_label = (
        f"GPS ({location_source.value})"
        if location_source is not None
        else "Field scout log (GPS / map pin)"
    )
    return ProvenanceEnvelope(
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        source_name="LoamGrid Field Scouting Log",
        source_identifier=source_identifier,
        source_citation=f"On-site field scouting observations for parcel {parcel.parcel_code}.",
        retrieved_at=retrieved_at,
        observed_at=observed_at,
        method_name=f"Field observation entry via {source_label}",
        method_version=SCOUTING_METHOD_VERSION,
        spatial_resolution_m=None,
        resampling_method=None,
        uncertainty=UncertaintySpec(
            metric="gps_accuracy_m" if gps_accuracy_m is not None else None,
            value=gps_accuracy_m,
            unit="m" if gps_accuracy_m is not None else None,
            valid_pixel_fraction=None,
            missing_days=None,
            notes=(
                f"Device horizontal GPS accuracy reported as +/- {gps_accuracy_m:.1f} m."
                if gps_accuracy_m is not None
                else "Observed field point recorded with parcel boundary proximity validation (<= 50 m)."
            ),
        ),
        assumptions=[
            "Field observation points validated within 50 m of parcel boundary via PostGIS ST_DWithin.",
            "Photo attachments are magic-byte verified and stripped of EXIF/GPS metadata in the worker.",
        ],
        missing_inputs=[],
        advisory_boundary_note=SCOUTING_ADVISORY_NOTE,
    )


def _load_attachments_by_event(
    db: Session,
    event_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[Attachment]]:
    if not event_ids:
        return {}
    rows = list(
        db.execute(
            select(Attachment)
            .where(
                Attachment.field_event_id.in_(event_ids),
                Attachment.archived_at.is_(None),
            )
            .order_by(Attachment.created_at.asc())
        )
        .scalars()
        .all()
    )
    grouped: dict[uuid.UUID, list[Attachment]] = defaultdict(list)
    for att in rows:
        grouped[att.field_event_id].append(att)
    return grouped


def list_parcel_field_events(
    db: Session,
    *,
    parcel: Parcel,
    storage: StorageAdapter,
    limit: int = 50,
    offset: int = 0,
    category: FieldEventCategory | None = None,
    severity: FieldEventSeverity | None = None,
    since_updated_at: datetime | None = None,
) -> FieldEventListResponse:
    """List non-archived field events for a parcel newest-first with presigned thumbnails."""
    filters: list[Any] = [
        FieldEvent.parcel_id == parcel.id,
        FieldEvent.archived_at.is_(None),
    ]
    if category is not None:
        filters.append(FieldEvent.category == category)
    if severity is not None:
        filters.append(FieldEvent.severity == severity)
    if since_updated_at is not None:
        filters.append(FieldEvent.updated_at >= _ensure_utc(since_updated_at))

    total = int(
        db.execute(select(func.count(FieldEvent.id)).where(*filters)).scalar_one() or 0
    )

    items: list[FieldEventItem] = []
    if _db_is_postgresql(db):
        rows = db.execute(
            select(
                FieldEvent,
                func.ST_X(FieldEvent.location).label("lon"),
                func.ST_Y(FieldEvent.location).label("lat"),
            )
            .where(*filters)
            .order_by(FieldEvent.observed_at.desc(), FieldEvent.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        pg_events: list[tuple[FieldEvent, float, float]] = [
            (cast(FieldEvent, r[0]), float(r[1]), float(r[2])) for r in rows
        ]
        event_ids = [ev.id for ev, _, _ in pg_events]
        att_map = _load_attachments_by_event(db, event_ids)
        for ev, lon, lat in pg_events:
            items.append(
                _serialize_event(
                    ev,
                    lon=lon,
                    lat=lat,
                    attachments=att_map.get(ev.id, []),
                    storage=storage,
                )
            )
    else:
        events = list(
            db.execute(
                select(FieldEvent)
                .where(*filters)
                .order_by(FieldEvent.observed_at.desc(), FieldEvent.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        event_ids = [ev.id for ev in events]
        att_map = _load_attachments_by_event(db, event_ids)
        for ev in events:
            lon, lat = _extract_event_lon_lat(db, ev)
            items.append(
                _serialize_event(
                    ev,
                    lon=lon,
                    lat=lat,
                    attachments=att_map.get(ev.id, []),
                    storage=storage,
                )
            )

    now = datetime.now(UTC)
    if items:
        observed_range: datetime | ObservedTimeRange = ObservedTimeRange(
            start=min(it.observed_at for it in items),
            end=max(it.observed_at for it in items),
        )
    else:
        observed_range = now

    return FieldEventListResponse(
        data=FieldEventListData(
            parcel_id=parcel.id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        ),
        provenance=_build_scouting_provenance(
            parcel=parcel,
            source_identifier=f"parcel:{parcel.id}:field_events",
            observed_at=observed_range,
            retrieved_at=now,
        ),
    )


def _load_serialized_event(
    db: Session,
    *,
    event_row: FieldEvent,
    storage: StorageAdapter,
) -> FieldEventItem:
    lon, lat = _extract_event_lon_lat(db, event_row)
    att_map = _load_attachments_by_event(db, [event_row.id])
    return _serialize_event(
        event_row,
        lon=lon,
        lat=lat,
        attachments=att_map.get(event_row.id, []),
        storage=storage,
    )


def create_field_event(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CreateFieldEventRequest,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str | None,
) -> FieldEventMutationResponse:
    """Create a field event idempotently keyed by (farm_id, client_event_id)."""
    title = payload.title.strip()
    if not title:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Title cannot be blank.",
            details={"field": "title"},
        )

    try:
        gps_accuracy = validate_gps_accuracy_m(payload.gps_accuracy_m)
        observed_at = validate_observed_at_utc(payload.observed_at)
        tags = validate_scouting_tags(payload.tags)
    except ValueError as exc:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=str(exc),
        ) from exc

    season_id = _validate_season_for_parcel(
        db, parcel_id=parcel.id, season_id=payload.season_id
    )
    within_boundary = _assert_event_within_50m(
        db, parcel=parcel, lon=payload.longitude, lat=payload.latitude
    )

    existing = db.execute(
        select(FieldEvent).where(
            FieldEvent.farm_id == farm.id,
            FieldEvent.client_event_id == payload.client_event_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.parcel_id != parcel.id or existing.archived_at is not None:
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message="client_event_id is already associated with another parcel or archived record.",
            )
        serialized = _load_serialized_event(db, event_row=existing, storage=storage)
        return FieldEventMutationResponse(
            data=FieldEventMutationData(event=serialized, idempotent_replay=True),
            provenance=_build_scouting_provenance(
                parcel=parcel,
                source_identifier=f"field_event:{existing.id}",
                observed_at=serialized.observed_at,
                retrieved_at=serialized.synced_at,
                gps_accuracy_m=serialized.gps_accuracy_m,
                location_source=serialized.location_source,
            ),
        )

    now = datetime.now(UTC)
    notes_clean = payload.notes.strip() if payload.notes and payload.notes.strip() else None
    new_event = FieldEvent(
        farm_id=farm.id,
        parcel_id=parcel.id,
        season_id=season_id,
        client_event_id=payload.client_event_id,
        version=1,
        category=payload.category,
        severity=payload.severity,
        title=title,
        notes=notes_clean,
        tags_json=tags,
        location=WKTElement(f"POINT({payload.longitude} {payload.latitude})", srid=4326),
        within_parcel_boundary=within_boundary,
        gps_accuracy_m=gps_accuracy,
        location_source=payload.location_source,
        observed_at=observed_at,
        synced_at=now,
        created_by_user_id=actor.id,
        updated_by_user_id=actor.id,
    )

    try:
        with db.begin_nested():
            db.add(new_event)
            db.flush()
    except IntegrityError as exc:
        raced = db.execute(
            select(FieldEvent).where(
                FieldEvent.farm_id == farm.id,
                FieldEvent.client_event_id == payload.client_event_id,
            )
        ).scalar_one_or_none()
        if raced is not None and raced.parcel_id == parcel.id and raced.archived_at is None:
            serialized = _load_serialized_event(db, event_row=raced, storage=storage)
            return FieldEventMutationResponse(
                data=FieldEventMutationData(event=serialized, idempotent_replay=True),
                provenance=_build_scouting_provenance(
                    parcel=parcel,
                    source_identifier=f"field_event:{raced.id}",
                    observed_at=serialized.observed_at,
                    retrieved_at=serialized.synced_at,
                    gps_accuracy_m=serialized.gps_accuracy_m,
                    location_source=serialized.location_source,
                ),
            )
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Duplicate client_event_id conflict on field event creation.",
        ) from exc

    record_audit_event(
        db,
        action="field_event.create",
        resource_type="field_event",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(new_event.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "client_event_id": str(payload.client_event_id),
            "category": payload.category.value,
            "severity": payload.severity.value,
        },
    )
    mark_season_rollup_stale(db, parcel.id, new_event.season_id)
    db.commit()
    db.refresh(new_event)

    serialized = _load_serialized_event(db, event_row=new_event, storage=storage)
    return FieldEventMutationResponse(
        data=FieldEventMutationData(event=serialized, idempotent_replay=False),
        provenance=_build_scouting_provenance(
            parcel=parcel,
            source_identifier=f"field_event:{new_event.id}",
            observed_at=serialized.observed_at,
            retrieved_at=serialized.synced_at,
            gps_accuracy_m=serialized.gps_accuracy_m,
            location_source=serialized.location_source,
        ),
    )


def get_field_event_detail(
    db: Session,
    *,
    event_row: FieldEvent,
    parcel: Parcel,
    storage: StorageAdapter,
) -> FieldEventDetailResponse:
    """Return a single field event with presigned attachment thumbnails."""
    serialized = _load_serialized_event(db, event_row=event_row, storage=storage)
    return FieldEventDetailResponse(
        data=serialized,
        provenance=_build_scouting_provenance(
            parcel=parcel,
            source_identifier=f"field_event:{event_row.id}",
            observed_at=serialized.observed_at,
            retrieved_at=serialized.synced_at,
            gps_accuracy_m=serialized.gps_accuracy_m,
            location_source=serialized.location_source,
        ),
    )


def update_field_event(
    db: Session,
    *,
    event_row: FieldEvent,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: UpdateFieldEventRequest,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str | None,
) -> FieldEventDetailResponse:
    """Update a field event with optimistic version locking; returns 409 sync_conflict on stale edits."""
    stmt = select(FieldEvent).where(FieldEvent.id == event_row.id)
    if _db_is_postgresql(db):
        stmt = stmt.with_for_update()
    locked = db.execute(stmt).scalar_one_or_none()
    if locked is None or locked.archived_at is not None:
        raise AppError(status_code=404, code="not_found", message="Field event not found.")

    if int(locked.version) != payload.expected_version:
        server_record = _load_serialized_event(db, event_row=locked, storage=storage)
        raise AppError(
            status_code=409,
            code="sync_conflict",
            message=(
                f"Field event version mismatch (expected {payload.expected_version}, "
                f"server is at {locked.version})."
            ),
            details={
                "code": "sync_conflict",
                "server_version": int(locked.version),
                "server_record": server_record.model_dump(mode="json"),
            },
        )

    fields_set = payload.model_fields_set
    old_season_id = locked.season_id

    if "title" in fields_set:
        if payload.title is None or not payload.title.strip():
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Title cannot be blank.",
                details={"field": "title"},
            )
        locked.title = payload.title.strip()

    if "notes" in fields_set:
        locked.notes = (
            payload.notes.strip() if payload.notes and payload.notes.strip() else None
        )

    if "category" in fields_set and payload.category is not None:
        locked.category = payload.category

    if "severity" in fields_set and payload.severity is not None:
        locked.severity = payload.severity

    if "location_source" in fields_set and payload.location_source is not None:
        locked.location_source = payload.location_source

    if "tags" in fields_set:
        try:
            locked.tags_json = validate_scouting_tags(payload.tags)
        except ValueError as exc:
            raise AppError(status_code=422, code="invalid_input", message=str(exc)) from exc

    if "gps_accuracy_m" in fields_set:
        try:
            locked.gps_accuracy_m = validate_gps_accuracy_m(payload.gps_accuracy_m)
        except ValueError as exc:
            raise AppError(status_code=422, code="invalid_input", message=str(exc)) from exc

    if "observed_at" in fields_set and payload.observed_at is not None:
        try:
            locked.observed_at = validate_observed_at_utc(payload.observed_at)
        except ValueError as exc:
            raise AppError(status_code=422, code="invalid_input", message=str(exc)) from exc

    if "season_id" in fields_set:
        locked.season_id = _validate_season_for_parcel(
            db, parcel_id=parcel.id, season_id=payload.season_id
        )

    if "longitude" in fields_set or "latitude" in fields_set:
        cur_lon, cur_lat = _extract_event_lon_lat(db, locked)
        new_lon = payload.longitude if payload.longitude is not None else cur_lon
        new_lat = payload.latitude if payload.latitude is not None else cur_lat
        within_boundary = _assert_event_within_50m(
            db, parcel=parcel, lon=new_lon, lat=new_lat
        )
        locked.location = cast(
            WKBElement, WKTElement(f"POINT({new_lon} {new_lat})", srid=4326)
        )
        locked.within_parcel_boundary = within_boundary

    now = datetime.now(UTC)
    locked.version = int(locked.version) + 1
    locked.synced_at = now
    locked.updated_by_user_id = actor.id

    record_audit_event(
        db,
        action="field_event.update",
        resource_type="field_event",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(locked.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"new_version": locked.version},
    )
    mark_season_rollup_stale(db, parcel.id, old_season_id)
    if locked.season_id != old_season_id:
        mark_season_rollup_stale(db, parcel.id, locked.season_id)
    db.commit()
    db.refresh(locked)

    serialized = _load_serialized_event(db, event_row=locked, storage=storage)
    return FieldEventDetailResponse(
        data=serialized,
        provenance=_build_scouting_provenance(
            parcel=parcel,
            source_identifier=f"field_event:{locked.id}",
            observed_at=serialized.observed_at,
            retrieved_at=serialized.synced_at,
            gps_accuracy_m=serialized.gps_accuracy_m,
            location_source=serialized.location_source,
        ),
    )


def _delete_attachment_blobs(storage: StorageAdapter, att: Attachment) -> None:
    for key in (att.staging_object_key, att.object_key, att.thumbnail_object_key):
        if key:
            try:
                storage.delete_object(key)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Best-effort S3 delete failed for attachment key %s (%s)",
                    key,
                    type(exc).__name__,
                )


def delete_field_event(
    db: Session,
    *,
    event_row: FieldEvent,
    farm: Farm,
    actor: User,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str | None,
) -> ArchiveFieldEventResponse:
    """Soft-archive a field event and delete its attachment blobs to free quota."""
    now = datetime.now(UTC)
    attachments = list(
        db.execute(
            select(Attachment).where(
                Attachment.field_event_id == event_row.id,
                Attachment.archived_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for att in attachments:
        _delete_attachment_blobs(storage, att)
        att.archived_at = now
        att.staging_object_key = None

    event_row.archived_at = now
    event_row.updated_by_user_id = actor.id

    record_audit_event(
        db,
        action="field_event.archive",
        resource_type="field_event",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(event_row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"archived_attachments": len(attachments)},
    )
    mark_season_rollup_stale(db, event_row.parcel_id, event_row.season_id)
    db.commit()
    return ArchiveFieldEventResponse(archived=True, field_event_id=event_row.id)


def presign_attachment_upload(
    db: Session,
    *,
    event_row: FieldEvent,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: PresignAttachmentRequest,
    settings: Settings,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str | None,
) -> PresignAttachmentResponse:
    """Validate mime/size/quota and issue a direct-to-storage presigned PUT URL."""
    declared_mime = payload.declared_mime_type.strip().lower()
    if declared_mime not in ALLOWED_IMAGE_MIME_TYPES:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Unsupported attachment MIME type. Allowed: image/jpeg, image/png, image/webp.",
            details={
                "field": "declared_mime_type",
                "allowed": sorted(ALLOWED_IMAGE_MIME_TYPES),
            },
        )

    if payload.declared_byte_size > settings.ATTACHMENT_MAX_BYTES:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                f"Attachment size ({payload.declared_byte_size} bytes) exceeds "
                f"{settings.ATTACHMENT_MAX_BYTES} byte limit."
            ),
            details={
                "field": "declared_byte_size",
                "max_bytes": settings.ATTACHMENT_MAX_BYTES,
            },
        )

    if payload.client_attachment_id is not None:
        existing_att = db.execute(
            select(Attachment).where(
                Attachment.farm_id == farm.id,
                Attachment.client_attachment_id == payload.client_attachment_id,
            )
        ).scalar_one_or_none()
        if existing_att is not None:
            if (
                existing_att.field_event_id == event_row.id
                and existing_att.archived_at is None
                and existing_att.status == AttachmentStatus.PENDING_UPLOAD
                and existing_att.staging_object_key
            ):
                ttl = settings.ATTACHMENT_PRESIGN_PUT_TTL_SECONDS
                put_url = storage.presign_put(
                    existing_att.staging_object_key,
                    content_type=existing_att.declared_mime_type,
                    max_bytes=settings.ATTACHMENT_MAX_BYTES,
                    expires_in=ttl,
                )
                return PresignAttachmentResponse(
                    attachment_id=existing_att.id,
                    field_event_id=event_row.id,
                    status=existing_att.status,
                    upload_url=put_url,
                    required_headers={"Content-Type": existing_att.declared_mime_type},
                    expires_in_seconds=ttl,
                    idempotent_replay=True,
                )
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message="client_attachment_id already exists on another event or finalized attachment.",
            )

    active_count = int(
        db.execute(
            select(func.count(Attachment.id)).where(
                Attachment.field_event_id == event_row.id,
                Attachment.archived_at.is_(None),
                Attachment.status != AttachmentStatus.REJECTED,
            )
        ).scalar_one()
        or 0
    )
    if active_count >= settings.ATTACHMENT_MAX_PER_EVENT:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                f"Maximum {settings.ATTACHMENT_MAX_PER_EVENT} attachments allowed per field event."
            ),
            details={
                "reason": "max_attachments_exceeded",
                "max_attachments": settings.ATTACHMENT_MAX_PER_EVENT,
            },
        )

    QuotaService.assert_storage_quota(
        db,
        farm.id,
        float(payload.declared_byte_size) / (1024.0 * 1024.0),
    )

    safe_name = sanitize_attachment_filename(payload.original_filename)
    att_id = uuid.uuid4()
    staging_key = f"staging/attachments/{farm.id}/{parcel.id}/{att_id}/{safe_name}"

    att = Attachment(
        id=att_id,
        farm_id=farm.id,
        parcel_id=parcel.id,
        field_event_id=event_row.id,
        client_attachment_id=payload.client_attachment_id,
        status=AttachmentStatus.PENDING_UPLOAD,
        original_filename=safe_name[:180],
        declared_mime_type=declared_mime,
        staging_object_key=staging_key,
        byte_size=0,
        exif_stripped=False,
        uploaded_by_user_id=actor.id,
    )
    try:
        with db.begin_nested():
            db.add(att)
            db.flush()
    except IntegrityError as exc:
        if payload.client_attachment_id is not None:
            raced = db.execute(
                select(Attachment).where(
                    Attachment.farm_id == farm.id,
                    Attachment.client_attachment_id == payload.client_attachment_id,
                )
            ).scalar_one_or_none()
            if (
                raced is not None
                and raced.field_event_id == event_row.id
                and raced.archived_at is None
                and raced.status == AttachmentStatus.PENDING_UPLOAD
                and raced.staging_object_key
            ):
                ttl = settings.ATTACHMENT_PRESIGN_PUT_TTL_SECONDS
                put_url = storage.presign_put(
                    raced.staging_object_key,
                    content_type=raced.declared_mime_type,
                    max_bytes=settings.ATTACHMENT_MAX_BYTES,
                    expires_in=ttl,
                )
                return PresignAttachmentResponse(
                    attachment_id=raced.id,
                    field_event_id=event_row.id,
                    status=raced.status,
                    upload_url=put_url,
                    required_headers={"Content-Type": raced.declared_mime_type},
                    expires_in_seconds=ttl,
                    idempotent_replay=True,
                )
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="client_attachment_id already exists on another event or finalized attachment.",
        ) from exc

    record_audit_event(
        db,
        action="attachment.presign",
        resource_type="attachment",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(att_id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "field_event_id": str(event_row.id),
            "declared_mime_type": declared_mime,
            "declared_byte_size": payload.declared_byte_size,
        },
    )
    db.commit()

    ttl = settings.ATTACHMENT_PRESIGN_PUT_TTL_SECONDS
    upload_url = storage.presign_put(
        staging_key,
        content_type=declared_mime,
        max_bytes=settings.ATTACHMENT_MAX_BYTES,
        expires_in=ttl,
    )
    return PresignAttachmentResponse(
        attachment_id=att_id,
        field_event_id=event_row.id,
        status=AttachmentStatus.PENDING_UPLOAD,
        upload_url=upload_url,
        required_headers={"Content-Type": declared_mime},
        expires_in_seconds=ttl,
        idempotent_replay=False,
    )


def finalize_attachment_upload(
    db: Session,
    *,
    attachment: Attachment,
    farm: Farm,
    actor: User,
    settings: Settings,
    storage: StorageAdapter,
    dispatcher: JobDispatcher,
    request_id: str,
    ip_address: str | None,
) -> AttachmentItem:
    """Verify staged object size & magic bytes, reject spoofs, and queue EXIF sanitization."""
    stmt = select(Attachment).where(Attachment.id == attachment.id)
    if _db_is_postgresql(db):
        stmt = stmt.with_for_update()
    locked = db.execute(stmt).scalar_one_or_none()
    if locked is None or locked.archived_at is not None:
        raise AppError(status_code=404, code="not_found", message="Attachment not found.")

    if locked.status in (AttachmentStatus.READY, AttachmentStatus.PROCESSING_EXIF):
        return _serialize_attachment(locked, storage=storage)

    if locked.status == AttachmentStatus.REJECTED or not locked.staging_object_key:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Attachment cannot be finalized in its current state.",
            details={"status": locked.status.value},
        )

    staging_key = locked.staging_object_key
    meta = storage.head_object(staging_key)
    if meta is None:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Uploaded attachment was not found in staging storage.",
            details={"reason": "staging_object_missing"},
        )

    actual_bytes = int(meta.get("content_length") or 0)
    if actual_bytes <= 0 or actual_bytes > settings.ATTACHMENT_MAX_BYTES:
        _delete_attachment_blobs(storage, locked)
        locked.status = AttachmentStatus.REJECTED
        locked.rejection_reason = "payload_size_out_of_bounds"
        locked.staging_object_key = None
        db.commit()
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                f"Uploaded object size ({actual_bytes} bytes) is outside allowed bounds "
                f"(1..{settings.ATTACHMENT_MAX_BYTES})."
            ),
            details={"reason": "payload_size_out_of_bounds"},
        )

    try:
        QuotaService.assert_storage_quota(
            db,
            farm.id,
            float(actual_bytes) / (1024.0 * 1024.0),
        )
    except AppError as exc:
        if exc.code == "quota_exceeded":
            _delete_attachment_blobs(storage, locked)
            locked.status = AttachmentStatus.REJECTED
            locked.rejection_reason = "storage_quota_exceeded"
            locked.staging_object_key = None
            record_audit_event(
                db,
                action="attachment.rejected_quota_exceeded",
                resource_type="attachment",
                actor_user_id=actor.id,
                farm_id=farm.id,
                resource_id=str(locked.id),
                request_id=request_id,
                ip_address=ip_address,
                detail={"actual_byte_size": actual_bytes},
            )
            db.commit()
        raise

    header_bytes = storage.get_byte_range(staging_key, num_bytes=32)
    sniffed_mime = sniff_image_mime_type(header_bytes)
    if sniffed_mime is None:
        _delete_attachment_blobs(storage, locked)
        locked.status = AttachmentStatus.REJECTED
        locked.rejection_reason = "invalid_image_magic_bytes"
        locked.staging_object_key = None
        record_audit_event(
            db,
            action="attachment.rejected_magic_bytes",
            resource_type="attachment",
            actor_user_id=actor.id,
            farm_id=farm.id,
            resource_id=str(locked.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={"declared_mime_type": locked.declared_mime_type},
        )
        db.commit()
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                "Uploaded file header failed image magic-byte verification "
                "(only JPEG, PNG, and WebP are accepted)."
            ),
            details={"reason": "invalid_image_magic_bytes"},
        )

    locked.status = AttachmentStatus.PROCESSING_EXIF
    locked.verified_mime_type = sniffed_mime
    locked.byte_size = actual_bytes

    dedupe_key = f"attachment:{locked.id}:exif"
    existing_job = db.execute(
        select(Job).where(
            Job.dedupe_key == dedupe_key,
            Job.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
    ).scalar_one_or_none()
    dispatched_job: Job | None = existing_job
    if dispatched_job is None:
        dispatched_job = Job(
            job_type="attachment.sanitize_exif",
            status=JobStatus.QUEUED,
            farm_id=farm.id,
            resource_type="attachment",
            resource_id=locked.id,
            payload={"attachment_id": str(locked.id)},
            dedupe_key=dedupe_key,
            triggered_by_user_id=actor.id,
        )
        db.add(dispatched_job)

    record_audit_event(
        db,
        action="attachment.finalize",
        resource_type="attachment",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(locked.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "verified_mime_type": sniffed_mime,
            "actual_byte_size": actual_bytes,
        },
    )
    db.commit()
    db.refresh(locked)

    try:
        if dispatched_job is not None:
            dispatcher.dispatch_pending([dispatched_job])
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Post-commit JobDispatcher.dispatch_pending() failed for attachment %s (%s)",
            locked.id,
            type(exc).__name__,
        )

    return _serialize_attachment(locked, storage=storage)


def get_attachment_download_url(
    *,
    attachment: Attachment,
    storage: StorageAdapter,
    variant: Literal["clean", "thumbnail"] = "clean",
) -> AttachmentDownloadResponse:
    """Issue a short-lived presigned GET URL only after worker EXIF stripping completes."""
    if attachment.status != AttachmentStatus.READY or not attachment.exif_stripped:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Attachment is not ready for download until EXIF sanitization completes.",
            details={
                "reason": "attachment_not_ready",
                "status": attachment.status.value,
            },
        )

    key = (
        attachment.thumbnail_object_key
        if variant == "thumbnail"
        else attachment.object_key
    )
    if not key:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Sanitized attachment object is not available.",
        )

    ttl = 300
    download_url = storage.presign_get(key, expires_in=ttl)
    mime_type = (
        "image/webp"
        if variant == "thumbnail"
        else (attachment.verified_mime_type or attachment.declared_mime_type)
    )
    return AttachmentDownloadResponse(
        attachment_id=attachment.id,
        variant=variant,
        download_url=download_url,
        mime_type=mime_type,
        byte_size=int(attachment.byte_size or 0),
        expires_in_seconds=ttl,
    )


def delete_attachment(
    db: Session,
    *,
    attachment: Attachment,
    farm: Farm,
    actor: User,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str | None,
) -> DeleteAttachmentResponse:
    """Delete attachment S3 objects and soft-archive row."""
    _delete_attachment_blobs(storage, attachment)
    attachment.archived_at = datetime.now(UTC)
    attachment.staging_object_key = None

    record_audit_event(
        db,
        action="attachment.archive",
        resource_type="attachment",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(attachment.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"field_event_id": str(attachment.field_event_id)},
    )
    db.commit()
    return DeleteAttachmentResponse(archived=True, attachment_id=attachment.id)
