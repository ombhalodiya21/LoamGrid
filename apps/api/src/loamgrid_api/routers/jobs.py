# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import (
    AuthorizedFarmContext,
    FarmPermission,
    require_farm_permission,
)
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    require_parcel_permission,
)
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_job_dispatcher
from loamgrid_api.schemas.jobs import (
    JobListResponse,
    JobResponse,
    ParcelEnrichmentRefreshRequest,
    ParcelEnrichmentRefreshResponse,
    ParcelJobsResponse,
)
from loamgrid_api.services import job_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.infra import JobStatus
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["jobs"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/jobs/{job_id}",
    response_model=JobResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Inspect a farm-scoped async job status, progress, and sanitized result",
)
def get_job(
    job_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
) -> JobResponse:
    return job_service.get_job_for_user(session, job_id=job_id, user_id=user.id)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=JobResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Requeue a failed or dead-letter job after BOLA and STAC quota checks",
)
def retry_job(
    job_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> JobResponse:
    return job_service.retry_job_for_user(
        session,
        job_id=job_id,
        actor=user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )


@router.get(
    "/farms/{farm_id}/jobs",
    response_model=JobListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List paginated async jobs for a farm",
)
def list_farm_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: JobStatus | None = Query(default=None),
    job_type: str | None = Query(default=None, max_length=128),
    provider: str | None = Query(default=None, max_length=64),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> JobListResponse:
    return job_service.list_farm_jobs(
        session,
        farm_id=ctx.farm.id,
        limit=limit,
        offset=offset,
        status_filter=status,
        job_type=job_type,
        provider=provider,
    )


@router.get(
    "/parcels/{parcel_id}/jobs",
    response_model=ParcelJobsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get latest enrichment state per job type plus recent parcel job history",
)
def list_parcel_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ParcelJobsResponse:
    return job_service.list_parcel_jobs(
        session,
        parcel=ctx.parcel,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/parcels/{parcel_id}/enrichment/refresh",
    response_model=ParcelEnrichmentRefreshResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Enqueue or deduplicate parcel enrichment jobs (weather, soil, satellite)",
)
def refresh_parcel_enrichment(
    payload: ParcelEnrichmentRefreshRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.ANALYSIS_TRIGGER)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ParcelEnrichmentRefreshResponse:
    return job_service.refresh_parcel_enrichment(
        session,
        parcel=ctx.parcel,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )
