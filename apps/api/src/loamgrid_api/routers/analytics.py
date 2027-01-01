# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Query, Request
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
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_job_dispatcher
from loamgrid_api.schemas.analytics import (
    CropRotationMatrixResponse,
    MultiSeasonAnalyticsResponse,
    RefreshAnalyticsRequest,
    RefreshAnalyticsResponse,
)
from loamgrid_api.services import analytics_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["analytics"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/farms/{farm_id}/analytics/multi-season",
    response_model=MultiSeasonAnalyticsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Fetch multi-season farm analytics, YoY deltas, WUE, and currency-isolated margins",
)
def get_farm_multi_season_analytics(
    parcel_id: uuid.UUID | None = Query(default=None),
    crop_slug: str | None = Query(default=None, min_length=1, max_length=80),
    start_year: int | None = Query(default=None, ge=1990, le=2100),
    end_year: int | None = Query(default=None, ge=1990, le=2100),
    currency_code: str | None = Query(default=None, min_length=3, max_length=3),
    auto_compute_missing: bool = Query(default=True),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> MultiSeasonAnalyticsResponse:
    return analytics_service.get_multi_season_analytics(
        session,
        farm=ctx.farm,
        parcel_id=parcel_id,
        crop_slug=crop_slug,
        start_year=start_year,
        end_year=end_year,
        currency_code=currency_code,
        auto_compute_missing=auto_compute_missing,
    )


@router.get(
    "/parcels/{parcel_id}/analytics/multi-season",
    response_model=MultiSeasonAnalyticsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Fetch parcel-scoped multi-season timeline, YoY deltas, and rotation summary",
)
def get_parcel_multi_season_analytics(
    start_year: int | None = Query(default=None, ge=1990, le=2100),
    end_year: int | None = Query(default=None, ge=1990, le=2100),
    currency_code: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> MultiSeasonAnalyticsResponse:
    return analytics_service.get_multi_season_analytics(
        session,
        farm=ctx.farm,
        parcel_id=ctx.parcel.id,
        start_year=start_year,
        end_year=end_year,
        currency_code=currency_code,
        auto_compute_missing=True,
    )


@router.get(
    "/farms/{farm_id}/analytics/rotation",
    response_model=CropRotationMatrixResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Fetch parcel x year crop-rotation matrix and consecutive-crop streak indicators",
)
def get_farm_crop_rotation(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> CropRotationMatrixResponse:
    return analytics_service.get_crop_rotation_matrix(session, farm=ctx.farm)


@router.post(
    "/farms/{farm_id}/analytics/refresh",
    response_model=RefreshAnalyticsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Recompute farm season_rollups synchronously or queue an async worker refresh",
)
def refresh_farm_analytics(
    request: Request,
    payload: RefreshAnalyticsRequest | None = Body(default=None),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.OPERATIONS_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> RefreshAnalyticsResponse:
    enforce_rate_limit(
        request=request,
        scope=f"analytics_refresh:{ctx.farm.id}",
        limit=10,
        window_seconds=300,
        settings=settings,
    )
    return analytics_service.refresh_farm_season_rollups(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload or RefreshAnalyticsRequest(),
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )
