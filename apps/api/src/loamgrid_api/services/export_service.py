# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.errors import AppError
from loamgrid_api.schemas.exports import (
    CreateResearchExportRequest,
    DeleteResearchExportResponse,
    ResearchExportDownloadResponse,
    ResearchExportFilters,
    ResearchExportListResponse,
    ResearchExportResponse,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter, sanitize_download_filename
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.exports import ExportStatus, ResearchExport
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.parcels import Parcel

logger = logging.getLogger(__name__)


def _canonical_dedupe_key(
    *,
    farm_id: uuid.UUID,
    format_val: str,
    domains: list[str],
    parcel_ids: list[uuid.UUID],
    start_date: date | None,
    end_date: date | None,
    include_farm_features: bool,
    include_simulated_telemetry: bool,
) -> str:
    canonical_payload = {
        "farm_id": str(farm_id),
        "format": format_val,
        "domains": sorted(domains),
        "parcel_ids": sorted(str(pid) for pid in parcel_ids),
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "include_farm_features": include_farm_features,
        "include_simulated_telemetry": include_simulated_telemetry,
    }
    digest = hashlib.sha256(
        json.dumps(canonical_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:24]
    return f"export:{farm_id}:{digest}"


def _parse_filter_date(raw: object) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    s = str(raw).strip()
    return date.fromisoformat(s) if s else None


def _export_to_response(export_row: ResearchExport, job: Job | None) -> ResearchExportResponse:
    filters_raw = dict(export_row.filters_json or {})
    parcel_ids = [uuid.UUID(str(pid)) for pid in filters_raw.get("parcel_ids", [])]
    filters = ResearchExportFilters(
        parcel_ids=parcel_ids,
        start_date=_parse_filter_date(filters_raw.get("start_date")),
        end_date=_parse_filter_date(filters_raw.get("end_date")),
        include_farm_features=bool(filters_raw.get("include_farm_features", True)),
        include_simulated_telemetry=bool(filters_raw.get("include_simulated_telemetry", False)),
    )
    return ResearchExportResponse(
        id=export_row.id,
        farm_id=export_row.farm_id,
        requested_by_user_id=export_row.requested_by_user_id,
        job_id=export_row.job_id,
        job_status=job.status if job is not None else None,
        job_progress_pct=int(job.progress_pct) if job is not None else None,
        job_stage_label=job.stage_label if job is not None else None,
        format=export_row.format,
        status=export_row.status,
        title=export_row.title,
        domains=list(export_row.domains_json or []),
        filters=filters,
        filename=export_row.filename,
        mime_type=export_row.mime_type,
        byte_size=export_row.byte_size,
        sha256_checksum=export_row.sha256_checksum,
        row_counts={str(k): int(v) for k, v in (export_row.row_counts_json or {}).items()},
        provenance_summary=dict(export_row.provenance_summary_json or {}),
        error_code=export_row.error_code,
        error_message=export_row.error_message,
        expires_at=export_row.expires_at,
        completed_at=export_row.completed_at,
        created_at=export_row.created_at,
        updated_at=export_row.updated_at,
    )


def _resolve_validated_parcel_ids(
    db: Session,
    *,
    farm_id: uuid.UUID,
    requested_parcel_ids: list[uuid.UUID] | None,
    max_parcels: int,
) -> list[uuid.UUID]:
    if requested_parcel_ids:
        unique_ids = list(dict.fromkeys(requested_parcel_ids))
        if len(unique_ids) > max_parcels:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Exports are limited to at most {max_parcels} parcels per bundle.",
                details={"max_parcels": max_parcels, "requested": len(unique_ids)},
            )
        owned_active = set(
            db.execute(
                select(Parcel.id).where(
                    Parcel.id.in_(unique_ids),
                    Parcel.farm_id == farm_id,
                    Parcel.archived_at.is_(None),
                )
            )
            .scalars()
            .all()
        )
        missing_or_foreign = [pid for pid in unique_ids if pid not in owned_active]
        if missing_or_foreign:
            foreign_exists = (
                db.execute(
                    select(Parcel.id)
                    .where(Parcel.id.in_(missing_or_foreign), Parcel.farm_id != farm_id)
                    .limit(1)
                ).scalar_one_or_none()
                is not None
            )
            if foreign_exists:
                raise AppError(
                    status_code=403,
                    code="insufficient_scope",
                    message="One or more requested parcel_ids do not belong to this farm.",
                )
            raise AppError(
                status_code=404,
                code="not_found",
                message="One or more requested parcel_ids were not found or are archived.",
            )
        return unique_ids

    return list(
        db.execute(
            select(Parcel.id)
            .where(Parcel.farm_id == farm_id, Parcel.archived_at.is_(None))
            .order_by(Parcel.parcel_code.asc(), Parcel.created_at.asc())
            .limit(max_parcels)
        )
        .scalars()
        .all()
    )


def create_research_export(
    db: Session,
    *,
    actor: User,
    payload: CreateResearchExportRequest,
    settings: Settings,
    dispatcher: JobDispatcher,
    request_id: str,
    ip_address: str,
) -> ResearchExportResponse:
    """Validate BOLA scope, deduplicate active exports, and queue async bundle generation."""
    farm, _ = authorize_farm_access(db, actor.id, payload.farm_id, FarmPermission.EXPORT_CREATE)

    resolved_parcel_ids = _resolve_validated_parcel_ids(
        db,
        farm_id=farm.id,
        requested_parcel_ids=payload.parcel_ids,
        max_parcels=settings.EXPORT_MAX_PARCELS_PER_BUNDLE,
    )

    domains = [str(d) for d in payload.domains]
    dedupe_key = _canonical_dedupe_key(
        farm_id=farm.id,
        format_val=payload.format.value,
        domains=domains,
        parcel_ids=resolved_parcel_ids,
        start_date=payload.start_date,
        end_date=payload.end_date,
        include_farm_features=payload.include_farm_features,
        include_simulated_telemetry=payload.include_simulated_telemetry,
    )

    existing_job = db.execute(
        select(Job)
        .where(
            Job.dedupe_key == dedupe_key,
            Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
        )
        .limit(1)
    ).scalar_one_or_none()
    if existing_job is not None and existing_job.resource_id is not None:
        existing_export = db.get(ResearchExport, existing_job.resource_id)
        if existing_export is not None and existing_export.archived_at is None:
            return _export_to_response(existing_export, existing_job)

    title = payload.title or f"{farm.name} ({payload.format.value.upper()})"
    if len(title) > 140:
        title = title[:140]

    export_row = ResearchExport(
        farm_id=farm.id,
        requested_by_user_id=actor.id,
        format=payload.format,
        status=ExportStatus.QUEUED,
        title=title,
        domains_json=domains,
        filters_json={
            "parcel_ids": [str(pid) for pid in resolved_parcel_ids],
            "start_date": payload.start_date.isoformat() if payload.start_date else None,
            "end_date": payload.end_date.isoformat() if payload.end_date else None,
            "include_farm_features": payload.include_farm_features,
            "include_simulated_telemetry": payload.include_simulated_telemetry,
        },
    )
    db.add(export_row)
    db.flush()

    job, deduplicated = dispatcher.enqueue_unique(
        db,
        job_type="export.research_bundle",
        dedupe_key=dedupe_key,
        farm_id=farm.id,
        resource_type="research_export",
        resource_id=export_row.id,
        triggered_by_user_id=actor.id,
        stage_label="queued",
        progress_pct=0,
        payload={"export_id": str(export_row.id)},
    )
    if deduplicated and job.resource_id != export_row.id and job.resource_id is not None:
        db.delete(export_row)
        existing_export = db.get(ResearchExport, job.resource_id)
        if existing_export is not None and existing_export.archived_at is None:
            db.commit()
            return _export_to_response(existing_export, job)

    export_row.job_id = job.id
    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="research_export.create",
        resource_type="research_export",
        resource_id=str(export_row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "format": payload.format.value,
            "domains": domains,
            "parcel_count": len(resolved_parcel_ids),
            "include_simulated_telemetry": payload.include_simulated_telemetry,
        },
    )
    db.commit()
    dispatcher.dispatch_pending([job])
    db.refresh(export_row)
    db.refresh(job)
    return _export_to_response(export_row, job)


