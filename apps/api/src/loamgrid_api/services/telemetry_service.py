# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hmac
import math
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from geoalchemy2 import WKTElement
from sqlalchemy import bindparam, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.telemetry import (
    ArchiveDeviceResponse,
    CreateDeviceRequest,
    DeviceCreatedResponse,
    DeviceItem,
    DeviceListResponse,
    IngestReadingsData,
    IngestReadingsResponse,
    ObservedSeriesBlock,
    ParcelSensorsResponse,
    ReadingInputItem,
    RotateCredentialResponse,
    SensorReadingItem,
    SimulateDeviceData,
    SimulateDeviceRequest,
    SimulateDeviceResponse,
    SimulatedSeriesBlock,
    TelemetrySeriesData,
    UpdateDeviceRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_api.services.geometry_service import decode_geometry_element
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.telemetry import (
    Device,
    DeviceStatus,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)
from loamgrid_core.security import hash_opaque_token
from loamgrid_core.telemetry import (
    MAX_BATCH_SIZE,
    TELEMETRY_INGEST_METHOD_VERSION,
    VIRTUAL_SIM_METHOD_VERSION,
    TelemetryValidationError,
    ValidatedReading,
    generate_virtual_scenario,
    validate_batch_limits,
    validate_reading_input,
)

DEVICE_PROXIMITY_METERS = 50.0
_DEVICE_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_DUMMY_CREDENTIAL_HASH = hash_opaque_token("loamgrid-dummy-device-secret-timing-equalizer")


@dataclass(frozen=True, slots=True)
class RawTelemetryPoint:
    """Internal raw reading tuple passed into TelemetryIngestionService.ingest_batch()."""

    metric_code: SensorMetricCode | str
    value: float | int
    unit: str
    observed_at: datetime
    scenario_name: str | None = None
    metadata_json: dict[str, Any] | None = None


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


def _check_device_parcel_proximity(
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
                bindparam("dist_m", DEVICE_PROXIMITY_METERS),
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
    return False, min_dist <= DEVICE_PROXIMITY_METERS


def _serialize_device(device: Device) -> DeviceItem:
    pt = parse_point_element(device.location)
    lon = pt.lon if pt is not None else 0.0
    lat = pt.lat if pt is not None else 0.0
    return DeviceItem(
        id=device.id,
        farm_id=device.farm_id,
        parcel_id=device.parcel_id,
        device_code=device.device_code,
        name=device.name,
        device_type=device.device_type,
        longitude=lon,
        latitude=lat,
        within_parcel_boundary=device.within_parcel_boundary,
        is_virtual=device.is_virtual,
        status=device.status,
        credential_prefix=device.credential_prefix,
        last_seen_at=_ensure_utc(device.last_seen_at) if device.last_seen_at else None,
        notes=device.notes,
        created_at=_ensure_utc(device.created_at),
        updated_at=_ensure_utc(device.updated_at),
    )


def _serialize_reading(row: SensorReading) -> SensorReadingItem:
    return SensorReadingItem(
        id=row.id,
        device_id=row.device_id,
        farm_id=row.farm_id,
        parcel_id=row.parcel_id,
        data_kind=row.data_kind,
        metric_code=row.metric_code,
        value=round(float(row.value), 4),
        unit=row.unit,
        observed_at=_ensure_utc(row.observed_at),
        ingested_at=_ensure_utc(row.ingested_at),
        source_tag=row.source_tag,
        scenario_name=row.scenario_name,
        quality_flag=row.quality_flag,
    )


def _generate_hardware_secret() -> tuple[str, str, str]:
    raw_secret = f"lgd_{secrets.token_urlsafe(24)}"
    return raw_secret, hash_opaque_token(raw_secret), raw_secret[:12]


def _resolve_parcel_and_proximity(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None,
    lon: float,
    lat: float,
) -> bool:
    if parcel_id is None:
        return True
    parcel = db.get(Parcel, parcel_id)
    if parcel is None or parcel.archived_at is not None or parcel.farm_id != farm_id:
        raise AppError(status_code=404, code="not_found", message="Parcel not found.")
    within_boundary, within_50m = _check_device_parcel_proximity(
        db,
        parcel=parcel,
        lon=lon,
        lat=lat,
    )
    if not within_50m:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Device coordinates must lie within 50 m of the assigned parcel boundary.",
            details={
                "reason": "device_point_outside_parcel",
                "max_distance_m": DEVICE_PROXIMITY_METERS,
            },
        )
    return within_boundary


def list_farm_devices(
    db: Session,
    *,
    farm: Farm,
    limit: int = 25,
    offset: int = 0,
    parcel_id: uuid.UUID | None = None,
    is_virtual: bool | None = None,
) -> DeviceListResponse:
    """List non-archived devices scoped to a farm."""
    filters: list[Any] = [Device.farm_id == farm.id, Device.archived_at.is_(None)]
    if parcel_id is not None:
        filters.append(Device.parcel_id == parcel_id)
    if is_virtual is not None:
        filters.append(Device.is_virtual.is_(is_virtual))

    total = int(db.execute(select(func.count(Device.id)).where(*filters)).scalar_one() or 0)
    rows = (
        db.execute(
            select(Device)
            .where(*filters)
            .order_by(Device.created_at.desc(), Device.device_code.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return DeviceListResponse(
        items=[_serialize_device(d) for d in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_device(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateDeviceRequest,
    request_id: str,
    ip_address: str | None,
) -> DeviceCreatedResponse:
    """Register a physical hardware device or virtual simulator node."""
    code = payload.device_code.strip()
    name = payload.name.strip()
    if not _DEVICE_CODE_RE.match(code):
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="device_code must start with alphanumeric and contain 2-64 [A-Za-z0-9._-] chars.",
            details={"field": "device_code"},
        )
    if not name:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Device name cannot be blank.",
            details={"field": "name"},
        )

    existing = db.execute(
        select(Device).where(
            Device.farm_id == farm.id,
            Device.device_code == code,
            Device.archived_at.is_(None),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message=f"Active device with code {code!r} already exists on this farm.",
        )

    within_boundary = _resolve_parcel_and_proximity(
        db,
        farm_id=farm.id,
        parcel_id=payload.parcel_id,
        lon=payload.longitude,
        lat=payload.latitude,
    )

    raw_secret: str | None = None
    cred_hash: str | None = None
    cred_prefix: str | None = None
    if not payload.is_virtual:
        raw_secret, cred_hash, cred_prefix = _generate_hardware_secret()

    device = Device(
        farm_id=farm.id,
        parcel_id=payload.parcel_id,
        device_code=code,
        name=name,
        device_type=payload.device_type,
        location=WKTElement(f"POINT({payload.longitude} {payload.latitude})", srid=4326),
        within_parcel_boundary=within_boundary,
        is_virtual=payload.is_virtual,
        status=DeviceStatus.ACTIVE,
        credential_hash=cred_hash,
        credential_prefix=cred_prefix,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=actor.id,
    )
    db.add(device)
    db.flush()

    record_audit_event(
        db,
        action="device.create",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=farm.id,
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "device_code": device.device_code,
            "is_virtual": device.is_virtual,
            "parcel_id": str(device.parcel_id) if device.parcel_id else None,
        },
    )
    db.commit()
    db.refresh(device)

    return DeviceCreatedResponse(device=_serialize_device(device), ingest_secret=raw_secret)


def update_device(
    db: Session,
    *,
    device: Device,
    actor: User,
    payload: UpdateDeviceRequest,
    request_id: str,
    ip_address: str | None,
) -> DeviceItem:
    """Update device name, parcel link, coordinates, status, or notes."""
    fields_set = payload.model_fields_set
    pt = parse_point_element(device.location)
    lon = payload.longitude if payload.longitude is not None else (pt.lon if pt else 0.0)
    lat = payload.latitude if payload.latitude is not None else (pt.lat if pt else 0.0)
    target_parcel_id = (
        payload.parcel_id if "parcel_id" in fields_set else device.parcel_id
    )

    if "name" in fields_set and payload.name is not None:
        cleaned = payload.name.strip()
        if not cleaned:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Device name cannot be blank.",
                details={"field": "name"},
            )
        device.name = cleaned

    if (
        "parcel_id" in fields_set
        or "longitude" in fields_set
        or "latitude" in fields_set
    ):
        within_boundary = _resolve_parcel_and_proximity(
            db,
            farm_id=device.farm_id,
            parcel_id=target_parcel_id,
            lon=lon,
            lat=lat,
        )
        device.parcel_id = target_parcel_id
        device.location = WKTElement(f"POINT({lon} {lat})", srid=4326)  # type: ignore[assignment]
        device.within_parcel_boundary = within_boundary

    if "status" in fields_set and payload.status is not None:
        device.status = DeviceStatus(payload.status)

    if "notes" in fields_set:
        device.notes = payload.notes.strip() if payload.notes else None

    record_audit_event(
        db,
        action="device.update",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=device.farm_id,
        request_id=request_id,
        ip_address=ip_address,
        detail={"updated_fields": sorted(fields_set)},
    )
    db.commit()
    db.refresh(device)
    return _serialize_device(device)


def archive_device(
    db: Session,
    *,
    device: Device,
    actor: User,
    request_id: str,
    ip_address: str | None,
) -> ArchiveDeviceResponse:
    """Soft-archive a device so its code can be reused later while keeping history."""
    now = datetime.now(UTC)
    device.archived_at = now
    device.status = DeviceStatus.ARCHIVED

    record_audit_event(
        db,
        action="device.archive",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=device.farm_id,
        request_id=request_id,
        ip_address=ip_address,
        detail={"device_code": device.device_code},
    )
    db.commit()
    return ArchiveDeviceResponse(id=device.id, farm_id=device.farm_id, archived_at=now)


def rotate_device_credential(
    db: Session,
    *,
    device: Device,
    actor: User,
    request_id: str,
    ip_address: str | None,
) -> RotateCredentialResponse:
    """Rotate hardware ingest secret; rejected for virtual simulator devices."""
    if device.is_virtual:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Virtual simulator devices do not carry hardware ingest credentials.",
            details={"reason": "virtual_device_no_credential"},
        )

    raw_secret, cred_hash, cred_prefix = _generate_hardware_secret()
    device.credential_hash = cred_hash
    device.credential_prefix = cred_prefix

    record_audit_event(
        db,
        action="device.rotate_credential",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=device.farm_id,
        request_id=request_id,
        ip_address=ip_address,
        detail={"credential_prefix": cred_prefix},
    )
    db.commit()
    db.refresh(device)
    return RotateCredentialResponse(device=_serialize_device(device), ingest_secret=raw_secret)


def authenticate_hardware_device(
    db: Session,
    *,
    device_code: str | None,
    device_secret: str | None,
) -> Device:
    """Authenticate an edge hardware or MQTT consumer via X-Device-Code + X-Device-Secret."""
    cleaned_code = (device_code or "").strip()
    cleaned_secret = (device_secret or "").strip()
    candidate_hash = hash_opaque_token(cleaned_secret)

    if not cleaned_code or not cleaned_secret:
        hmac.compare_digest(_DUMMY_CREDENTIAL_HASH, candidate_hash)
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Invalid device credentials.",
        )

    candidates = (
        db.execute(
            select(Device).where(
                Device.device_code == cleaned_code,
                Device.archived_at.is_(None),
            )
        )
        .scalars()
        .all()
    )

    matched_device: Device | None = None
    if not candidates:
        hmac.compare_digest(_DUMMY_CREDENTIAL_HASH, candidate_hash)
    else:
        for dev in candidates:
            stored_hash = dev.credential_hash or _DUMMY_CREDENTIAL_HASH
            is_match = hmac.compare_digest(stored_hash, candidate_hash)
            if is_match and dev.credential_hash is not None and matched_device is None:
                matched_device = dev

    if matched_device is None:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Invalid device credentials.",
        )

    farm = db.get(Farm, matched_device.farm_id)
    if (
        matched_device.is_virtual
        or matched_device.archived_at is not None
        or matched_device.status != DeviceStatus.ACTIVE
        or farm is None
        or farm.archived_at is not None
    ):
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Device is not eligible for hardware telemetry ingestion.",
        )

    return matched_device


