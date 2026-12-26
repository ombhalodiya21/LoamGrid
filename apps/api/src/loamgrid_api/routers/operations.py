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
from loamgrid_api.dependencies.operations import (
    AuthorizedApplicationLogContext,
    AuthorizedCatalogItemContext,
    AuthorizedCostEntryContext,
    AuthorizedHarvestRecordContext,
    AuthorizedInventoryLotContext,
    require_application_log_permission,
    require_catalog_item_permission,
    require_cost_entry_permission,
    require_harvest_record_permission,
    require_inventory_lot_permission,
)
from loamgrid_api.dependencies.parcels import (
    AuthorizedParcelContext,
    require_parcel_permission,
)
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_job_dispatcher
from loamgrid_api.schemas.operations import (
    ApplicationLogListResponse,
    ApplicationLogResponse,
    AppliedNutrientsResponse,
    ArchiveResourceResponse,
    CostEntryListResponse,
    CostEntrySchema,
    CreateApplicationLogRequest,
    CreateCostEntryRequest,
    CreateHarvestRecordRequest,
    CreateInputCatalogRequest,
    CreateInventoryLotRequest,
    FarmEconomicsResponse,
    HarvestRecordListResponse,
    HarvestRecordSchema,
    InputCatalogItemSchema,
    InputCatalogListResponse,
    InventoryLotListResponse,
    InventoryLotSchema,
    OperationsAlertsSummary,
    UpdateCostEntryRequest,
    UpdateInputCatalogRequest,
    UpdateInventoryLotRequest,
)
from loamgrid_api.services import economics_service, operations_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.models.operations import CostCategory, InputCategory, OperationType
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["operations"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


# ---------------------------------------------------------------------------
# Input Catalog
# ---------------------------------------------------------------------------


@router.get(
    "/farms/{farm_id}/catalog",
    response_model=InputCatalogListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List active farm input catalog items",
)
def list_farm_catalog(
    category: InputCategory | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> InputCatalogListResponse:
    return operations_service.list_catalog_items(
        session,
        farm_id=ctx.farm.id,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/farms/{farm_id}/catalog",
    status_code=status.HTTP_201_CREATED,
    response_model=InputCatalogItemSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a farm input catalog item",
)
def create_farm_catalog_item(
    payload: CreateInputCatalogRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> InputCatalogItemSchema:
    return operations_service.create_catalog_item(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/catalog/{item_id}",
    response_model=InputCatalogItemSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a farm input catalog item",
)
def update_catalog_item(
    payload: UpdateInputCatalogRequest,
    request: Request,
    ctx: AuthorizedCatalogItemContext = Depends(
        require_catalog_item_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> InputCatalogItemSchema:
    return operations_service.update_catalog_item(
        session,
        item=ctx.item,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/catalog/{item_id}",
    response_model=ArchiveResourceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a farm input catalog item",
)
def delete_catalog_item(
    request: Request,
    ctx: AuthorizedCatalogItemContext = Depends(
        require_catalog_item_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveResourceResponse:
    return operations_service.archive_catalog_item(
        session,
        item=ctx.item,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


# ---------------------------------------------------------------------------
# Inventory Lots
# ---------------------------------------------------------------------------


@router.get(
    "/farms/{farm_id}/inventory-lots",
    response_model=InventoryLotListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List active farm inventory stock lots",
)
def list_farm_inventory_lots(
    input_item_id: uuid.UUID | None = Query(default=None),
    include_empty: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> InventoryLotListResponse:
    return operations_service.list_inventory_lots(
        session,
        farm_id=ctx.farm.id,
        input_item_id=input_item_id,
        include_empty=include_empty,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/farms/{farm_id}/inventory-lots",
    status_code=status.HTTP_201_CREATED,
    response_model=InventoryLotSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Receive a new inventory lot for a cataloged input",
)
def create_farm_inventory_lot(
    payload: CreateInventoryLotRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> InventoryLotSchema:
    return operations_service.create_inventory_lot(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/inventory-lots/{lot_id}",
    response_model=InventoryLotSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update inventory lot details or remaining quantity",
)
def update_inventory_lot(
    payload: UpdateInventoryLotRequest,
    request: Request,
    ctx: AuthorizedInventoryLotContext = Depends(
        require_inventory_lot_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> InventoryLotSchema:
    return operations_service.update_inventory_lot(
        session,
        lot=ctx.lot,
        item=ctx.item,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/inventory-lots/{lot_id}",
    response_model=ArchiveResourceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive an inventory lot",
)
def delete_inventory_lot(
    request: Request,
    ctx: AuthorizedInventoryLotContext = Depends(
        require_inventory_lot_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveResourceResponse:
    return operations_service.archive_inventory_lot(
        session,
        lot=ctx.lot,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


# ---------------------------------------------------------------------------
# Application Logs & Applied Nutrients Bridge
# ---------------------------------------------------------------------------


@router.get(
    "/parcels/{parcel_id}/applications",
    response_model=ApplicationLogListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List application logs for a parcel",
)
def list_parcel_applications(
    season_id: uuid.UUID | None = Query(default=None),
    operation_type: OperationType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ApplicationLogListResponse:
    return operations_service.list_parcel_applications(
        session,
        parcel=ctx.parcel,
        season_id=season_id,
        operation_type=operation_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/farms/{farm_id}/applications",
    response_model=ApplicationLogListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List application logs across a farm",
)
def list_farm_applications(
    parcel_id: uuid.UUID | None = Query(default=None),
    season_id: uuid.UUID | None = Query(default=None),
    operation_type: OperationType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> ApplicationLogListResponse:
    return operations_service.list_farm_applications(
        session,
        farm_id=ctx.farm.id,
        parcel_id=parcel_id,
        season_id=season_id,
        operation_type=operation_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/farms/{farm_id}/operations/alerts",
    response_model=OperationsAlertsSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Return active PHI/REI safety windows and low-stock or expiring inventory lots",
)
def get_farm_operations_alerts(
    parcel_id: uuid.UUID | None = Query(default=None),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> OperationsAlertsSummary:
    return operations_service.get_farm_operations_alerts(
        session,
        farm_id=ctx.farm.id,
        parcel_id=parcel_id,
    )


@router.post(
    "/parcels/{parcel_id}/applications",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplicationLogResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Log a parcel application with atomic lot drawdown, PHI/REI math, and FAO-56 irrigation sync",
)
def create_parcel_application(
    payload: CreateApplicationLogRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(
        require_parcel_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> ApplicationLogResponse:
    return operations_service.create_application_log(
        session,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        dispatcher=dispatcher,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/applications/{application_id}",
    response_model=ArchiveResourceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive an application log, restore lot balance, and recompute water balance",
)
def delete_application_log(
    request: Request,
    ctx: AuthorizedApplicationLogContext = Depends(
        require_application_log_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveResourceResponse:
    return operations_service.archive_application_log(
        session,
        app_log=ctx.application,
        parcel=ctx.parcel,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/parcels/{parcel_id}/applied-nutrients",
    response_model=AppliedNutrientsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Sum logged fertilizer N, P2O5, and K2O kg/ha for a parcel",
)
def get_parcel_applied_nutrients(
    season_id: uuid.UUID | None = Query(default=None),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> AppliedNutrientsResponse:
    return operations_service.get_parcel_applied_nutrients(
        session,
        parcel=ctx.parcel,
        season_id=season_id,
    )


# ---------------------------------------------------------------------------
# Cost Entries
# ---------------------------------------------------------------------------


@router.get(
    "/farms/{farm_id}/costs",
    response_model=CostEntryListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List farm operational cost entries",
)
def list_farm_costs(
    parcel_id: uuid.UUID | None = Query(default=None),
    season_id: uuid.UUID | None = Query(default=None),
    category: CostCategory | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> CostEntryListResponse:
    return economics_service.list_cost_entries(
        session,
        farm_id=ctx.farm.id,
        parcel_id=parcel_id,
        season_id=season_id,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/farms/{farm_id}/costs",
    status_code=status.HTTP_201_CREATED,
    response_model=CostEntrySchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Record a direct farm or parcel cost entry",
)
def create_farm_cost(
    payload: CreateCostEntryRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> CostEntrySchema:
    return economics_service.create_cost_entry(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/costs/{cost_id}",
    response_model=CostEntrySchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update an operational cost entry",
)
def update_cost_entry(
    payload: UpdateCostEntryRequest,
    request: Request,
    ctx: AuthorizedCostEntryContext = Depends(
        require_cost_entry_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> CostEntrySchema:
    return economics_service.update_cost_entry(
        session,
        cost=ctx.cost,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/costs/{cost_id}",
    response_model=ArchiveResourceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive an operational cost entry",
)
def delete_cost_entry(
    request: Request,
    ctx: AuthorizedCostEntryContext = Depends(
        require_cost_entry_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveResourceResponse:
    return economics_service.archive_cost_entry(
        session,
        cost=ctx.cost,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


# ---------------------------------------------------------------------------
# Harvest Records & Economics Summary
# ---------------------------------------------------------------------------


@router.get(
    "/parcels/{parcel_id}/harvests",
    response_model=HarvestRecordListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List harvest records for a parcel",
)
def list_parcel_harvests(
    season_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> HarvestRecordListResponse:
    return economics_service.list_parcel_harvests(
        session,
        parcel=ctx.parcel,
        season_id=season_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/farms/{farm_id}/harvests",
    response_model=HarvestRecordListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List harvest records across a farm",
)
def list_farm_harvests(
    parcel_id: uuid.UUID | None = Query(default=None),
    season_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> HarvestRecordListResponse:
    return economics_service.list_farm_harvests(
        session,
        farm_id=ctx.farm.id,
        parcel_id=parcel_id,
        season_id=season_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/parcels/{parcel_id}/harvests",
    status_code=status.HTTP_201_CREATED,
    response_model=HarvestRecordSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Record a parcel harvest with moisture adjustment, yield, revenue, and PHI warning check",
)
def create_parcel_harvest(
    payload: CreateHarvestRecordRequest,
    request: Request,
    ctx: AuthorizedParcelContext = Depends(require_parcel_permission(FarmPermission.PARCEL_WRITE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> HarvestRecordSchema:
    return economics_service.create_harvest_record(
        session,
        parcel=ctx.parcel,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/harvests/{harvest_id}",
    response_model=ArchiveResourceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a harvest record",
)
def delete_harvest_record(
    request: Request,
    ctx: AuthorizedHarvestRecordContext = Depends(
        require_harvest_record_permission(FarmPermission.PARCEL_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveResourceResponse:
    return economics_service.archive_harvest_record(
        session,
        harvest=ctx.harvest,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/farms/{farm_id}/economics",
    response_model=FarmEconomicsResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Return currency-isolated farm or parcel economics ledger summary",
)
def get_farm_economics(
    parcel_id: uuid.UUID | None = Query(default=None),
    season_year: int | None = Query(default=None, ge=1900, le=2200),
    season_id: uuid.UUID | None = Query(default=None),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> FarmEconomicsResponse:
    return economics_service.get_farm_economics_summary(
        session,
        farm=ctx.farm,
        parcel_id=parcel_id,
        season_id=season_id,
        season_year=season_year,
    )
