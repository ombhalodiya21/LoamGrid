# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    require_parcel_permission,
)
from loamgrid_api.deps import get_db_session
from loamgrid_api.schemas.weather import (
    DiseaseScreeningResponse,
    GddResponse,
    ParcelWeatherResponse,
    SprayWindowsResponse,
    WaterBalanceResponse,
)
from loamgrid_api.services import weather_service
from loamgrid_core.models.weather import WeatherDataKind
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1/parcels/{parcel_id}", tags=["weather"])


@router.get(
    "/weather",
    response_model=ParcelWeatherResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Get daily parcel weather separated by data_kind (forecast, reanalysis, observed)",
)
def get_parcel_weather(
    days: int = Query(default=14, ge=1, le=180),
    data_kind: WeatherDataKind | None = Query(default=None),
    include_all_sources: bool = Query(default=False),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ParcelWeatherResponse:
    return weather_service.get_parcel_weather(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        days=days,
        data_kind_filter=data_kind,
        include_all_sources=include_all_sources,
    )


@router.get(
    "/spray-windows",
    response_model=SprayWindowsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Evaluate hourly spray & field-workability windows with Delta-T and wind/rain rules",
)
def get_parcel_spray_windows(
    hours: int = Query(default=48, ge=12, le=72),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SprayWindowsResponse:
    return weather_service.get_parcel_spray_windows(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        hours=hours,
    )


@router.get(
    "/water-balance",
    response_model=WaterBalanceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Get daily FAO-56 Penman-Monteith water balance and root-zone deficit",
)
def get_parcel_water_balance(
    season_id: uuid.UUID | None = Query(default=None),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> WaterBalanceResponse:
    return weather_service.get_parcel_water_balance(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        season_id=season_id,
    )


@router.get(
    "/gdd",
    response_model=GddResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Get cumulative capped Growing Degree Days (GDD) with explicit missing-day tracking",
)
def get_parcel_gdd(
    season_id: uuid.UUID | None = Query(default=None),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> GddResponse:
    return weather_service.get_parcel_gdd(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        season_id=season_id,
    )


@router.get(
    "/disease-screening",
    response_model=DiseaseScreeningResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Evaluate uncalibrated PROVISIONAL regional disease weather-favorability screening",
)
def get_parcel_disease_screening(
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> DiseaseScreeningResponse:
    return weather_service.get_parcel_disease_screening(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
    )