def _build_reading_provenance(
    *,
    data_kind: SensorDataKind,
    source_identifier: str,
    observed_at: datetime | ObservedTimeRange,
    retrieved_at: datetime,
    scenario_name: str | None = None,
) -> ProvenanceEnvelope:
    if data_kind == SensorDataKind.SIMULATED:
        return ProvenanceEnvelope(
            data_kind=DataKind.SIMULATED,
            epistemic_badge=EpistemicBadge.SYNTHETIC,
            source_name="LoamGrid Deterministic Virtual Telemetry Simulator",
            source_identifier=source_identifier,
            source_citation="LoamGrid Internal Telemetry Simulator (synthetic demonstration stream).",
            retrieved_at=retrieved_at,
            observed_at=observed_at,
            method_name="Deterministic physical scenario generator (drought, rain, irrigation)",
            method_version=VIRTUAL_SIM_METHOD_VERSION,
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric=None,
                value=None,
                unit=None,
                valid_pixel_fraction=None,
                missing_days=None,
                notes=(
                    f"Synthetic {scenario_name} profile"
                    if scenario_name
                    else "Synthetic deterministic telemetry stream."
                ),
            ),
            assumptions=[
                "Generated deterministically for demonstration and stream testing.",
                "Strictly isolated from observed physical hardware readings.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "SYNTHETIC DATA FOR DEMONSTRATION AND TESTING ONLY. "
                "Do not use simulated readings for irrigation or operational field decisions."
            ),
        )

    return ProvenanceEnvelope(
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        source_name="Field Telemetry Sensor / Manual Gauge Log",
        source_identifier=source_identifier,
        source_citation="Farm-recorded physical sensor or manual gauge observation.",
        retrieved_at=retrieved_at,
        observed_at=observed_at,
        method_name="Validated SI telemetry ingestion pipeline",
        method_version=TELEMETRY_INGEST_METHOD_VERSION,
        spatial_resolution_m=None,
        resampling_method=None,
        uncertainty=UncertaintySpec(
            metric="sensor_bounds_check",
            value=None,
            unit=None,
            valid_pixel_fraction=None,
            missing_days=None,
            notes="Validated against physical bounds, canonical SI units, and 50 m parcel proximity.",
        ),
        assumptions=[
            "Physical or manually logged reading stored strictly separate from synthetic simulator streams.",
        ],
        missing_inputs=[],
        advisory_boundary_note=(
            "Field sensor observations reflect point placement conditions; verify probe calibration "
            "and soil contact before scheduling farm operations."
        ),
    )


