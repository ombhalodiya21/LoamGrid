# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, status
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
from loamgrid_api.dependencies.telemetry import (
    AuthorizedDeviceContext,
    require_device_permission,
)
from loamgrid_api.deps import get_app_settings, get_db_session
from loamgrid_api.errors import AppError
from loamgrid_api.routers.ws import get_ws_broker
from loamgrid_api.schemas.telemetry import (
    ArchiveDeviceResponse,
    CreateDeviceRequest,
    DeviceCreatedResponse,
    DeviceIngestRequest,
    DeviceItem,
    DeviceListResponse,
    IngestReadingsResponse,
    LogManualReadingsRequest,
    ParcelSensorsResponse,
    RotateCredentialResponse,
    SimulateDeviceRequest,
    SimulateDeviceResponse,
    UpdateDeviceRequest,
)
from loamgrid_api.services import telemetry_service
from loamgrid_core.config import Settings
from loamgrid_core.models.telemetry import SensorMetricCode
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["telemetry"])

MAX_INGEST_BODY_BYTES = 256 * 1024


async def _enforce_ingest_guards(
    request: Request,
    x_device_code: str | None = Header(default=None, alias="X-Device-Code"),
    settings: Settings = Depends(get_app_settings),
) -> None:
    enforce_rate_limit(
        request=request,
        scope="telemetry_ingest",
        limit=60,
        window_seconds=60,
        email=x_device_code,
        settings=settings,
    )
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_bytes = int(content_length)
        except ValueError:
            declared_bytes = -1
        if declared_bytes > MAX_INGEST_BODY_BYTES:
            raise AppError(
                status_code=413,
                code="invalid_input",
                message="Telemetry ingest payload exceeds 256 KB limit.",
                details={"max_bytes": MAX_INGEST_BODY_BYTES, "received_bytes": declared_bytes},
            )
    raw_body = await request.body()
    if len(raw_body) > MAX_INGEST_BODY_BYTES:
        raise AppError(
            status_code=413,
            code="invalid_input",
            message="Telemetry ingest payload exceeds 256 KB limit.",
            details={"max_bytes": MAX_INGEST_BODY_BYTES, "received_bytes": len(raw_body)},
        )


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/farms/{farm_id}/devices",
    response_model=DeviceListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List registered physical and virtual telemetry devices for a farm",
)
def list_farm_devices(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    parcel_id: uuid.UUID | None = Query(default=None),
    is_virtual: bool | None = Query(default=None),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> DeviceListResponse:
    return telemetry_service.list_farm_devices(
        session,
        farm=ctx.farm,
        limit=limit,
        offset=offset,
        parcel_id=parcel_id,
        is_virtual=is_virtual,
    )


@router.post(
    "/farms/{farm_id}/devices",
    status_code=status.HTTP_201_CREATED,
    response_model=DeviceCreatedResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Register a physical sensor or virtual simulator node (50 m PostGIS parcel proximity)",
)
def create_device(
    payload: CreateDeviceRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> DeviceCreatedResponse:
    return telemetry_service.create_device(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/devices/{device_id}",
    response_model=DeviceItem,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update device metadata, status, parcel link, or coordinates",
)
def update_device(
    payload: UpdateDeviceRequest,
    request: Request,
    ctx: AuthorizedDeviceContext = Depends(require_device_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> DeviceItem:
    return telemetry_service.update_device(
        session,
        device=ctx.device,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/devices/{device_id}",
    response_model=ArchiveDeviceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a telemetry device",
)
def archive_device(
    request: Request,
    ctx: AuthorizedDeviceContext = Depends(require_device_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveDeviceResponse:
    return telemetry_service.archive_device(
        session,
        device=ctx.device,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/devices/{device_id}/rotate-credential",
    response_model=RotateCredentialResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Rotate hardware/MQTT ingest secret for a physical device",
)
def rotate_device_credential(
    request: Request,
    ctx: AuthorizedDeviceContext = Depends(require_device_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> RotateCredentialResponse:
    return telemetry_service.rotate_device_credential(
        session,
        device=ctx.device,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/devices/{device_id}/readings",
    status_code=status.HTTP_201_CREATED,
    response_model=IngestReadingsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Log manual observed physical readings for a non-virtual device (MEASURED)",
)
async def log_manual_readings(
    payload: LogManualReadingsRequest,
    request: Request,
    ctx: AuthorizedDeviceContext = Depends(
        require_device_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> IngestReadingsResponse:
    response, ws_event = telemetry_service.log_manual_readings(
        session,
        device=ctx.device,
        actor=ctx.user,
        readings=payload.readings,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
    broker = get_ws_broker(request)
    await broker.publish_reading_event(
        farm_id=ctx.device.farm_id,
        device_id=ctx.device.id,
        parcel_id=ctx.device.parcel_id,
        event_payload=ws_event,
    )
    return response


@router.post(
    "/devices/{device_id}/simulate",
    status_code=status.HTTP_201_CREATED,
    response_model=SimulateDeviceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Generate deterministic synthetic telemetry scenario on a virtual node (SYNTHETIC)",
)
async def simulate_device(
    payload: SimulateDeviceRequest,
    request: Request,
    ctx: AuthorizedDeviceContext = Depends(
        require_device_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> SimulateDeviceResponse:
    response, ws_event = telemetry_service.run_virtual_simulation(
        session,
        device=ctx.device,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
    broker = get_ws_broker(request)
    await broker.publish_reading_event(
        farm_id=ctx.device.farm_id,
        device_id=ctx.device.id,
        parcel_id=ctx.device.parcel_id,
        event_payload=ws_event,
    )
    return response


@router.get(
    "/parcels/{parcel_id}/sensors",
    response_model=ParcelSensorsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List parcel telemetry devices and strictly separated observed vs simulated series",
)
def get_parcel_sensors(
    metric_code: SensorMetricCode | None = Query(default=None),
    hours: int = Query(default=72, ge=1, le=720),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ParcelSensorsResponse:
    return telemetry_service.get_parcel_sensors(
        session,
        parcel=ctx.parcel,
        metric_code=metric_code,
        hours=hours,
    )


@router.post(
    "/telemetry/ingest",
    status_code=status.HTTP_201_CREATED,
    response_model=IngestReadingsResponse,
    dependencies=[Depends(_enforce_ingest_guards)],
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        413: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="MQTT-ready hardware device ingestion endpoint authenticated by device secret",
)
async def ingest_device_telemetry(
    payload: DeviceIngestRequest,
    request: Request,
    x_device_code: str | None = Header(default=None, alias="X-Device-Code"),
    x_device_secret: str | None = Header(default=None, alias="X-Device-Secret"),
    session: Session = Depends(get_db_session),
) -> IngestReadingsResponse:
    device = telemetry_service.authenticate_hardware_device(
        session,
        device_code=x_device_code,
        device_secret=x_device_secret,
    )
    response, ws_event = telemetry_service.ingest_hardware_readings(
        session,
        device=device,
        readings=payload.readings,
        source_tag="device_ingest_http",
    )
    broker = get_ws_broker(request)
    await broker.publish_reading_event(
        farm_id=device.farm_id,
        device_id=device.id,
        parcel_id=device.parcel_id,
        event_payload=ws_event,
    )
    return response
