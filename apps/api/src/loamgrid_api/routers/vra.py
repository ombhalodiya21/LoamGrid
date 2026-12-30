# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    AuthorizedVraPrescriptionContext,
    require_parcel_permission,
    require_vra_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import (
    get_app_settings,
    get_db_session,
    get_job_dispatcher,
    get_storage,
)
from loamgrid_api.schemas.vra import (
    ArchiveVraPrescriptionResponse,
    CloneVraPrescriptionRequest,
    CreateVraPrescriptionRequest,
    ExportVraPrescriptionRequest,
    UpdateVraPrescriptionRequest,
    VraInventoryCheckResponse,
    VraPrescriptionDetailResponse,
    VraPrescriptionDownloadResponse,
    VraPrescriptionExportResponse,
    VraPrescriptionListResponse,
)
from loamgrid_api.services import vra_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["vra"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.post(
    "/parcels/{parcel_id}/vra-prescriptions",
    status_code=status.HTTP_201_CREATED,
    response_model=VraPrescriptionDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a draft VRA prescription with immutable zone geometry snapshots",
)
def create_parcel_vra_prescription(
    payload: CreateVraPrescriptionRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> VraPrescriptionDetailResponse:
    return vra_service.create_prescription(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/parcels/{parcel_id}/vra-prescriptions",
    response_model=VraPrescriptionListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List non-archived VRA prescriptions for a parcel newest-first",
)
def list_parcel_vra_prescriptions(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> VraPrescriptionListResponse:
    return vra_service.list_parcel_prescriptions(
        session,
        parcel=ctx.parcel,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/vra-prescriptions/{prescription_id}",
    response_model=VraPrescriptionDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get VRA prescription detail with snapshotted zone GeoJSON and live inventory check",
)
def get_vra_prescription_detail(
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.FARM_READ)
    ),
    session: Session = Depends(get_db_session),
) -> VraPrescriptionDetailResponse:
    return vra_service.get_prescription_detail(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        prescription=ctx.prescription,
    )


@router.patch(
    "/vra-prescriptions/{prescription_id}",
    response_model=VraPrescriptionDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update draft VRA prescription rates, product, or safety thresholds",
)
def update_vra_prescription(
    payload: UpdateVraPrescriptionRequest,
    request: Request,
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> VraPrescriptionDetailResponse:
    return vra_service.update_prescription(
        session,
        prescription=ctx.prescription,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/vra-prescriptions/{prescription_id}/inventory-check",
    response_model=VraInventoryCheckResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Evaluate live Phase 13 inventory stock sanity for a VRA prescription",
)
def get_vra_inventory_check(
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.FARM_READ)
    ),
    session: Session = Depends(get_db_session),
) -> VraInventoryCheckResponse:
    return vra_service.get_inventory_check(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        prescription=ctx.prescription,
    )


@router.post(
    "/vra-prescriptions/{prescription_id}/export",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=VraPrescriptionExportResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Approve label safety compliance and enqueue async Shapefile / ISOXML export",
)
def approve_and_export_vra_prescription(
    payload: ExportVraPrescriptionRequest,
    request: Request,
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> VraPrescriptionExportResponse:
    enforce_rate_limit(
        request=request,
        scope="vra_prescription_export",
        limit=20,
        window_seconds=60,
        settings=settings,
    )
    return vra_service.approve_and_export(
        session,
        prescription=ctx.prescription,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        dispatcher=dispatcher,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/vra-prescriptions/{prescription_id}/download",
    response_model=VraPrescriptionDownloadResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        410: {"model": ErrorEnvelope},
    },
    summary="Issue a short-lived presigned GET URL for an exported Shapefile or ISOXML ZIP",
)
def download_vra_prescription(
    request: Request,
    artifact: Literal["shapefile", "isoxml"] = Query(...),
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.FARM_READ)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> VraPrescriptionDownloadResponse:
    return vra_service.get_prescription_download(
        session,
        prescription=ctx.prescription,
        artifact=artifact,
        actor=ctx.user,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/vra-prescriptions/{prescription_id}/clone",
    status_code=status.HTTP_201_CREATED,
    response_model=VraPrescriptionDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Non-destructively clone a VRA prescription into a new editable draft",
)
def clone_vra_prescription(
    request: Request,
    payload: CloneVraPrescriptionRequest | None = Body(default=None),
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> VraPrescriptionDetailResponse:
    return vra_service.clone_prescription(
        session,
        prescription=ctx.prescription,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/vra-prescriptions/{prescription_id}",
    response_model=ArchiveVraPrescriptionResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Delete VRA export ZIP blobs and soft-archive the prescription",
)
def archive_vra_prescription(
    request: Request,
    ctx: AuthorizedVraPrescriptionContext = Depends(
        require_vra_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> ArchiveVraPrescriptionResponse:
    return vra_service.archive_prescription(
        session,
        prescription=ctx.prescription,
        farm=ctx.farm,
        actor=ctx.user,
        storage=storage,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