def _upsert_validated_readings(
    db: Session,
    *,
    device: Device,
    validated_rows: list[ValidatedReading],
    source_tag: str,
    ingested_at: datetime,
) -> list[SensorReading]:
    """Perform idempotent upsert on uq_sensor_readings_dedupe for PostgreSQL and SQLite."""
    deduped: dict[tuple[SensorDataKind, SensorMetricCode, datetime], ValidatedReading] = {}
    for row in validated_rows:
        key = (row.data_kind, row.metric_code, row.observed_at_utc)
        deduped[key] = row

    ordered = list(deduped.values())
    if not ordered:
        return []

    if _db_is_postgresql(db):
        values = [
            {
                "device_id": device.id,
                "farm_id": device.farm_id,
                "parcel_id": device.parcel_id,
                "data_kind": row.data_kind,
                "metric_code": row.metric_code,
                "value": row.value,
                "unit": row.unit,
                "observed_at": row.observed_at_utc,
                "ingested_at": ingested_at,
                "source_tag": source_tag,
                "scenario_name": row.scenario_name,
                "quality_flag": "ok",
                "metadata_json": row.metadata_json,
            }
            for row in ordered
        ]
        stmt = pg_insert(SensorReading).values(values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_sensor_readings_dedupe",
            set_={
                "farm_id": stmt.excluded.farm_id,
                "parcel_id": stmt.excluded.parcel_id,
                "value": stmt.excluded.value,
                "unit": stmt.excluded.unit,
                "ingested_at": stmt.excluded.ingested_at,
                "source_tag": stmt.excluded.source_tag,
                "scenario_name": stmt.excluded.scenario_name,
                "quality_flag": stmt.excluded.quality_flag,
                "metadata_json": stmt.excluded.metadata_json,
                "updated_at": ingested_at,
            },
        )
        db.execute(stmt)
        db.flush()

        # Fetch persisted rows cleanly ordered by observed_at ASC.
        obs_times = [r.observed_at_utc for r in ordered]
        data_kind = ordered[0].data_kind
        persisted = (
            db.execute(
                select(SensorReading)
                .where(
                    SensorReading.device_id == device.id,
                    SensorReading.data_kind == data_kind,
                    SensorReading.observed_at.in_(obs_times),
                )
                .order_by(SensorReading.observed_at.asc(), SensorReading.metric_code.asc())
            )
            .scalars()
            .all()
        )
        return list(persisted)

    # SQLite fallback for deterministic unit tests
    persisted_sqlite: list[SensorReading] = []
    for row in ordered:
        existing = db.execute(
            select(SensorReading).where(
                SensorReading.device_id == device.id,
                SensorReading.data_kind == row.data_kind,
                SensorReading.metric_code == row.metric_code,
                SensorReading.observed_at == row.observed_at_utc,
            )
        ).scalar_one_or_none()
        if existing is None:
            existing = SensorReading(
                device_id=device.id,
                farm_id=device.farm_id,
                parcel_id=device.parcel_id,
                data_kind=row.data_kind,
                metric_code=row.metric_code,
                value=row.value,
                unit=row.unit,
                observed_at=row.observed_at_utc,
                ingested_at=ingested_at,
                source_tag=source_tag,
                scenario_name=row.scenario_name,
                quality_flag="ok",
                metadata_json=row.metadata_json,
            )
            db.add(existing)
        else:
            existing.parcel_id = device.parcel_id
            existing.value = row.value
            existing.unit = row.unit
            existing.ingested_at = ingested_at
            existing.source_tag = source_tag
            existing.scenario_name = row.scenario_name
            existing.quality_flag = "ok"
            existing.metadata_json = row.metadata_json
        persisted_sqlite.append(existing)
    db.flush()
    return persisted_sqlite


