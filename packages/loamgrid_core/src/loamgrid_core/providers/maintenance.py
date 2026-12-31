# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.orm import Session

from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.models.exports import ExportStatus, ResearchExport
from loamgrid_core.models.infra import ProviderCache, ProviderRateWindow
from loamgrid_core.models.satellite import RasterAsset
from loamgrid_core.models.scouting import Attachment, AttachmentStatus
from loamgrid_core.models.telemetry import MqttIngestLog, SensorDataKind, SensorReading
from loamgrid_core.models.vra import VraPrescription, VraPrescriptionStatus
from loamgrid_core.models.weather import WeatherGranularity, WeatherRecord


@dataclass(frozen=True, slots=True)
class ProviderMaintenanceResult:
    """Summary counts returned by prune_expired_provider_records."""

    cache_rows_deleted: int
    rate_windows_deleted: int
    hourly_weather_rows_deleted: int = 0


@dataclass(frozen=True, slots=True)
class OrphanSweepResult:
    """Summary counts returned by sweep_orphaned_satellite_objects."""

    prefix: str
    scanned_objects: int
    referenced_objects: int
    orphan_candidates: int
    deleted_objects: int
    deleted_keys: list[str] = field(default_factory=list)
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class ResearchExportPruneResult:
    """Summary counts returned by prune_expired_research_exports."""

    expired_count: int
    deleted_objects: int


@dataclass(frozen=True, slots=True)
class VraExportPruneResult:
    """Summary counts returned by prune_expired_vra_exports."""

    expired_count: int
    deleted_objects: int


@dataclass(frozen=True, slots=True)
class AttachmentStagingSweepResult:
    """Summary counts returned by sweep_abandoned_attachment_staging."""

    prefix: str
    expired_pending_rows: int
    scanned_objects: int
    deleted_objects: int
    deleted_keys: list[str] = field(default_factory=list)
    dry_run: bool = False


def prune_expired_provider_records(
    db: Session,
    *,
    stale_grace_days: int = 14,
    rate_window_retention_hours: int = 24,
    hourly_weather_retention_days: int = 7,
    now: datetime | None = None,
    commit: bool = True,
) -> ProviderMaintenanceResult:
    """Delete expired provider_cache, old provider_rate_windows, and >7d hourly weather_records."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cache_cutoff = resolved_now - timedelta(days=max(0, stale_grace_days))
    rate_cutoff = resolved_now - timedelta(hours=max(0, rate_window_retention_hours))
    hourly_cutoff = resolved_now - timedelta(days=max(0, hourly_weather_retention_days))

    cache_res = cast(
        CursorResult[Any],
        db.execute(delete(ProviderCache).where(ProviderCache.expires_at <= cache_cutoff)),
    )
    rate_res = cast(
        CursorResult[Any],
        db.execute(
            delete(ProviderRateWindow).where(ProviderRateWindow.window_start <= rate_cutoff)
        ),
    )
    hourly_res = cast(
        CursorResult[Any],
        db.execute(
            delete(WeatherRecord).where(
                WeatherRecord.granularity == WeatherGranularity.HOURLY,
                WeatherRecord.observed_at < hourly_cutoff,
            )
        ),
    )

    if commit:
        db.commit()
    else:
        db.flush()

    return ProviderMaintenanceResult(
        cache_rows_deleted=int(cache_res.rowcount or 0),
        rate_windows_deleted=int(rate_res.rowcount or 0),
        hourly_weather_rows_deleted=int(hourly_res.rowcount or 0),
    )


def sweep_orphaned_satellite_objects(
    db: Session,
    storage: StorageAdapter,
    *,
    prefix: str = "satellite/",
    min_age_hours: int = 24,
    dry_run: bool = False,
    now: datetime | None = None,
) -> OrphanSweepResult:
    """Delete unreferenced S3 raster blobs under prefix older than min_age_hours."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cutoff = resolved_now - timedelta(hours=max(0, min_age_hours))
    stored_objects = storage.list_objects(prefix=prefix)
    referenced_keys = set(
        db.execute(
            select(RasterAsset.object_key).where(RasterAsset.object_key.like(f"{prefix}%"))
        )
        .scalars()
        .all()
    )

    orphan_keys: list[str] = []
    for obj in stored_objects:
        if obj.key in referenced_keys:
            continue
        obj_dt = (
            obj.last_modified.replace(tzinfo=UTC)
            if obj.last_modified.tzinfo is None
            else obj.last_modified.astimezone(UTC)
        )
        if obj_dt <= cutoff:
            orphan_keys.append(obj.key)

    deleted_keys: list[str] = []
    if not dry_run:
        for key in orphan_keys:
            storage.delete_object(key)
            deleted_keys.append(key)

    return OrphanSweepResult(
        prefix=prefix,
        scanned_objects=len(stored_objects),
        referenced_objects=len(referenced_keys),
        orphan_candidates=len(orphan_keys),
        deleted_objects=len(deleted_keys),
        deleted_keys=deleted_keys,
        dry_run=dry_run,
    )


