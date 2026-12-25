# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import (
    AuthorizedAttachmentContext,
    AuthorizedFieldEventContext,
    AuthorizedParcelContext,
    require_attachment_permission,
    require_field_event_permission,
    require_parcel_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import (
    get_app_settings,
    get_db_session,
    get_job_dispatcher,
    get_storage,
)
from loamgrid_api.schemas.scouting import (
    ArchiveFieldEventResponse,
    AttachmentDownloadResponse,
    AttachmentItem,
    CreateFieldEventRequest,
    DeleteAttachmentResponse,
    FieldEventDetailResponse,
    FieldEventListResponse,
    FieldEventMutationResponse,
    PresignAttachmentRequest,
    PresignAttachmentResponse,
    UpdateFieldEventRequest,
)
from loamgrid_api.services import scouting_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.scouting import FieldEventCategory, FieldEventSeverity
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["scouting"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/parcels/{parcel_id}/field-events",
    response_model=FieldEventListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List paginated parcel field scouting observations newest-first",
)
def list_field_events(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    category: FieldEventCategory | None = Query(default=None),
    severity: FieldEventSeverity | None = Query(default=None),
    since_updated_at: datetime | None = Query(default=None),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
    storage: StorageAdapter = Depends(get_storage),
) -> FieldEventListResponse:
    return scouting_service.list_parcel_field_events(
        session,
        parcel=ctx.parcel,
        storage=storage,
        limit=limit,
        offset=offset,
        category=category,
        severity=severity,
        since_updated_at=since_updated_at,
    )


@router.post(
    "/parcels/{parcel_id}/field-events",
    status_code=status.HTTP_201_CREATED,
    response_model=FieldEventMutationResponse,
    responses={
        200: {"model": FieldEventMutationResponse},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a field scouting event idempotently by client_event_id",
)
def create_field_event(
    payload: CreateFieldEventRequest,
    request: Request,
    response: Response,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> FieldEventMutationResponse:
    result = scouting_service.create_field_event(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
    if result.data.idempotent_replay:
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "/field-events/{event_id}",
    response_model=FieldEventDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get a single field scouting observation with presigned attachment thumbnails",
)
def get_field_event(
    ctx: AuthorizedFieldEventContext = Depends(
        require_field_event_permission(FarmPermission.FARM_READ)
    ),
    session: Session = Depends(get_db_session),
    storage: StorageAdapter = Depends(get_storage),
) -> FieldEventDetailResponse:
    return scouting_service.get_field_event_detail(
        session,
        event_row=ctx.event,
        parcel=ctx.parcel,
        storage=storage,
    )


@router.patch(
    "/field-events/{event_id}",
    response_model=FieldEventDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a field scouting observation with optimistic expected_version conflict detection",
)
def update_field_event(
    payload: UpdateFieldEventRequest,
    request: Request,
    ctx: AuthorizedFieldEventContext = Depends(
        require_field_event_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> FieldEventDetailResponse:
    return scouting_service.update_field_event(
        session,
        event_row=ctx.event,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/field-events/{event_id}",
    response_model=ArchiveFieldEventResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a field scouting event and delete its media objects",
)
def delete_field_event(
    request: Request,
    ctx: AuthorizedFieldEventContext = Depends(
        require_field_event_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> ArchiveFieldEventResponse:
    return scouting_service.delete_field_event(
        session,
        event_row=ctx.event,
        farm=ctx.farm,
        actor=ctx.user,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/field-events/{event_id}/attachments/presign",
    response_model=PresignAttachmentResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Issue a direct-to-storage presigned PUT URL for a field event photo",
)
def presign_attachment(
    payload: PresignAttachmentRequest,
    request: Request,
    ctx: AuthorizedFieldEventContext = Depends(
        require_field_event_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> PresignAttachmentResponse:
    enforce_rate_limit(
        request=request,
        scope="attachments_presign",
        limit=30,
        window_seconds=60,
        email=str(ctx.user.id),
        settings=settings,
    )
    return scouting_service.presign_attachment_upload(
        session,
        event_row=ctx.event,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        settings=settings,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/attachments/{attachment_id}/finalize",
    response_model=AttachmentItem,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Verify staged attachment magic bytes and queue worker EXIF stripping",
)
def finalize_attachment(
    request: Request,
    ctx: AuthorizedAttachmentContext = Depends(
        require_attachment_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> AttachmentItem:
    return scouting_service.finalize_attachment_upload(
        session,
        attachment=ctx.attachment,
        farm=ctx.farm,
        actor=ctx.user,
        settings=settings,
        storage=storage,
        dispatcher=dispatcher,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/attachments/{attachment_id}/download",
    response_model=AttachmentDownloadResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
    },
    summary="Get a short-lived presigned GET URL for an EXIF-stripped attachment",
)
def download_attachment(
    variant: Literal["clean", "thumbnail"] = Query(default="clean"),
    ctx: AuthorizedAttachmentContext = Depends(
        require_attachment_permission(FarmPermission.FARM_READ)
    ),
    storage: StorageAdapter = Depends(get_storage),
) -> AttachmentDownloadResponse:
    return scouting_service.get_attachment_download_url(
        attachment=ctx.attachment,
        storage=storage,
        variant=variant,
    )


@router.delete(
    "/attachments/{attachment_id}",
    response_model=DeleteAttachmentResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Delete attachment storage objects and soft-archive metadata row",
)
def delete_attachment(
    request: Request,
    ctx: AuthorizedAttachmentContext = Depends(
        require_attachment_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> DeleteAttachmentResponse:
    return scouting_service.delete_attachment(
        session,
        attachment=ctx.attachment,
        farm=ctx.farm,
        actor=ctx.user,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