class TelemetryIngestionService:
    """Shared MQTT-ready telemetry ingestion funnel for manual, hardware, and virtual streams."""

    @staticmethod
    def ingest_batch(
        db: Session,
        *,
        device: Device,
        readings: list[RawTelemetryPoint] | list[ReadingInputItem],
        source_tag: str,
        expected_data_kind: SensorDataKind,
        max_batch_size: int = MAX_BATCH_SIZE,
        now_utc: datetime | None = None,
        commit: bool = True,
    ) -> tuple[list[SensorReadingItem], dict[str, Any]]:
        """Validate, deduplicate, upsert, and build a WebSocket broadcast payload."""
        if device.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Device not found.")
        farm = db.get(Farm, device.farm_id)
        if farm is None or farm.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Farm not found.")
        if device.status != DeviceStatus.ACTIVE:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Inactive devices cannot ingest telemetry readings.",
                details={"reason": "device_inactive"},
            )

        if expected_data_kind == SensorDataKind.OBSERVED and device.is_virtual:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Virtual simulator nodes cannot ingest observed physical readings.",
                details={"reason": "virtual_device_cannot_ingest_observed"},
            )
        if expected_data_kind == SensorDataKind.SIMULATED and not device.is_virtual:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Physical hardware devices cannot run synthetic simulations.",
                details={"reason": "non_virtual_device_cannot_simulate"},
            )

        now = _ensure_utc(now_utc or datetime.now(UTC))
        try:
            validate_batch_limits(len(readings), max_batch_size=max_batch_size)
        except TelemetryValidationError as exc:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=exc.message,
                details={"reason": exc.error_code, "field": exc.field, **exc.details},
            ) from exc

        validated: list[ValidatedReading] = []
        for item in readings:
            try:
                scenario = getattr(item, "scenario_name", None)
                meta = getattr(item, "metadata_json", None)
                validated.append(
                    validate_reading_input(
                        metric_code=item.metric_code,
                        value=item.value,
                        unit=item.unit,
                        observed_at=item.observed_at,
                        now_utc=now,
                        data_kind=expected_data_kind,
                        scenario_name=scenario,
                        metadata_json=meta,
                    )
                )
            except TelemetryValidationError as exc:
                raise AppError(
                    status_code=422,
                    code="invalid_input",
                    message=exc.message,
                    details={"reason": exc.error_code, "field": exc.field, **exc.details},
                ) from exc

        persisted = _upsert_validated_readings(
            db,
            device=device,
            validated_rows=validated,
            source_tag=source_tag,
            ingested_at=now,
        )

        max_obs = max(r.observed_at_utc for r in validated)
        if device.last_seen_at is None or _ensure_utc(device.last_seen_at) < max_obs:
            device.last_seen_at = max_obs

        if commit:
            db.commit()

        serialized = [_serialize_reading(r) for r in persisted]
        badge = (
            EpistemicBadge.SYNTHETIC
            if expected_data_kind == SensorDataKind.SIMULATED
            else EpistemicBadge.MEASURED
        )
        primary_reading = serialized[-1].model_dump(mode="json") if serialized else None
        event_payload: dict[str, Any] = {
            "type": "sensor.reading",
            "topic": f"farm:{device.farm_id}",
            "farm_id": str(device.farm_id),
            "device_id": str(device.id),
            "parcel_id": str(device.parcel_id) if device.parcel_id else None,
            "data_kind": expected_data_kind.value,
            "epistemic_badge": badge.value,
            "scenario_name": validated[0].scenario_name if validated else None,
            "reading": primary_reading,
            "readings": [r.model_dump(mode="json") for r in serialized],
        }
        return serialized, event_payload


