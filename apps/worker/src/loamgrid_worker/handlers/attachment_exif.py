# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from loamgrid_core.models.exports import ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmQuota
from loamgrid_core.models.infra import Job
from loamgrid_core.models.satellite import RasterAsset
from loamgrid_core.models.scouting import Attachment, AttachmentStatus, FieldEvent
from loamgrid_worker.raster.exif_sanitizer import ExifSanitizationError, sanitize_image_bytes

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

logger = logging.getLogger(__name__)


def _best_effort_delete(context: WorkerContext, key: str | None) -> None:
    if not key:
        return
    try:
        context.storage_adapter.delete_object(key)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Best-effort S3 delete failed for %s (%s)",
            key,
            type(exc).__name__,
        )


def _reject_attachment(
    session: Session,
    *,
    attachment_id: uuid.UUID,
    reason: str,
) -> None:
    row = session.get(Attachment, attachment_id)
    if row is not None and row.archived_at is None:
        row.status = AttachmentStatus.REJECTED
        row.rejection_reason = reason[:240]
        row.staging_object_key = None
        row.exif_stripped = False
        session.commit()


def _sum_farm_storage_bytes_excluding_attachment(
    session: Session,
    *,
    farm_id: uuid.UUID,
    exclude_attachment_id: uuid.UUID,
    now: datetime,
) -> int:
    raster_bytes = int(
        session.execute(
            select(func.coalesce(func.sum(RasterAsset.byte_size), 0)).where(
                RasterAsset.farm_id == farm_id
            )
        ).scalar_one()
        or 0
    )
    export_bytes = int(
        session.execute(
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
        or 0
    )
    attachment_bytes = int(
        session.execute(
            select(func.coalesce(func.sum(Attachment.byte_size), 0)).where(
                Attachment.farm_id == farm_id,
                Attachment.id != exclude_attachment_id,
                Attachment.archived_at.is_(None),
                Attachment.status == AttachmentStatus.READY,
            )
        ).scalar_one()
        or 0
    )
    return raster_bytes + export_bytes + attachment_bytes


def handle_attachment_sanitize_exif(job: Job, context: WorkerContext) -> dict[str, Any]:
    """Strip all EXIF/GPS metadata from a staged attachment and generate a WebP thumbnail."""
    from loamgrid_worker.runner import PermanentJobError

    if context.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for attachment handlers.")

    raw_att_id = job.payload.get("attachment_id") or job.resource_id
    if raw_att_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="Attachment EXIF job payload is missing attachment_id.",
        )
    attachment_id = (
        raw_att_id if isinstance(raw_att_id, uuid.UUID) else uuid.UUID(str(raw_att_id))
    )

    now = datetime.now(UTC)
    with context.session_factory() as session:
        att = session.get(Attachment, attachment_id)
        if att is None or att.archived_at is not None:
            if att is not None and att.staging_object_key:
                _best_effort_delete(context, att.staging_object_key)
                att.staging_object_key = None
                session.commit()
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Attachment {attachment_id} is archived or no longer exists.",
            )

        if att.status == AttachmentStatus.READY and att.exif_stripped and att.object_key:
            return {
                "attachment_id": str(attachment_id),
                "status": "already_ready",
                "exif_stripped": True,
            }

        event_row = session.get(FieldEvent, att.field_event_id)
        farm = session.get(Farm, att.farm_id)
        if (
            event_row is None
            or event_row.archived_at is not None
            or farm is None
            or farm.archived_at is not None
        ):
            staging_key = att.staging_object_key
            _reject_attachment(
                session,
                attachment_id=attachment_id,
                reason="parent_event_or_farm_archived",
            )
            _best_effort_delete(context, staging_key)
            raise PermanentJobError(
                error_code="resource_archived",
                message="Parent field event or farm was archived before sanitization.",
            )

        staging_key = att.staging_object_key
        farm_id = att.farm_id
        parcel_id = att.parcel_id

    if not staging_key:
        with context.session_factory() as session:
            _reject_attachment(
                session,
                attachment_id=attachment_id,
                reason="missing_staging_object_key",
            )
        raise PermanentJobError(
            error_code="missing_staging_object",
            message=f"Attachment {attachment_id} has no staging_object_key.",
        )

    context.update_progress(job.id, progress_pct=25, stage_label="downloading_staging_image")
    try:
        raw_bytes = context.storage_adapter.get_bytes(staging_key)
    except (ClientError, BotoCoreError, KeyError, FileNotFoundError) as exc:
        with context.session_factory() as session:
            _reject_attachment(
                session,
                attachment_id=attachment_id,
                reason="staging_object_not_found",
            )
        raise PermanentJobError(
            error_code="staging_object_not_found",
            message=f"Staging object {staging_key} could not be fetched ({type(exc).__name__}).",
        ) from exc

    if len(raw_bytes) <= 0 or len(raw_bytes) > context.settings.ATTACHMENT_MAX_BYTES:
        with context.session_factory() as session:
            _reject_attachment(
                session,
                attachment_id=attachment_id,
                reason="payload_size_out_of_bounds",
            )
        _best_effort_delete(context, staging_key)
        raise PermanentJobError(
            error_code="payload_size_out_of_bounds",
            message=(
                f"Attachment payload size ({len(raw_bytes)} bytes) exceeds "
                f"ATTACHMENT_MAX_BYTES ({context.settings.ATTACHMENT_MAX_BYTES})."
            ),
        )

    context.update_progress(job.id, progress_pct=50, stage_label="stripping_exif_metadata")
    try:
        bundle = sanitize_image_bytes(raw_bytes)
    except ExifSanitizationError as exc:
        with context.session_factory() as session:
            _reject_attachment(
                session,
                attachment_id=attachment_id,
                reason=exc.reason_code,
            )
        _best_effort_delete(context, staging_key)
        raise PermanentJobError(
            error_code=exc.reason_code,
            message=str(exc),
        ) from exc

    with context.session_factory() as session:
        quota = session.execute(
            select(FarmQuota).where(FarmQuota.farm_id == farm_id)
        ).scalar_one_or_none()
        if quota is not None:
            existing_bytes = _sum_farm_storage_bytes_excluding_attachment(
                session,
                farm_id=farm_id,
                exclude_attachment_id=attachment_id,
                now=now,
            )
            projected_mb = (existing_bytes + len(bundle.clean_bytes)) / (1024.0 * 1024.0)
            if projected_mb > float(quota.max_storage_mb):
                _reject_attachment(
                    session,
                    attachment_id=attachment_id,
                    reason="storage_quota_exceeded",
                )
                _best_effort_delete(context, staging_key)
                raise PermanentJobError(
                    error_code="quota_exceeded",
                    message=(
                        f"Farm storage quota exceeded ({projected_mb:.2f}/{quota.max_storage_mb} MB)."
                    ),
                )

    context.update_progress(job.id, progress_pct=80, stage_label="uploading_sanitized_media")
    clean_key = f"attachments/{farm_id}/{parcel_id}/{attachment_id}/clean.{bundle.file_ext}"
    thumb_key = f"attachments/{farm_id}/{parcel_id}/{attachment_id}/thumb.webp"

    context.storage_adapter.put_bytes(
        clean_key,
        bundle.clean_bytes,
        content_type=bundle.verified_mime_type,
    )
    try:
        context.storage_adapter.put_bytes(
            thumb_key,
            bundle.thumbnail_bytes,
            content_type="image/webp",
        )
    except Exception:
        _best_effort_delete(context, clean_key)
        raise

    try:
        with context.session_factory() as session:
            att_stmt = select(Attachment).where(Attachment.id == attachment_id)
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                att_stmt = att_stmt.with_for_update()
            att = session.execute(att_stmt).scalar_one_or_none()
            event_row = session.get(FieldEvent, att.field_event_id) if att is not None else None
            farm = session.get(Farm, att.farm_id) if att is not None else None
            if (
                att is None
                or att.archived_at is not None
                or att.status == AttachmentStatus.REJECTED
                or event_row is None
                or event_row.archived_at is not None
                or farm is None
                or farm.archived_at is not None
            ):
                if att is not None and att.archived_at is None and att.status != AttachmentStatus.REJECTED:
                    att.status = AttachmentStatus.REJECTED
                    att.rejection_reason = "resource_archived_during_sanitization"
                    att.staging_object_key = None
                    session.commit()
                raise PermanentJobError(
                    error_code="resource_archived",
                    message="Attachment or parent event was archived mid-sanitization.",
                )

            att.status = AttachmentStatus.READY
            att.verified_mime_type = bundle.verified_mime_type
            att.object_key = clean_key
            att.thumbnail_object_key = thumb_key
            att.byte_size = len(bundle.clean_bytes)
            att.width_px = bundle.width_px
            att.height_px = bundle.height_px
            att.sha256_checksum = bundle.sha256_checksum
            att.exif_stripped = True
            att.exif_stripped_at = now
            att.staging_object_key = None
            att.rejection_reason = None
            session.commit()
    except PermanentJobError:
        _best_effort_delete(context, clean_key)
        _best_effort_delete(context, thumb_key)
        _best_effort_delete(context, staging_key)
        raise
    except Exception:
        _best_effort_delete(context, clean_key)
        _best_effort_delete(context, thumb_key)
        raise

    _best_effort_delete(context, staging_key)

    return {
        "attachment_id": str(attachment_id),
        "status": "ready",
        "verified_mime_type": bundle.verified_mime_type,
        "byte_size": len(bundle.clean_bytes),
        "width_px": bundle.width_px,
        "height_px": bundle.height_px,
        "exif_stripped": True,
    }
