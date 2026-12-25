# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import (
    AuthorizedFarmContext,
    FarmPermission,
    require_farm_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import (
    get_app_settings,
    get_db_session,
    get_job_dispatcher,
    get_storage,
)
from loamgrid_api.schemas.exports import (
    CreateResearchExportRequest,
    DeleteResearchExportResponse,
    ResearchExportDownloadResponse,
    ResearchExportListResponse,
    ResearchExportResponse,
)
from loamgrid_api.services import export_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["exports"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.post(
    "/exports",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ResearchExportResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Queue a provenance-complete research export bundle (GeoJSON, CSV ZIP, or JSON)",
)
def create_export(
    payload: CreateResearchExportRequest,
    request: Request,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ResearchExportResponse:
    enforce_rate_limit(
        request=request,
        scope="exports_create",
        limit=20,
        window_seconds=60,
        email=str(user.id),
        settings=settings,
    )
    return export_service.create_research_export(
        session,
        actor=user,
        payload=payload,
        settings=settings,
        dispatcher=dispatcher,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/farms/{farm_id}/exports",
    response_model=ResearchExportListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List paginated research exports for a farm newest-first",
)
def list_farm_exports(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ResearchExportListResponse:
    return export_service.list_farm_exports(
        session,
        farm_id=ctx.farm.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/exports/{export_id}",
    response_model=ResearchExportResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get research export detail, provenance summary, and linked job state",
)
def get_export(
    export_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
) -> ResearchExportResponse:
    return export_service.get_research_export(
        session,
        export_id=export_id,
        actor=user,
    )


@router.get(
    "/exports/{export_id}/download",
    response_model=ResearchExportDownloadResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        410: {"model": ErrorEnvelope},
    },
    summary="Generate a short-lived presigned storage download URL for a completed export",
)
def download_export(
    export_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> ResearchExportDownloadResponse:
    return export_service.get_research_export_download(
        session,
        export_id=export_id,
        actor=user,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/exports/{export_id}",
    response_model=DeleteResearchExportResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Delete an export artifact from storage and soft-archive its record",
)
def delete_export(
    export_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> DeleteResearchExportResponse:
    return export_service.delete_research_export(
        session,
        export_id=export_id,
        actor=user,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