def log_manual_readings(
    db: Session,
    *,
    device: Device,
    actor: User,
    readings: list[ReadingInputItem],
    request_id: str,
    ip_address: str | None,
) -> tuple[IngestReadingsResponse, dict[str, Any]]:
    """Log manual observed field readings for a physical device."""
    items, event_payload = TelemetryIngestionService.ingest_batch(
        db,
        device=device,
        readings=readings,
        source_tag="manual_entry",
        expected_data_kind=SensorDataKind.OBSERVED,
        commit=False,
    )
    record_audit_event(
        db,
        action="device.manual_readings",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=device.farm_id,
        request_id=request_id,
        ip_address=ip_address,
        detail={"ingested_count": len(items)},
    )
    db.commit()

    now = datetime.now(UTC)
    obs_times = [r.observed_at for r in items]
    obs_range: datetime | ObservedTimeRange = (
        ObservedTimeRange(start=min(obs_times), end=max(obs_times))
        if len(obs_times) > 1
        else (obs_times[0] if obs_times else now)
    )
    response = IngestReadingsResponse(
        data=IngestReadingsData(
            device_id=device.id,
            ingested_count=len(items),
            readings=items,
        ),
        provenance=_build_reading_provenance(
            data_kind=SensorDataKind.OBSERVED,
            source_identifier=f"device:{device.device_code}",
            observed_at=obs_range,
            retrieved_at=now,
        ),
    )
    return response, event_payload