def prune_old_simulated_readings(
    db: Session,
    *,
    retention_days: int = 30,
    now: datetime | None = None,
    commit: bool = True,
) -> int:
    """Delete only simulated sensor_readings older than retention_days (never observed rows)."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cutoff = resolved_now - timedelta(days=max(0, retention_days))
    res = cast(
        CursorResult[Any],
        db.execute(
            delete(SensorReading).where(
                SensorReading.data_kind == SensorDataKind.SIMULATED,
                SensorReading.observed_at < cutoff,
            )
        ),
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return int(res.rowcount or 0)


def prune_expired_research_exports(
    db: Session,
    storage: StorageAdapter,
    *,
    now: datetime | None = None,
    commit: bool = True,
) -> ResearchExportPruneResult:
    """Delete S3 artifacts for expired succeeded research_exports and mark rows expired."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    rows = list(
        db.execute(
            select(ResearchExport).where(
                ResearchExport.status == ExportStatus.SUCCEEDED,
                ResearchExport.expires_at.is_not(None),
                ResearchExport.expires_at < resolved_now,
            )
        )
        .scalars()
        .all()
    )

    deleted_objects = 0
    for row in rows:
        if row.object_key:
            try:
                storage.delete_object(row.object_key)
                deleted_objects += 1
            except Exception:  # noqa: BLE001
                pass
        row.status = ExportStatus.EXPIRED
        row.object_key = None
        row.byte_size = 0

    if commit:
        db.commit()
    else:
        db.flush()

    return ResearchExportPruneResult(
        expired_count=len(rows),
        deleted_objects=deleted_objects,
    )


def sweep_orphaned_export_objects(
    db: Session,
    storage: StorageAdapter,
    *,
    prefix: str = "exports/",
    min_age_hours: int = 24,
    dry_run: bool = False,
    now: datetime | None = None,
) -> OrphanSweepResult:
    """Delete unreferenced S3 research export blobs under prefix older than min_age_hours."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cutoff = resolved_now - timedelta(hours=max(0, min_age_hours))
    stored_objects = storage.list_objects(prefix=prefix)
    referenced_keys = set(
        db.execute(
            select(ResearchExport.object_key).where(
                ResearchExport.object_key.is_not(None),
                ResearchExport.object_key.like(f"{prefix}%"),
                ResearchExport.archived_at.is_(None),
                ResearchExport.status != ExportStatus.EXPIRED,
            )
        )
        .scalars()
        .all()
    )

    orphan_keys: list[str] = []
    for obj in stored_objects:
        if obj.key in referenced_keys:
            continue
        obj_dt = (
            obj.last_modified.replace(tzinfo=UTC)
            if obj.last_modified.tzinfo is None
            else obj.last_modified.astimezone(UTC)
        )
        if obj_dt <= cutoff:
            orphan_keys.append(obj.key)

    deleted_keys: list[str] = []
    if not dry_run:
        for key in orphan_keys:
            storage.delete_object(key)
            deleted_keys.append(key)

    return OrphanSweepResult(
        prefix=prefix,
        scanned_objects=len(stored_objects),
        referenced_objects=len(referenced_keys),
        orphan_candidates=len(orphan_keys),
        deleted_objects=len(deleted_keys),
        deleted_keys=deleted_keys,
        dry_run=dry_run,
    )


def sweep_abandoned_attachment_staging(
    db: Session,
    storage: StorageAdapter,
    *,
    max_age_hours: int = 24,
    prefix: str = "staging/attachments/",
    dry_run: bool = False,
    now: datetime | None = None,
    commit: bool = True,
) -> AttachmentStagingSweepResult:
    """Expire stale pending_upload attachment rows and delete abandoned staging/ S3 blobs."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cutoff = resolved_now - timedelta(hours=max(0, max_age_hours))

    stale_rows = list(
        db.execute(
            select(Attachment).where(
                Attachment.status == AttachmentStatus.PENDING_UPLOAD,
                Attachment.created_at <= cutoff,
            )
        )
        .scalars()
        .all()
    )

    deleted_keys: list[str] = []
    deleted_set: set[str] = set()
    expired_count = 0

    for row in stale_rows:
        staging_key = row.staging_object_key
        if not dry_run:
            if staging_key:
                try:
                    storage.delete_object(staging_key)
                    deleted_keys.append(staging_key)
                    deleted_set.add(staging_key)
                except Exception:  # noqa: BLE001
                    pass
            row.status = AttachmentStatus.REJECTED
            row.rejection_reason = "upload_expired"
            row.staging_object_key = None
        expired_count += 1

    if not dry_run:
        if commit:
            db.commit()
        else:
            db.flush()

    active_staging_keys = set(
        db.execute(
            select(Attachment.staging_object_key).where(
                Attachment.staging_object_key.is_not(None),
                Attachment.archived_at.is_(None),
                Attachment.status.in_(
                    (AttachmentStatus.PENDING_UPLOAD, AttachmentStatus.PROCESSING_EXIF)
                ),
            )
        )
        .scalars()
        .all()
    )

    stored_objects = storage.list_objects(prefix=prefix)
    for obj in stored_objects:
        if obj.key in active_staging_keys or obj.key in deleted_set:
            continue
        obj_dt = (
            obj.last_modified.replace(tzinfo=UTC)
            if obj.last_modified.tzinfo is None
            else obj.last_modified.astimezone(UTC)
        )
        if obj_dt <= cutoff and not dry_run:
            try:
                storage.delete_object(obj.key)
                deleted_keys.append(obj.key)
                deleted_set.add(obj.key)
            except Exception:  # noqa: BLE001
                pass

    return AttachmentStagingSweepResult(
        prefix=prefix,
        expired_pending_rows=expired_count,
        scanned_objects=len(stored_objects),
        deleted_objects=len(deleted_keys),
        deleted_keys=deleted_keys,
        dry_run=dry_run,
    )


