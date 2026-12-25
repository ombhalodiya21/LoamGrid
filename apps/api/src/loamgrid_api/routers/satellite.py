# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import AuthorizedParcelContext, require_parcel_permission
from loamgrid_api.deps import get_db_session, get_raster_delivery_adapter
from loamgrid_api.schemas.satellite import (
    SatelliteSceneDetailResponse,
    SatelliteSceneListResponse,
    SpectralAnomaliesResponse,
    SpectralTimeseriesResponse,
)
from loamgrid_api.services import satellite_service
from loamgrid_core.adapters.raster import RasterDeliveryAdapter
from loamgrid_core.models.satellite import SpectralIndexCode
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["satellite"])


@router.get(
    "/parcels/{parcel_id}/satellite/scenes",
    response_model=SatelliteSceneListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List Sentinel-2 L2A scenes evaluated for a parcel with SCL cloud gating",
)
def list_parcel_satellite_scenes(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SatelliteSceneListResponse:
    return satellite_service.get_parcel_satellite_scenes(
        session,
        parcel=ctx.parcel,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/parcels/{parcel_id}/satellite/scenes/{scene_id}",
    response_model=SatelliteSceneDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get scene summaries and RasterDeliveryAdapter overlay/COG URLs",
)
def get_parcel_satellite_scene_detail(
    scene_id: uuid.UUID,
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
    raster_adapter: RasterDeliveryAdapter = Depends(get_raster_delivery_adapter),
) -> SatelliteSceneDetailResponse:
    return satellite_service.get_parcel_satellite_scene_detail(
        session,
        parcel=ctx.parcel,
        scene_id=scene_id,
        raster_adapter=raster_adapter,
    )


@router.get(
    "/parcels/{parcel_id}/satellite/timeseries",
    response_model=SpectralTimeseriesResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get chronological spectral index series including cloud-masked UNAVAILABLE gaps",
)
def get_parcel_spectral_timeseries(
    index_code: SpectralIndexCode = Query(default=SpectralIndexCode.NDVI),
    days: int = Query(default=120, ge=7, le=365),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SpectralTimeseriesResponse:
    return satellite_service.get_parcel_spectral_timeseries(
        session,
        parcel=ctx.parcel,
        index_code=index_code,
        days=days,
    )


@router.get(
    "/parcels/{parcel_id}/satellite/anomalies",
    response_model=SpectralAnomaliesResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Screen consecutive valid Sentinel-2 passes for evidence-linked spectral shifts",
)
def get_parcel_spectral_anomalies(
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SpectralAnomaliesResponse:
    return satellite_service.get_parcel_spectral_anomalies(
        session,
        parcel=ctx.parcel,
    )
