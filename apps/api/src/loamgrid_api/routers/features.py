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
    AuthorizedFeatureContext,
    require_feature_permission,
)
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session
from loamgrid_api.schemas.parcels import (
    ArchiveFarmFeatureResponse,
    CreateFarmFeatureRequest,
    FarmFeatureListResponse,
    FarmFeatureSummary,
    UpdateFarmFeatureRequest,
)
from loamgrid_api.services import feature_service
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["features"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/farms/{farm_id}/features",
    response_model=FarmFeatureListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List active permanent farm features for a farm",
)
def list_farm_features(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> FarmFeatureListResponse:
    return feature_service.list_farm_features(
        session,
        farm=ctx.farm,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/farms/{farm_id}/features",
    status_code=status.HTTP_201_CREATED,
    response_model=FarmFeatureSummary,
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a permanent farm infrastructure feature (Point, LineString, or Polygon)",
)
def create_farm_feature(
    payload: CreateFarmFeatureRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FarmFeatureSummary:
    return feature_service.create_farm_feature(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/features/{feature_id}",
    response_model=FarmFeatureSummary,
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a permanent farm feature",
)
def update_farm_feature(
    payload: UpdateFarmFeatureRequest,
    request: Request,
    ctx: AuthorizedFeatureContext = Depends(
        require_feature_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FarmFeatureSummary:
    return feature_service.update_farm_feature(
        session,
        feature=ctx.feature,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/features/{feature_id}",
    response_model=ArchiveFarmFeatureResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a permanent farm feature",
)
def archive_farm_feature(
    request: Request,
    ctx: AuthorizedFeatureContext = Depends(
        require_feature_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveFarmFeatureResponse:
    return feature_service.archive_farm_feature(
        session,
        feature=ctx.feature,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