def prune_expired_vra_exports(
    db: Session,
    storage: StorageAdapter,
    *,
    now: datetime | None = None,
    commit: bool = True,
) -> VraExportPruneResult:
    """Delete S3 artifacts for expired ready VRA prescriptions and mark rows expired."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    rows = list(
        db.execute(
            select(VraPrescription).where(
                VraPrescription.status == VraPrescriptionStatus.READY,
                VraPrescription.expires_at.is_not(None),
                VraPrescription.expires_at < resolved_now,
            )
        )
        .scalars()
        .all()
    )

    deleted_objects = 0
    for row in rows:
        for key in (row.shapefile_object_key, row.isoxml_object_key):
            if key:
                try:
                    storage.delete_object(key)
                    deleted_objects += 1
                except Exception:  # noqa: BLE001
                    pass
        row.status = VraPrescriptionStatus.EXPIRED
        row.shapefile_object_key = None
        row.isoxml_object_key = None
        row.shapefile_byte_size = 0
        row.isoxml_byte_size = 0

    if commit:
        db.commit()
    else:
        db.flush()

    return VraExportPruneResult(
        expired_count=len(rows),
        deleted_objects=deleted_objects,
    )


def sweep_orphaned_vra_objects(
    db: Session,
    storage: StorageAdapter,
    *,
    prefix: str = "vra/",
    min_age_hours: int = 24,
    dry_run: bool = False,
    now: datetime | None = None,
) -> OrphanSweepResult:
    """Delete unreferenced S3 VRA prescription blobs under prefix older than min_age_hours."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cutoff = resolved_now - timedelta(hours=max(0, min_age_hours))
    stored_objects = storage.list_objects(prefix=prefix)

    active_rows = db.execute(
        select(
            VraPrescription.shapefile_object_key,
            VraPrescription.isoxml_object_key,
        ).where(
            VraPrescription.archived_at.is_(None),
            VraPrescription.status != VraPrescriptionStatus.EXPIRED,
        )
    ).all()
    referenced_keys: set[str] = set()
    for shp_key, iso_key in active_rows:
        if shp_key and shp_key.startswith(prefix):
            referenced_keys.add(shp_key)
        if iso_key and iso_key.startswith(prefix):
            referenced_keys.add(iso_key)

    orphan_keys: list[str] = []
    for obj in stored_objects:
        if obj.key in referenced_keys:
            continue
        obj_dt = (
            obj.last_modified.replace(tzinfo=UTC)
            if obj.last_modified.tzinfo is None
            else obj.last_modified.astimezone(UTC)
        )
        if obj_dt <= cutoff:
            orphan_keys.append(obj.key)

    deleted_keys: list[str] = []
    if not dry_run:
        for key in orphan_keys:
            storage.delete_object(key)
            deleted_keys.append(key)

    return OrphanSweepResult(
        prefix=prefix,
        scanned_objects=len(stored_objects),
        referenced_objects=len(referenced_keys),
        orphan_candidates=len(orphan_keys),
        deleted_objects=len(deleted_keys),
        deleted_keys=deleted_keys,
        dry_run=dry_run,
    )


def prune_old_mqtt_ingest_logs(
    db: Session,
    *,
    retention_days: int = 7,
    now: datetime | None = None,
    commit: bool = True,
) -> int:
    """Delete bounded mqtt_ingest_logs rows older than retention_days (default 7 days)."""
    resolved_now = now or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    cutoff = resolved_now - timedelta(days=max(0, retention_days))
    res = cast(
        CursorResult[Any],
        db.execute(
            delete(MqttIngestLog).where(MqttIngestLog.received_at < cutoff)
        ),
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return int(res.rowcount or 0)