def list_farm_exports(
    db: Session,
    *,
    farm_id: uuid.UUID,
    limit: int,
    offset: int,
) -> ResearchExportListResponse:
    """List paginated non-archived research exports for a farm newest-first."""
    base_filter = (
        ResearchExport.farm_id == farm_id,
        ResearchExport.archived_at.is_(None),
    )
    total = int(
        db.execute(select(func.count(ResearchExport.id)).where(*base_filter)).scalar_one() or 0
    )
    rows = list(
        db.execute(
            select(ResearchExport)
            .where(*base_filter)
            .order_by(ResearchExport.created_at.desc(), ResearchExport.id.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    job_ids = [row.job_id for row in rows if row.job_id is not None]
    jobs_by_id = (
        {
            j.id: j
            for j in db.execute(select(Job).where(Job.id.in_(job_ids))).scalars().all()
        }
        if job_ids
        else {}
    )
    return ResearchExportListResponse(
        items=[
            _export_to_response(row, jobs_by_id.get(row.job_id) if row.job_id else None)
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _load_authorized_export(
    db: Session,
    *,
    export_id: uuid.UUID,
    user_id: uuid.UUID,
    permission: FarmPermission,
) -> ResearchExport:
    export_row = db.get(ResearchExport, export_id)
    if export_row is None or export_row.archived_at is not None:
        raise AppError(status_code=404, code="not_found", message="Research export not found.")
    authorize_farm_access(db, user_id, export_row.farm_id, permission)
    return export_row


def get_research_export(
    db: Session,
    *,
    export_id: uuid.UUID,
    actor: User,
) -> ResearchExportResponse:
    """Fetch a single research export with BOLA farm verification."""
    export_row = _load_authorized_export(
        db,
        export_id=export_id,
        user_id=actor.id,
        permission=FarmPermission.FARM_READ,
    )
    job = db.get(Job, export_row.job_id) if export_row.job_id is not None else None
    return _export_to_response(export_row, job)


def get_research_export_download(
    db: Session,
    *,
    export_id: uuid.UUID,
    actor: User,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str,
) -> ResearchExportDownloadResponse:
    """Issue a short-lived presigned storage download URL for a completed export."""
    export_row = _load_authorized_export(
        db,
        export_id=export_id,
        user_id=actor.id,
        permission=FarmPermission.EXPORT_CREATE,
    )
    now = datetime.now(UTC)
    if export_row.status == ExportStatus.EXPIRED or (
        export_row.expires_at is not None and export_row.expires_at <= now
    ):
        raise AppError(
            status_code=410,
            code="export_expired",
            message="This research export has expired and is no longer available for download.",
        )

    if export_row.status in (ExportStatus.QUEUED, ExportStatus.RUNNING):
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Research export is still processing.",
            details={"status": export_row.status.value},
        )
    if export_row.status == ExportStatus.FAILED:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Research export failed and has no downloadable artifact.",
            details={"error_code": export_row.error_code},
        )
    if not export_row.object_key or not export_row.filename or not export_row.sha256_checksum:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Research export artifact metadata is incomplete.",
        )

    expires_in_seconds = 300
    safe_download_name = sanitize_download_filename(
        export_row.filename,
        fallback_key=export_row.object_key,
    )
    download_url = storage.presign_get(
        export_row.object_key,
        expires_in=expires_in_seconds,
        download_filename=safe_download_name,
    )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=export_row.farm_id,
        action="research_export.download",
        resource_type="research_export",
        resource_id=str(export_row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "filename": export_row.filename,
            "byte_size": export_row.byte_size,
            "sha256_checksum": export_row.sha256_checksum,
        },
    )
    db.commit()

    return ResearchExportDownloadResponse(
        export_id=export_row.id,
        filename=export_row.filename,
        mime_type=export_row.mime_type or "application/octet-stream",
        byte_size=int(export_row.byte_size or 0),
        sha256_checksum=export_row.sha256_checksum,
        download_url=download_url,
        expires_in_seconds=expires_in_seconds,
    )


def delete_research_export(
    db: Session,
    *,
    export_id: uuid.UUID,
    actor: User,
    storage: StorageAdapter,
    request_id: str,
    ip_address: str,
) -> DeleteResearchExportResponse:
    """Allow requester or farm admin to delete S3 artifact and soft-archive export."""
    export_row = _load_authorized_export(
        db,
        export_id=export_id,
        user_id=actor.id,
        permission=FarmPermission.FARM_READ,
    )
    if export_row.requested_by_user_id != actor.id:
        authorize_farm_access(db, actor.id, export_row.farm_id, FarmPermission.FARM_MANAGE)

    if export_row.object_key:
        try:
            storage.delete_object(export_row.object_key)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Best-effort S3 delete failed for export %s (%s)",
                export_row.id,
                type(exc).__name__,
            )

    now = datetime.now(UTC)
    export_row.object_key = None
    export_row.byte_size = 0
    export_row.archived_at = now
    if export_row.job_id is not None:
        linked_job = db.get(Job, export_row.job_id)
        if linked_job is not None and linked_job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
            linked_job.dedupe_key = None

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=export_row.farm_id,
        action="research_export.delete",
        resource_type="research_export",
        resource_id=str(export_row.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"title": export_row.title},
    )
    db.commit()
    return DeleteResearchExportResponse(
        id=export_row.id,
        farm_id=export_row.farm_id,
        status="deleted",
    )
