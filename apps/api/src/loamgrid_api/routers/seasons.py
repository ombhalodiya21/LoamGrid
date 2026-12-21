# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    AuthorizedSeasonContext,
    require_parcel_permission,
    require_season_permission,
)
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session
from loamgrid_api.schemas.parcels import (
    ArchiveSeasonResponse,
    CreateSeasonRequest,
    CropPresetListResponse,
    SeasonListResponse,
    SeasonSummary,
    UpdateSeasonRequest,
)
from loamgrid_api.services import season_service
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["seasons"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/crop-presets",
    response_model=CropPresetListResponse,
    responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}},
    summary="List seeded FAO-56 baseline crop presets with citations",
)
def list_crop_presets(
    _user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
) -> CropPresetListResponse:
    return season_service.list_crop_presets(session)


@router.get(
    "/parcels/{parcel_id}/seasons",
    response_model=SeasonListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List crop rotation seasons for a parcel",
)
def list_parcel_seasons(
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SeasonListResponse:
    return season_service.list_parcel_seasons(session, parcel=ctx.parcel)


@router.post(
    "/parcels/{parcel_id}/seasons",
    status_code=status.HTTP_201_CREATED,
    response_model=SeasonSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a crop season for a parcel",
)
def create_parcel_season(
    payload: CreateSeasonRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> SeasonSummary:
    return season_service.create_season(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/seasons/{season_id}",
    response_model=SeasonSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a crop season",
)
def update_season(
    payload: UpdateSeasonRequest,
    request: Request,
    ctx: AuthorizedSeasonContext = Depends(
        require_season_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> SeasonSummary:
    return season_service.update_season(
        session,
        season=ctx.season,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/seasons/{season_id}",
    response_model=ArchiveSeasonResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a crop season",
)
def archive_season(
    request: Request,
    ctx: AuthorizedSeasonContext = Depends(
        require_season_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveSeasonResponse:
    return season_service.archive_season(
        session,
        season=ctx.season,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
