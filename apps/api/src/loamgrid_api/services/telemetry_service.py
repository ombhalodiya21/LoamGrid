# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hmac
import json
import math
import re
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from geoalchemy2 import WKTElement
from sqlalchemy import bindparam, case, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.rate_limit import allow_mqtt_log_write
from loamgrid_api.errors import AppError
from loamgrid_api.schemas.telemetry import (
    ArchiveDeviceResponse,
    CreateDeviceRequest,
    DeviceCreatedResponse,
    DeviceItem,
    DeviceListResponse,
    DeviceMqttConfigResponse,
    FarmMqttLogsResponse,
    IngestReadingsData,
    IngestReadingsResponse,
    MqttIngestLogItem,
    MqttIngestLogSummary24h,
    MqttWebhookResponse,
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
    UpdateDeviceMqttRequest,
    UpdateDeviceRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_api.services.geometry_service import decode_geometry_element
from loamgrid_api.services.ws_broker import _run_coro_from_sync
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.telemetry import (
    Device,
    DeviceStatus,
    MqttIngestLog,
    MqttIngestStatus,
    MqttPayloadProfile,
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
    MqttWebhookError,
    TelemetryValidationError,
    ValidatedReading,
    canonical_device_mqtt_topic,
    extract_mqtt_envelope,
    extract_probe_secrets_from_raw_body,
    generate_virtual_scenario,
    normalize_mqtt_payload,
    parse_canonical_mqtt_topic,
    redact_mqtt_error_detail,
    validate_batch_limits,
    validate_reading_input,
    verify_broker_webhook_auth,
)

if TYPE_CHECKING:
    from loamgrid_api.services.ws_broker import WebSocketBroker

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
        mqtt_enabled=bool(device.mqtt_enabled),
        mqtt_topic_prefix=device.mqtt_topic_prefix,
        mqtt_payload_profile=device.mqtt_payload_profile,
        min_ingest_interval_seconds=int(device.min_ingest_interval_seconds),
        last_mqtt_ingest_at=(
            _ensure_utc(device.last_mqtt_ingest_at) if device.last_mqtt_ingest_at else None
        ),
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
        expected_data_kind: SensorDataKind | str,
        max_batch_size: int = MAX_BATCH_SIZE,
        now_utc: datetime | None = None,
        commit: bool = True,
        broker: WebSocketBroker | None = None,
    ) -> tuple[list[SensorReadingItem], dict[str, Any]]:
        """Validate, deduplicate, upsert, and build a WebSocket broadcast payload."""
        resolved_expected_kind = (
            expected_data_kind
            if isinstance(expected_data_kind, SensorDataKind)
            else SensorDataKind(str(expected_data_kind))
        )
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

        if resolved_expected_kind == SensorDataKind.OBSERVED and device.is_virtual:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Virtual simulator nodes cannot ingest observed physical readings.",
                details={"reason": "virtual_device_cannot_ingest_observed"},
            )
        if resolved_expected_kind == SensorDataKind.SIMULATED and not device.is_virtual:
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
                        data_kind=resolved_expected_kind,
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
            if resolved_expected_kind == SensorDataKind.SIMULATED
            else EpistemicBadge.MEASURED
        )
        primary_reading = serialized[-1].model_dump(mode="json") if serialized else None
        event_payload: dict[str, Any] = {
            "type": "sensor.reading",
            "topic": f"farm:{device.farm_id}",
            "farm_id": str(device.farm_id),
            "device_id": str(device.id),
            "parcel_id": str(device.parcel_id) if device.parcel_id else None,
            "data_kind": resolved_expected_kind.value,
            "epistemic_badge": badge.value,
            "scenario_name": validated[0].scenario_name if validated else None,
            "reading": primary_reading,
            "readings": [r.model_dump(mode="json") for r in serialized],
        }
        if broker is not None:
            _run_coro_from_sync(
                lambda: broker.publish_reading_event(
                    farm_id=device.farm_id,
                    device_id=device.id,
                    parcel_id=device.parcel_id,
                    event_payload=event_payload,
                )
            )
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