def ingest_hardware_readings(
    db: Session,
    *,
    device: Device,
    readings: list[ReadingInputItem],
    source_tag: str = "device_ingest_http",
) -> tuple[IngestReadingsResponse, dict[str, Any]]:
    """Ingest observed readings from an authenticated physical sensor or MQTT bridge."""
    items, event_payload = TelemetryIngestionService.ingest_batch(
        db,
        device=device,
        readings=readings,
        source_tag=source_tag,
        expected_data_kind=SensorDataKind.OBSERVED,
        commit=True,
    )
    now = datetime.now(UTC)
    obs_times = [r.observed_at for r in items]
    obs_range: datetime | ObservedTimeRange = (
        ObservedTimeRange(start=min(obs_times), end=max(obs_times))
        if len(obs_times) > 1
        else (obs_times[0] if obs_times else now)
    )
    response = IngestReadingsResponse(
        data=IngestReadingsData(
            device_id=device.id,
            ingested_count=len(items),
            readings=items,
        ),
        provenance=_build_reading_provenance(
            data_kind=SensorDataKind.OBSERVED,
            source_identifier=f"device:{device.device_code}",
            observed_at=obs_range,
            retrieved_at=now,
        ),
    )
    return response, event_payload


def run_virtual_simulation(
    db: Session,
    *,
    device: Device,
    actor: User,
    payload: SimulateDeviceRequest,
    request_id: str,
    ip_address: str | None,
) -> tuple[SimulateDeviceResponse, dict[str, Any]]:
    """Generate deterministic virtual scenario readings and persist strictly as SIMULATED."""
    if not device.is_virtual:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Simulation can only run on virtual_node (is_virtual=true) devices.",
            details={"reason": "non_virtual_device_cannot_simulate"},
        )
    if device.archived_at is not None:
        raise AppError(status_code=404, code="not_found", message="Device not found.")
    if device.status != DeviceStatus.ACTIVE:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Inactive virtual devices cannot generate simulated telemetry.",
            details={"reason": "device_inactive"},
        )

    now = datetime.now(UTC)
    sim_points = generate_virtual_scenario(
        scenario=payload.scenario,
        end_time_utc=now,
        steps=payload.steps,
        interval_minutes=payload.interval_minutes,
    )

    if payload.clear_previous_simulated:
        db.execute(
            delete(SensorReading).where(
                SensorReading.device_id == device.id,
                SensorReading.data_kind == SensorDataKind.SIMULATED,
            )
        )

    raw_points = [
        RawTelemetryPoint(
            metric_code=pt.metric_code,
            value=pt.value,
            unit=pt.unit,
            observed_at=pt.observed_at,
            scenario_name=pt.scenario_name,
            metadata_json={"scenario": payload.scenario, "virtual": True},
        )
        for pt in sim_points
    ]

    all_items: list[SensorReadingItem] = []
    for offset in range(0, len(raw_points), MAX_BATCH_SIZE):
        chunk = raw_points[offset : offset + MAX_BATCH_SIZE]
        chunk_items, _ = TelemetryIngestionService.ingest_batch(
            db,
            device=device,
            readings=chunk,
            source_tag="virtual_simulator",
            expected_data_kind=SensorDataKind.SIMULATED,
            now_utc=now + timedelta(minutes=1),
            commit=False,
        )
        all_items.extend(chunk_items)

    record_audit_event(
        db,
        action="device.simulate",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=device.farm_id,
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "scenario": payload.scenario,
            "steps": payload.steps,
            "interval_minutes": payload.interval_minutes,
            "generated_count": len(all_items),
        },
    )
    db.commit()

    all_items.sort(key=lambda r: (r.observed_at, r.metric_code.value))
    moisture_items = [
        r for r in all_items if r.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT
    ]
    primary_item = (moisture_items[-1] if moisture_items else all_items[-1]) if all_items else None
    ws_event: dict[str, Any] = {
        "type": "sensor.reading",
        "topic": f"farm:{device.farm_id}",
        "farm_id": str(device.farm_id),
        "device_id": str(device.id),
        "parcel_id": str(device.parcel_id) if device.parcel_id else None,
        "data_kind": SensorDataKind.SIMULATED.value,
        "epistemic_badge": EpistemicBadge.SYNTHETIC.value,
        "scenario_name": payload.scenario,
        "reading": primary_item.model_dump(mode="json") if primary_item else None,
        "readings": [r.model_dump(mode="json") for r in all_items],
    }

    obs_times = [r.observed_at for r in all_items]
    obs_range: datetime | ObservedTimeRange = (
        ObservedTimeRange(start=min(obs_times), end=max(obs_times))
        if len(obs_times) > 1
        else (obs_times[0] if obs_times else now)
    )
    response = SimulateDeviceResponse(
        data=SimulateDeviceData(
            device_id=device.id,
            scenario=payload.scenario,
            generated_count=len(all_items),
            steps=payload.steps,
            interval_minutes=payload.interval_minutes,
            readings=all_items,
        ),
        provenance=_build_reading_provenance(
            data_kind=SensorDataKind.SIMULATED,
            source_identifier=f"virtual:{device.device_code}:{payload.scenario}",
            observed_at=obs_range,
            retrieved_at=now,
            scenario_name=payload.scenario,
        ),
    )
    return response, ws_event


