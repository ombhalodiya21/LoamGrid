# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    AuthorizedZoneMapContext,
    require_parcel_permission,
    require_zone_map_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_job_dispatcher
from loamgrid_api.schemas.zones import (
    ArchiveZoneMapResponse,
    CreateZoneMapRequest,
    MergeZonesRequest,
    UpdateManagementZoneRequest,
    UpdateZoneMapRequest,
    ZoneMapCreateResponse,
    ZoneMapDetailResponse,
    ZoneMapListResponse,
)
from loamgrid_api.services import zone_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["zones"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.post(
    "/parcels/{parcel_id}/zone-maps",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ZoneMapCreateResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Enqueue asynchronous multi-date Sentinel-2 management zone generation",
)
def create_parcel_zone_map(
    payload: CreateZoneMapRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> ZoneMapCreateResponse:
    enforce_rate_limit(
        request=request,
        scope="zone_maps_create",
        limit=20,
        window_seconds=60,
        settings=settings,
    )
    return zone_service.create_zone_map(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )


@router.get(
    "/parcels/{parcel_id}/zone-maps",
    response_model=ZoneMapListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List non-archived management zone maps for a parcel newest-first",
)
def list_parcel_zone_maps(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ZoneMapListResponse:
    return zone_service.list_parcel_zone_maps(
        session,
        parcel=ctx.parcel,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/zone-maps/{zone_map_id}",
    response_model=ZoneMapDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get management zone map with RFC 7946 GeoJSON polygons and provenance",
)
def get_zone_map_detail(
    ctx: AuthorizedZoneMapContext = Depends(
        require_zone_map_permission(FarmPermission.FARM_READ)
    ),
    session: Session = Depends(get_db_session),
) -> ZoneMapDetailResponse:
    return zone_service.get_zone_map_detail(
        session,
        zone_map=ctx.zone_map,
    )


@router.patch(
    "/zone-maps/{zone_map_id}",
    response_model=ZoneMapDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update management zone map title",
)
def update_zone_map(
    payload: UpdateZoneMapRequest,
    request: Request,
    ctx: AuthorizedZoneMapContext = Depends(
        require_zone_map_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ZoneMapDetailResponse:
    return zone_service.update_zone_map_title(
        session,
        zone_map=ctx.zone_map,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/zone-maps/{zone_map_id}",
    response_model=ArchiveZoneMapResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a management zone map",
)
def archive_zone_map(
    request: Request,
    ctx: AuthorizedZoneMapContext = Depends(
        require_zone_map_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveZoneMapResponse:
    return zone_service.archive_zone_map(
        session,
        zone_map=ctx.zone_map,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/zone-maps/{zone_map_id}/zones/{zone_id}",
    response_model=ZoneMapDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Relabel, recolor, or annotate a single management zone",
)
def update_management_zone(
    zone_id: uuid.UUID,
    payload: UpdateManagementZoneRequest,
    request: Request,
    ctx: AuthorizedZoneMapContext = Depends(
        require_zone_map_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ZoneMapDetailResponse:
    return zone_service.update_management_zone(
        session,
        zone_map=ctx.zone_map,
        zone_id=zone_id,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/zone-maps/{zone_map_id}/merge-zones",
    response_model=ZoneMapDetailResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Merge two management zones via PostGIS ST_Union and recompute statistics",
)
def merge_management_zones(
    payload: MergeZonesRequest,
    request: Request,
    ctx: AuthorizedZoneMapContext = Depends(
        require_zone_map_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ZoneMapDetailResponse:
    return zone_service.merge_management_zones(
        session,
        zone_map=ctx.zone_map,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