def _collect_mqtt_secrets_to_scrub(
    *,
    raw_body: bytes,
    settings: Settings | None = None,
    extra_secrets: Iterable[str | None] = (),
) -> tuple[str, ...]:
    items: list[str] = []
    if settings is not None:
        if settings.MQTT_WEBHOOK_SECRET is not None:
            items.append(settings.MQTT_WEBHOOK_SECRET.get_secret_value())
        if settings.MQTT_HMAC_SECRET is not None:
            items.append(settings.MQTT_HMAC_SECRET.get_secret_value())
    for sec in extra_secrets:
        if sec and sec.strip():
            items.append(sec.strip())
    items.extend(extract_probe_secrets_from_raw_body(raw_body))
    return tuple(dict.fromkeys(items))


def _sanitize_mqtt_error_detail(
    detail: str | None,
    *,
    secrets_to_scrub: Iterable[str] = (),
) -> str | None:
    if not detail:
        return None
    scrubbed = redact_mqtt_error_detail(detail, secrets_to_scrub=secrets_to_scrub)
    return scrubbed or None


def _sanitize_mqtt_short_text(
    value: str | None,
    *,
    max_len: int,
    secrets_to_scrub: Iterable[str] = (),
) -> str | None:
    if not value:
        return None
    scrubbed = redact_mqtt_error_detail(value, secrets_to_scrub=secrets_to_scrub)
    return scrubbed[:max_len] or None


def _sample_payload_for_profile(profile: MqttPayloadProfile) -> dict[str, Any]:
    if profile == MqttPayloadProfile.FLAT_KV_JSON:
        return {
            "device_secret": "<YOUR_DEVICE_SECRET>",
            "soil_moisture_pct": 31.4,
            "soil_temp_c": 22.1,
            "battery_pct": 95,
        }
    if profile == MqttPayloadProfile.TTN_LORAWAN_UPLINK:
        return {
            "device_secret": "<YOUR_DEVICE_SECRET>",
            "uplink_message": {
                "received_at": "2026-12-31T09:00:00Z",
                "decoded_payload": {
                    "soil_moisture_pct": 31.4,
                    "soil_ec_ds_m": 1.25,
                },
            },
        }
    return {
        "device_secret": "<YOUR_DEVICE_SECRET>",
        "readings": [
            {
                "metric_code": "soil_moisture_pct",
                "value": 31.4,
                "unit": "%",
            }
        ],
    }


def _record_mqtt_ingest_log(
    db: Session,
    *,
    farm_id: uuid.UUID | None,
    device_id: uuid.UUID | None,
    broker_source: str,
    mqtt_topic: str | None,
    mqtt_client_id: str | None,
    device_code_claimed: str | None,
    status: MqttIngestStatus,
    readings_received: int,
    readings_ingested: int,
    error_code: str | None,
    error_detail: str | None,
    payload_bytes: int,
    received_at: datetime,
    secrets_to_scrub: Iterable[str] = (),
) -> None:
    log_entry = MqttIngestLog(
        farm_id=farm_id,
        device_id=device_id,
        broker_source=(broker_source or "emqx_serverless")[:32],
        mqtt_topic=_sanitize_mqtt_short_text(
            mqtt_topic, max_len=240, secrets_to_scrub=secrets_to_scrub
        ),
        mqtt_client_id=_sanitize_mqtt_short_text(
            mqtt_client_id, max_len=128, secrets_to_scrub=secrets_to_scrub
        ),
        device_code_claimed=_sanitize_mqtt_short_text(
            device_code_claimed, max_len=64, secrets_to_scrub=secrets_to_scrub
        ),
        status=status,
        readings_received=max(0, readings_received),
        readings_ingested=max(0, readings_ingested),
        error_code=error_code[:64] if error_code else None,
        error_detail=_sanitize_mqtt_error_detail(
            error_detail, secrets_to_scrub=secrets_to_scrub
        ),
        payload_bytes=max(0, payload_bytes),
        received_at=received_at,
    )
    db.add(log_entry)


