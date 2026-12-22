# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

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
from loamgrid_api.schemas.parcels import (
    ArchiveParcelResponse,
    CreateParcelRequest,
    ImportParcelsRequest,
    ImportParcelsResponse,
    ParcelDetailResponse,
    ParcelListResponse,
    ParcelSummary,
    UpdateParcelRequest,
)
from loamgrid_api.services import parcel_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["parcels"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/farms/{farm_id}/parcels",
    response_model=ParcelListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List active parcels for a farm with active and previous season crops",
)
def list_farm_parcels(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    season_year: int | None = Query(default=None, ge=1900, le=2100),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ParcelListResponse:
    return parcel_service.list_farm_parcels(
        session,
        farm=ctx.farm,
        limit=limit,
        offset=offset,
        season_year=season_year,
    )


@router.post(
    "/farms/{farm_id}/parcels",
    status_code=status.HTTP_201_CREATED,
    response_model=ParcelSummary,
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a parcel with PostGIS topology validation, geodesic area, and quota lock",
)
def create_parcel(
    payload: CreateParcelRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ParcelSummary:
    return parcel_service.create_parcel(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )


@router.post(
    "/farms/{farm_id}/parcels/import",
    response_model=ImportParcelsResponse,
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Validate and import up to 25 parcels from a GeoJSON Feature or FeatureCollection",
)
def import_parcels(
    payload: ImportParcelsRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ImportParcelsResponse:
    return parcel_service.import_parcels_geojson(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )


@router.get(
    "/parcels/{parcel_id}",
    response_model=ParcelDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get full parcel detail including seasons history and geometry provenance",
)
def get_parcel(
    season_year: int | None = Query(default=None, ge=1900, le=2100),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ParcelDetailResponse:
    return parcel_service.get_parcel_detail(
        session,
        parcel=ctx.parcel,
        season_year=season_year,
    )


@router.patch(
    "/parcels/{parcel_id}",
    response_model=ParcelSummary,
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update parcel name, status, notes, or boundary with PostGIS re-validation",
)
def update_parcel(
    payload: UpdateParcelRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ParcelSummary:
    return parcel_service.update_parcel(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )


@router.delete(
    "/parcels/{parcel_id}",
    response_model=ArchiveParcelResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a parcel",
)
def archive_parcel(
    request: Request,
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveParcelResponse:
    return parcel_service.archive_parcel(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