def _query_parcel_series(
    db: Session,
    *,
    parcel_id: uuid.UUID,
    data_kind: SensorDataKind,
    metric_code: SensorMetricCode | None,
    cutoff: datetime,
) -> list[SensorReadingItem]:
    filters: list[Any] = [
        SensorReading.parcel_id == parcel_id,
        SensorReading.data_kind == data_kind,
        SensorReading.observed_at >= cutoff,
    ]
    if metric_code is not None:
        filters.append(SensorReading.metric_code == metric_code)

    rows = (
        db.execute(
            select(SensorReading)
            .where(*filters)
            .order_by(SensorReading.observed_at.asc(), SensorReading.metric_code.asc())
            .limit(1000)
        )
        .scalars()
        .all()
    )
    return [_serialize_reading(r) for r in rows]


def get_parcel_sensors(
    db: Session,
    *,
    parcel: Parcel,
    metric_code: SensorMetricCode | None = None,
    hours: int = 72,
) -> ParcelSensorsResponse:
    """Return parcel devices and strictly separated observed (MEASURED) vs simulated (SYNTHETIC) series."""
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=hours)

    devices = (
        db.execute(
            select(Device)
            .where(
                Device.farm_id == parcel.farm_id,
                Device.parcel_id == parcel.id,
                Device.archived_at.is_(None),
            )
            .order_by(Device.is_virtual.asc(), Device.created_at.asc())
        )
        .scalars()
        .all()
    )

    observed_items = _query_parcel_series(
        db,
        parcel_id=parcel.id,
        data_kind=SensorDataKind.OBSERVED,
        metric_code=metric_code,
        cutoff=cutoff,
    )
    simulated_items = _query_parcel_series(
        db,
        parcel_id=parcel.id,
        data_kind=SensorDataKind.SIMULATED,
        metric_code=metric_code,
        cutoff=cutoff,
    )

    obs_times = [r.observed_at for r in observed_items]
    obs_window: datetime | ObservedTimeRange = (
        ObservedTimeRange(start=min(obs_times), end=max(obs_times))
        if len(obs_times) > 1
        else (obs_times[0] if obs_times else now)
    )
    sim_times = [r.observed_at for r in simulated_items]
    sim_window: datetime | ObservedTimeRange = (
        ObservedTimeRange(start=min(sim_times), end=max(sim_times))
        if len(sim_times) > 1
        else (sim_times[0] if sim_times else now)
    )
    sim_scenario = next((r.scenario_name for r in reversed(simulated_items) if r.scenario_name), None)

    return ParcelSensorsResponse(
        parcel_id=parcel.id,
        farm_id=parcel.farm_id,
        hours=hours,
        metric_code=metric_code,
        devices=[_serialize_device(d) for d in devices],
        observed_series=ObservedSeriesBlock(
            data=TelemetrySeriesData(
                parcel_id=parcel.id,
                metric_code=metric_code,
                hours=hours,
                readings=observed_items,
            ),
            provenance=_build_reading_provenance(
                data_kind=SensorDataKind.OBSERVED,
                source_identifier=f"parcel:{parcel.parcel_code}:observed",
                observed_at=obs_window,
                retrieved_at=now,
            ),
        ),
        simulated_series=SimulatedSeriesBlock(
            data=TelemetrySeriesData(
                parcel_id=parcel.id,
                metric_code=metric_code,
                hours=hours,
                readings=simulated_items,
            ),
            provenance=_build_reading_provenance(
                data_kind=SensorDataKind.SIMULATED,
                source_identifier=f"parcel:{parcel.parcel_code}:simulated",
                observed_at=sim_window,
                retrieved_at=now,
                scenario_name=sim_scenario,
            ),
        ),
    )