def _best_effort_envelope_hints(
    raw_body: bytes,
    *,
    header_topic: str | None,
    header_broker_source: str | None = None,
) -> tuple[str | None, str | None, str]:
    clean_header_broker = (
        header_broker_source.strip()[:32]
        if header_broker_source
        and re.match(r"^[A-Za-z0-9._-]{1,32}$", header_broker_source.strip())
        else None
    )
    try:
        decoded = json.loads(raw_body.decode("utf-8"))
        if not isinstance(decoded, dict):
            return (
                header_topic[:240] if header_topic else None,
                None,
                clean_header_broker or "emqx_serverless",
            )
    except Exception:  # noqa: BLE001
        return (
            header_topic[:240] if header_topic else None,
            None,
            clean_header_broker or "emqx_serverless",
        )

    raw_topic = decoded.get("topic") or header_topic
    topic = str(raw_topic).strip()[:240] if raw_topic else None
    raw_cid = decoded.get("clientid") or decoded.get("client_id")
    client_id = str(raw_cid).strip()[:128] if raw_cid else None
    raw_broker = clean_header_broker or decoded.get("broker_source")
    broker = (
        str(raw_broker).strip()[:32]
        if raw_broker and re.match(r"^[A-Za-z0-9._-]{1,32}$", str(raw_broker).strip())
        else "emqx_serverless"
    )
    return topic, client_id, broker


def update_device_mqtt_config(
    db: Session,
    *,
    device: Device,
    actor: User,
    payload: UpdateDeviceMqttRequest,
    request_id: str,
    ip_address: str | None,
) -> DeviceItem:
    """Update MQTT hardware gateway configuration for a physical device."""
    if device.is_virtual:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Virtual simulator devices are strictly forbidden from using the MQTT hardware gateway.",
            details={"reason": "virtual_device_cannot_use_mqtt"},
        )

    device.mqtt_enabled = payload.mqtt_enabled
    device.mqtt_payload_profile = payload.mqtt_payload_profile
    device.min_ingest_interval_seconds = payload.min_ingest_interval_seconds
    if payload.mqtt_enabled:
        device.mqtt_topic_prefix = canonical_device_mqtt_topic(device.farm_id, device.device_code)

    record_audit_event(
        db,
        action="device.mqtt_config_update",
        resource_type="device",
        resource_id=str(device.id),
        actor_user_id=actor.id,
        farm_id=device.farm_id,
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "mqtt_enabled": device.mqtt_enabled,
            "mqtt_payload_profile": device.mqtt_payload_profile.value,
            "min_ingest_interval_seconds": device.min_ingest_interval_seconds,
        },
    )
    db.commit()
    db.refresh(device)
    return _serialize_device(device)


def get_device_mqtt_config(
    *,
    device: Device,
    webhook_url_hint: str,
) -> DeviceMqttConfigResponse:
    """Return copyable MQTT connection instructions without exposing raw secrets."""
    if device.is_virtual:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Virtual simulator devices are strictly forbidden from using the MQTT hardware gateway.",
            details={"reason": "virtual_device_cannot_use_mqtt"},
        )

    canonical_topic = canonical_device_mqtt_topic(device.farm_id, device.device_code)
    sample_payload = _sample_payload_for_profile(device.mqtt_payload_profile)
    compact_sample = json.dumps(sample_payload, separators=(",", ":"))
    mosquitto_cmd = (
        f"mosquitto_pub -h localhost -p 1883 -t \"{canonical_topic}\" -m '{compact_sample}'"
    )
    return DeviceMqttConfigResponse(
        device_id=device.id,
        farm_id=device.farm_id,
        device_code=device.device_code,
        mqtt_enabled=bool(device.mqtt_enabled),
        mqtt_payload_profile=device.mqtt_payload_profile,
        min_ingest_interval_seconds=int(device.min_ingest_interval_seconds),
        last_mqtt_ingest_at=(
            _ensure_utc(device.last_mqtt_ingest_at) if device.last_mqtt_ingest_at else None
        ),
        canonical_topic=canonical_topic,
        webhook_url_hint=webhook_url_hint,
        credential_prefix=device.credential_prefix,
        emqx_rule_sql=f'SELECT timestamp, clientid, topic, payload FROM "{canonical_topic}"',
        sample_payload_json=sample_payload,
        mosquitto_pub_example=mosquitto_cmd,
    )


