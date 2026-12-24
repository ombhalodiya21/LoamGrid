# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    AuthorizedSoilSampleContext,
    require_parcel_permission,
    require_soil_sample_permission,
)
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session
from loamgrid_api.schemas.soil import (
    ArchiveSoilSampleResponse,
    CreateSoilSampleRequest,
    ImportLabCsvRequest,
    ImportLabCsvResponse,
    NutrientBalanceRequest,
    NutrientBalanceResponse,
    SoilComparisonResponse,
    SoilEstimatesResponse,
    SoilSampleListResponse,
    SoilSampleResponse,
    UpdateSoilSampleRequest,
)
from loamgrid_api.services import soil_service
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope
from loamgrid_core.soil.lab_csv_parser import render_lab_csv_template

router = APIRouter(prefix="/api/v1", tags=["soil"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/parcels/{parcel_id}/soil/estimates",
    response_model=SoilEstimatesResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get ISRIC SoilGrids v2.0 250 m modeled soil baselines (ESTIMATED only)",
)
def get_parcel_soil_estimates(
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SoilEstimatesResponse:
    return soil_service.get_parcel_soil_estimates(session, parcel=ctx.parcel)


@router.get(
    "/parcels/{parcel_id}/soil/samples",
    response_model=SoilSampleListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List verified physical laboratory soil samples (MEASURED only)",
)
def list_parcel_soil_samples(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SoilSampleListResponse:
    return soil_service.list_parcel_soil_samples(
        session,
        parcel=ctx.parcel,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/parcels/{parcel_id}/soil/samples",
    status_code=status.HTTP_201_CREATED,
    response_model=SoilSampleResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a geo-tagged laboratory soil sample with PostGIS proximity validation",
)
def create_parcel_soil_sample(
    payload: CreateSoilSampleRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> SoilSampleResponse:
    return soil_service.create_soil_sample(
        session,
        parcel=ctx.parcel,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/soil/samples/{sample_id}",
    response_model=SoilSampleResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a laboratory soil sample and its measured analytes",
)
def update_soil_sample(
    payload: UpdateSoilSampleRequest,
    request: Request,
    ctx: AuthorizedSoilSampleContext = Depends(
        require_soil_sample_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> SoilSampleResponse:
    return soil_service.update_soil_sample(
        session,
        sample=ctx.sample,
        parcel=ctx.parcel,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/soil/samples/{sample_id}",
    response_model=ArchiveSoilSampleResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a laboratory soil sample",
)
def archive_soil_sample(
    request: Request,
    ctx: AuthorizedSoilSampleContext = Depends(
        require_soil_sample_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveSoilSampleResponse:
    return soil_service.archive_soil_sample(
        session,
        sample=ctx.sample,
        parcel=ctx.parcel,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/soil/lab-csv-template",
    responses={
        200: {"content": {"text/csv": {}}},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
    },
    summary="Download the canonical LoamGrid laboratory soil CSV import template",
)
def download_soil_lab_csv_template(
    _user: User = Depends(require_verified_user),
) -> Response:
    csv_body = render_lab_csv_template()
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="loamgrid_soil_lab_template.csv"'
        },
    )


@router.post(
    "/parcels/{parcel_id}/soil/samples/import-csv",
    response_model=ImportLabCsvResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Validate (dry_run) or atomically import bulk laboratory soil samples from CSV",
)
def import_parcel_soil_lab_csv(
    payload: ImportLabCsvRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ImportLabCsvResponse:
    return soil_service.import_soil_lab_csv(
        session,
        parcel=ctx.parcel,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/parcels/{parcel_id}/soil/comparison",
    response_model=SoilComparisonResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Compare SoilGrids 250 m baseline against verified lab assays without blending",
)
def get_parcel_soil_comparison(
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> SoilComparisonResponse:
    return soil_service.get_parcel_soil_comparison(session, parcel=ctx.parcel)


@router.post(
    "/parcels/{parcel_id}/soil/nutrient-balance",
    response_model=NutrientBalanceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Compute partial crop-removal N/P2O5/K2O balance without silent zeros",
)
def compute_parcel_nutrient_balance(
    payload: NutrientBalanceRequest,
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> NutrientBalanceResponse:
    return soil_service.evaluate_parcel_nutrient_balance(
        session,
        parcel=ctx.parcel,
        payload=payload,
    )
