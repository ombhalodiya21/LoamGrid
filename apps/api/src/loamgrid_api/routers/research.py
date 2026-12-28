# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import (
    AuthorizedFarmContext,
    FarmPermission,
    require_farm_permission,
)
from loamgrid_api.dependencies.parcels import (
    AuthorizedCalibrationContext,
    AuthorizedExperimentContext,
    AuthorizedParcelContext,
    require_calibration_permission,
    require_experiment_permission,
    require_parcel_permission,
)
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_job_dispatcher
from loamgrid_api.schemas.research import (
    ArchiveCalibrationResponse,
    CreateParcelCalibrationRequest,
    CreateResearchExperimentRequest,
    DeleteResearchExperimentResponse,
    MultiParcelComparisonResponse,
    ParcelCalibrationMutationResponse,
    ParcelCalibrationsResponse,
    ParcelComparisonRequest,
    ResearchExperimentItem,
    ResearchExperimentListResponse,
)
from loamgrid_api.services import calibration_service, comparison_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["research"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/parcels/{parcel_id}/calibrations",
    response_model=ParcelCalibrationsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List parcel FAO-56 calibration audit trail and active effective parameters",
)
def list_parcel_calibrations(
    season_id: uuid.UUID | None = Query(default=None),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ParcelCalibrationsResponse:
    return calibration_service.list_parcel_calibrations(
        session,
        parcel=ctx.parcel,
        season_id=season_id,
    )


@router.post(
    "/parcels/{parcel_id}/calibrations",
    status_code=status.HTTP_201_CREATED,
    response_model=ParcelCalibrationMutationResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create or replace active parcel/season TAW and Kc calibration and recompute FAO-56",
)
def create_parcel_calibration(
    payload: CreateParcelCalibrationRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ParcelCalibrationMutationResponse:
    return calibration_service.create_parcel_calibration(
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
    "/calibrations/{calibration_id}",
    response_model=ArchiveCalibrationResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Archive a parcel calibration and revert FAO-56 water balance to fallback/default",
)
def archive_parcel_calibration(
    request: Request,
    ctx: AuthorizedCalibrationContext = Depends(
        require_calibration_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ArchiveCalibrationResponse:
    return calibration_service.archive_parcel_calibration(
        session,
        calibration=ctx.calibration,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )


@router.post(
    "/farms/{farm_id}/research/compare",
    response_model=MultiParcelComparisonResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Compare 2 to 6 parcels side-by-side across water balance, satellite, soil, and economics",
)
def compare_parcels(
    payload: ParcelComparisonRequest,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.EXPORT_CREATE)),
    session: Session = Depends(get_db_session),
) -> MultiParcelComparisonResponse:
    return comparison_service.compare_farm_parcels(
        session,
        farm=ctx.farm,
        payload=payload,
    )


@router.get(
    "/farms/{farm_id}/research/experiments",
    response_model=ResearchExperimentListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List saved multi-parcel comparison experiments for a farm newest-first",
)
def list_research_experiments(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ResearchExperimentListResponse:
    return comparison_service.list_research_experiments(
        session,
        farm_id=ctx.farm.id,
    )


@router.post(
    "/farms/{farm_id}/research/experiments",
    status_code=status.HTTP_201_CREATED,
    response_model=ResearchExperimentItem,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Save a multi-parcel comparison configuration for repeatable research review",
)
def create_research_experiment(
    payload: CreateResearchExperimentRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.EXPORT_CREATE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ResearchExperimentItem:
    return comparison_service.create_research_experiment(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/research/experiments/{experiment_id}",
    response_model=DeleteResearchExperimentResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a saved multi-parcel comparison experiment",
)
def delete_research_experiment(
    request: Request,
    ctx: AuthorizedExperimentContext = Depends(
        require_experiment_permission(FarmPermission.EXPORT_CREATE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> DeleteResearchExperimentResponse:
    return comparison_service.delete_research_experiment(
        session,
        experiment=ctx.experiment,
        actor=ctx.user,
        membership=ctx.membership,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