def list_farm_mqtt_logs(
    db: Session,
    *,
    farm: Farm,
    settings: Settings,
    limit: int = 25,
    offset: int = 0,
    device_id: uuid.UUID | None = None,
    status_filter: MqttIngestStatus | None = None,
) -> FarmMqttLogsResponse:
    """List bounded 7-day MQTT ingest logs and 24-hour status counters for a farm."""
    now = datetime.now(UTC)
    retention_days = settings.MQTT_LOG_RETENTION_DAYS
    retention_cutoff = now - timedelta(days=retention_days)
    window_24h = now - timedelta(hours=24)

    filters: list[Any] = [
        MqttIngestLog.farm_id == farm.id,
        MqttIngestLog.received_at >= retention_cutoff,
    ]
    if device_id is not None:
        filters.append(MqttIngestLog.device_id == device_id)
    if status_filter is not None:
        filters.append(MqttIngestLog.status == status_filter)

    total = int(db.execute(select(func.count(MqttIngestLog.id)).where(*filters)).scalar_one() or 0)
    rows = (
        db.execute(
            select(MqttIngestLog)
            .where(*filters)
            .order_by(MqttIngestLog.received_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )

    summary_filters: list[Any] = [
        MqttIngestLog.farm_id == farm.id,
        MqttIngestLog.received_at >= window_24h,
    ]
    if device_id is not None:
        summary_filters.append(MqttIngestLog.device_id == device_id)

    summary_row = db.execute(
        select(
            func.coalesce(
                func.sum(
                    case((MqttIngestLog.status == MqttIngestStatus.ACCEPTED, 1), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (MqttIngestLog.status == MqttIngestStatus.REJECTED_INTERVAL, 1),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            MqttIngestLog.status.in_(
                                (
                                    MqttIngestStatus.REJECTED_AUTH,
                                    MqttIngestStatus.REJECTED_VIRTUAL,
                                    MqttIngestStatus.REJECTED_VALIDATION,
                                    MqttIngestStatus.REJECTED_RATE_LIMIT,
                                )
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        ).where(*summary_filters)
    ).one()

    items = [
        MqttIngestLogItem(
            id=row.id,
            farm_id=row.farm_id,
            device_id=row.device_id,
            broker_source=row.broker_source,
            mqtt_topic=row.mqtt_topic,
            mqtt_client_id=row.mqtt_client_id,
            device_code_claimed=row.device_code_claimed,
            status=row.status,
            readings_received=row.readings_received,
            readings_ingested=row.readings_ingested,
            error_code=row.error_code,
            error_detail=row.error_detail,
            payload_bytes=row.payload_bytes,
            received_at=_ensure_utc(row.received_at),
        )
        for row in rows
    ]

    return FarmMqttLogsResponse(
        farm_id=farm.id,
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        summary_24h=MqttIngestLogSummary24h(
            accepted_24h=int(summary_row[0] or 0),
            throttled_24h=int(summary_row[1] or 0),
            rejected_24h=int(summary_row[2] or 0),
            retention_days=retention_days,
        ),
    )


def record_mqtt_rate_limit_rejection(
    db: Session,
    *,
    raw_body: bytes,
    header_topic: str | None,
    error_detail: str,
    header_broker_source: str | None = None,
    client_ip: str | None = None,
    settings: Settings | None = None,
) -> None:
    """Persist bounded, sanitized rejected_rate_limit log entry when MQTT webhook exceeds rate cap."""
    if not allow_mqtt_log_write(
        scope="mqtt_ratelimit_log",
        client_ip=client_ip,
        limit=5,
        window_seconds=60,
    ):
        return
    now = datetime.now(UTC)
    secrets_to_scrub = _collect_mqtt_secrets_to_scrub(raw_body=raw_body, settings=settings)
    topic, client_id, broker_source = _best_effort_envelope_hints(
        raw_body,
        header_topic=header_topic,
        header_broker_source=header_broker_source,
    )
    farm_id: uuid.UUID | None = None
    device_code: str | None = None
    if topic:
        try:
            parsed = parse_canonical_mqtt_topic(topic)
            if db.get(Farm, parsed.farm_id) is not None:
                farm_id = parsed.farm_id
            device_code = parsed.device_code
        except MqttWebhookError:
            pass
    _record_mqtt_ingest_log(
        db,
        farm_id=farm_id,
        device_id=None,
        broker_source=broker_source,
        mqtt_topic=topic,
        mqtt_client_id=client_id,
        device_code_claimed=device_code,
        status=MqttIngestStatus.REJECTED_RATE_LIMIT,
        readings_received=0,
        readings_ingested=0,
        error_code="rate_limited",
        error_detail=error_detail,
        payload_bytes=len(raw_body),
        received_at=now,
        secrets_to_scrub=secrets_to_scrub,
    )
    db.commit()


def process_mqtt_webhook(
    db: Session,
    *,
    raw_body: bytes,
    settings: Settings,
    header_webhook_secret: str | None = None,
    header_signature: str | None = None,
    header_timestamp: str | None = None,
    header_broker_source: str | None = None,
    header_mqtt_topic: str | None = None,
    header_device_secret: str | None = None,
    client_ip: str | None = None,
    now_utc: datetime | None = None,
) -> tuple[MqttWebhookResponse, dict[str, Any] | None]:
    """Authenticate, normalize, row-lock throttle, and ingest an MQTT hardware webhook call."""
    now = _ensure_utc(now_utc or datetime.now(UTC))
    payload_bytes = len(raw_body)
    secrets_to_scrub = _collect_mqtt_secrets_to_scrub(
        raw_body=raw_body,
        settings=settings,
        extra_secrets=(header_webhook_secret, header_signature, header_device_secret),
    )
    hint_topic, hint_client_id, hint_broker = _best_effort_envelope_hints(
        raw_body,
        header_topic=header_mqtt_topic,
        header_broker_source=header_broker_source,
    )

    # 1. Broker webhook auth (fail-closed if unconfigured; constant-time HMAC or static secret)
    try:
        verify_broker_webhook_auth(
            raw_body=raw_body,
            webhook_secret=settings.MQTT_WEBHOOK_SECRET,
            hmac_secret=settings.MQTT_HMAC_SECRET,
            header_webhook_secret=header_webhook_secret,
            header_signature=header_signature,
            header_timestamp=header_timestamp,
            replay_window_seconds=settings.MQTT_WEBHOOK_REPLAY_WINDOW_SECONDS,
            now_utc=now,
        )
    except MqttWebhookError as exc:
        if exc.status_code == 503:
            raise AppError(
                status_code=503,
                code="service_unavailable",
                message=exc.message,
                details={"reason": exc.error_code},
            ) from exc

        if allow_mqtt_log_write(
            scope="mqtt_unauth_log",
            client_ip=client_ip,
            limit=10,
            window_seconds=60,
        ):
            hint_farm_id: uuid.UUID | None = None
            hint_code: str | None = None
            if hint_topic:
                try:
                    parsed_hint = parse_canonical_mqtt_topic(hint_topic)
                    if db.get(Farm, parsed_hint.farm_id) is not None:
                        hint_farm_id = parsed_hint.farm_id
                    hint_code = parsed_hint.device_code
                except MqttWebhookError:
                    pass
            _record_mqtt_ingest_log(
                db,
                farm_id=hint_farm_id,
                device_id=None,
                broker_source=hint_broker,
                mqtt_topic=hint_topic,
                mqtt_client_id=hint_client_id,
                device_code_claimed=hint_code,
                status=MqttIngestStatus.REJECTED_AUTH,
                readings_received=0,
                readings_ingested=0,
                error_code=exc.error_code,
                error_detail=exc.message,
                payload_bytes=payload_bytes,
                received_at=now,
                secrets_to_scrub=secrets_to_scrub,
            )
            db.commit()
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message=redact_mqtt_error_detail(exc.message, secrets_to_scrub=secrets_to_scrub),
            details={"reason": exc.error_code},
        ) from exc

    # 2. Envelope decode + canonical topic validation
    try:
        envelope = extract_mqtt_envelope(
            raw_body,
            header_topic=header_mqtt_topic,
            header_broker_source=header_broker_source,
            now_utc=now,
        )
        parsed_topic = parse_canonical_mqtt_topic(envelope.topic)
    except MqttWebhookError as exc:
        _record_mqtt_ingest_log(
            db,
            farm_id=None,
            device_id=None,
            broker_source=hint_broker,
            mqtt_topic=hint_topic,
            mqtt_client_id=hint_client_id,
            device_code_claimed=None,
            status=MqttIngestStatus.REJECTED_VALIDATION,
            readings_received=0,
            readings_ingested=0,
            error_code=exc.error_code,
            error_detail=exc.message,
            payload_bytes=payload_bytes,
            received_at=now,
            secrets_to_scrub=secrets_to_scrub,
        )
        db.commit()
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=redact_mqtt_error_detail(exc.message, secrets_to_scrub=secrets_to_scrub),
            details={"reason": exc.error_code, **exc.details},
        ) from exc

    # 3. Resolve farm + device and perform constant-time device secret check
    farm = db.get(Farm, parsed_topic.farm_id)
    logged_farm_id = farm.id if farm is not None else None
    device = db.execute(
        select(Device).where(
            Device.farm_id == parsed_topic.farm_id,
            Device.device_code == parsed_topic.device_code,
            Device.archived_at.is_(None),
        )
    ).scalar_one_or_none()

    submitted_secret = (envelope.device_secret or header_device_secret or "").strip()
    if submitted_secret:
        secrets_to_scrub = tuple(dict.fromkeys([*secrets_to_scrub, submitted_secret]))
    candidate_hash = hash_opaque_token(submitted_secret)
    stored_hash = (
        device.credential_hash
        if (device is not None and device.credential_hash is not None)
        else _DUMMY_CREDENTIAL_HASH
    )
    secret_matches = hmac.compare_digest(stored_hash, candidate_hash)

    # Virtual devices are strictly forbidden from MQTT gateway even before auth errors
    if device is not None and device.is_virtual:
        _record_mqtt_ingest_log(
            db,
            farm_id=logged_farm_id,
            device_id=device.id,
            broker_source=envelope.broker_source,
            mqtt_topic=parsed_topic.raw_topic,
            mqtt_client_id=envelope.client_id,
            device_code_claimed=parsed_topic.device_code,
            status=MqttIngestStatus.REJECTED_VIRTUAL,
            readings_received=0,
            readings_ingested=0,
            error_code="virtual_device_forbidden",
            error_detail="Virtual simulator nodes cannot ingest via MQTT gateway.",
            payload_bytes=payload_bytes,
            received_at=now,
            secrets_to_scrub=secrets_to_scrub,
        )
        db.commit()
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Virtual simulator devices cannot ingest via the MQTT hardware gateway.",
            details={"reason": "virtual_device_forbidden"},
        )

    if settings.MQTT_REQUIRE_DEVICE_SECRET:
        if (
            not submitted_secret
            or device is None
            or device.credential_hash is None
            or not secret_matches
        ):
            if allow_mqtt_log_write(
                scope="mqtt_unauth_log",
                client_ip=client_ip,
                limit=10,
                window_seconds=60,
            ):
                _record_mqtt_ingest_log(
                    db,
                    farm_id=logged_farm_id,
                    device_id=device.id if device is not None else None,
                    broker_source=envelope.broker_source,
                    mqtt_topic=parsed_topic.raw_topic,
                    mqtt_client_id=envelope.client_id,
                    device_code_claimed=parsed_topic.device_code,
                    status=MqttIngestStatus.REJECTED_AUTH,
                    readings_received=0,
                    readings_ingested=0,
                    error_code="invalid_device_secret",
                    error_detail="Device secret verification failed.",
                    payload_bytes=payload_bytes,
                    received_at=now,
                    secrets_to_scrub=secrets_to_scrub,
                )
                db.commit()
            raise AppError(
                status_code=401,
                code="unauthenticated",
                message="Invalid device credentials.",
                details={"reason": "invalid_device_secret"},
            )
    elif device is None:
        if allow_mqtt_log_write(
            scope="mqtt_unauth_log",
            client_ip=client_ip,
            limit=10,
            window_seconds=60,
        ):
            _record_mqtt_ingest_log(
                db,
                farm_id=logged_farm_id,
                device_id=None,
                broker_source=envelope.broker_source,
                mqtt_topic=parsed_topic.raw_topic,
                mqtt_client_id=envelope.client_id,
                device_code_claimed=parsed_topic.device_code,
                status=MqttIngestStatus.REJECTED_AUTH,
                readings_received=0,
                readings_ingested=0,
                error_code="device_not_found",
                error_detail="No active hardware device matched the MQTT topic.",
                payload_bytes=payload_bytes,
                received_at=now,
                secrets_to_scrub=secrets_to_scrub,
            )
            db.commit()
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Invalid device credentials.",
            details={"reason": "device_not_found"},
        )

    assert device is not None
    # 3b. Acquire row-level lock (SELECT ... FOR UPDATE) BEFORE evaluating cadence or ingesting
    locked_device = db.execute(
        select(Device)
        .where(Device.id == device.id, Device.archived_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if locked_device is None:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Invalid device credentials.",
            details={"reason": "device_not_found"},
        )
    device = locked_device

    if (
        not device.mqtt_enabled
        or device.status != DeviceStatus.ACTIVE
        or device.archived_at is not None
        or farm is None
        or farm.archived_at is not None
    ):
        _record_mqtt_ingest_log(
            db,
            farm_id=logged_farm_id,
            device_id=device.id,
            broker_source=envelope.broker_source,
            mqtt_topic=parsed_topic.raw_topic,
            mqtt_client_id=envelope.client_id,
            device_code_claimed=device.device_code,
            status=MqttIngestStatus.REJECTED_AUTH,
            readings_received=0,
            readings_ingested=0,
            error_code="device_mqtt_disabled",
            error_detail="Device MQTT ingestion is disabled or inactive.",
            payload_bytes=payload_bytes,
            received_at=now,
            secrets_to_scrub=secrets_to_scrub,
        )
        db.commit()
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Device is not enabled for MQTT ingestion.",
            details={"reason": "device_mqtt_disabled"},
        )

    # 4. Render sleep & cadence guard (returns HTTP 200 to prevent EMQX retry storms)
    if device.last_mqtt_ingest_at is not None:
        elapsed = (now - _ensure_utc(device.last_mqtt_ingest_at)).total_seconds()
        if elapsed < float(device.min_ingest_interval_seconds):
            next_allowed = max(1, math.ceil(float(device.min_ingest_interval_seconds) - elapsed))
            _record_mqtt_ingest_log(
                db,
                farm_id=device.farm_id,
                device_id=device.id,
                broker_source=envelope.broker_source,
                mqtt_topic=parsed_topic.raw_topic,
                mqtt_client_id=envelope.client_id,
                device_code_claimed=device.device_code,
                status=MqttIngestStatus.REJECTED_INTERVAL,
                readings_received=0,
                readings_ingested=0,
                error_code="min_interval_throttled",
                error_detail=(
                    f"Throttled under min_ingest_interval_seconds="
                    f"{device.min_ingest_interval_seconds}s."
                ),
                payload_bytes=payload_bytes,
                received_at=now,
                secrets_to_scrub=secrets_to_scrub,
            )
            db.commit()
            return (
                MqttWebhookResponse(
                    status="throttled_interval",
                    device_id=device.id,
                    ingested_count=0,
                    next_allowed_in_seconds=next_allowed,
                ),
                None,
            )

    # 5. Normalize payload profile and route strictly through TelemetryIngestionService
    readings_received = 0
    try:
        normalized = normalize_mqtt_payload(
            envelope.payload,
            profile=device.mqtt_payload_profile,
            default_observed_at=envelope.envelope_timestamp,
            now_utc=now,
        )
        readings_received = len(normalized)
        raw_points = [
            RawTelemetryPoint(
                metric_code=item.metric_code,
                value=item.value,
                unit=item.unit,
                observed_at=item.observed_at,
                scenario_name=None,
                metadata_json=item.metadata_json,
            )
            for item in normalized
        ]
        items, ws_event = TelemetryIngestionService.ingest_batch(
            db,
            device=device,
            readings=raw_points,
            source_tag="mqtt_webhook",
            expected_data_kind="observed",
            now_utc=now,
            commit=False,
        )
    except MqttWebhookError as exc:
        db.rollback()
        safe_msg = redact_mqtt_error_detail(exc.message, secrets_to_scrub=secrets_to_scrub)
        _record_mqtt_ingest_log(
            db,
            farm_id=device.farm_id,
            device_id=device.id,
            broker_source=envelope.broker_source,
            mqtt_topic=parsed_topic.raw_topic,
            mqtt_client_id=envelope.client_id,
            device_code_claimed=device.device_code,
            status=MqttIngestStatus.REJECTED_VALIDATION,
            readings_received=readings_received,
            readings_ingested=0,
            error_code=exc.error_code,
            error_detail=safe_msg,
            payload_bytes=payload_bytes,
            received_at=now,
            secrets_to_scrub=secrets_to_scrub,
        )
        db.commit()
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=safe_msg,
            details={"reason": exc.error_code, **exc.details},
        ) from exc
    except AppError as exc:
        db.rollback()
        err_reason = str(exc.details.get("reason") or exc.code)
        safe_msg = redact_mqtt_error_detail(exc.message, secrets_to_scrub=secrets_to_scrub)
        _record_mqtt_ingest_log(
            db,
            farm_id=device.farm_id,
            device_id=device.id,
            broker_source=envelope.broker_source,
            mqtt_topic=parsed_topic.raw_topic,
            mqtt_client_id=envelope.client_id,
            device_code_claimed=device.device_code,
            status=MqttIngestStatus.REJECTED_VALIDATION,
            readings_received=readings_received,
            readings_ingested=0,
            error_code=err_reason,
            error_detail=safe_msg,
            payload_bytes=payload_bytes,
            received_at=now,
            secrets_to_scrub=secrets_to_scrub,
        )
        db.commit()
        raise AppError(
            status_code=exc.status_code,
            code=exc.code,
            message=safe_msg,
            details=exc.details,
            headers=exc.headers,
        ) from exc

    device.last_mqtt_ingest_at = now
    _record_mqtt_ingest_log(
        db,
        farm_id=device.farm_id,
        device_id=device.id,
        broker_source=envelope.broker_source,
        mqtt_topic=parsed_topic.raw_topic,
        mqtt_client_id=envelope.client_id,
        device_code_claimed=device.device_code,
        status=MqttIngestStatus.ACCEPTED,
        readings_received=readings_received,
        readings_ingested=len(items),
        error_code=None,
        error_detail=None,
        payload_bytes=payload_bytes,
        received_at=now,
        secrets_to_scrub=secrets_to_scrub,
    )
    db.commit()
    return (
        MqttWebhookResponse(
            status="accepted",
            device_id=device.id,
            ingested_count=len(items),
            next_allowed_in_seconds=0,
        ),
        ws_event,
    )
