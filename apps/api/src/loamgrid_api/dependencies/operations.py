# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.deps import get_db_session
from loamgrid_api.errors import AppError
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import Parcel


@dataclass(frozen=True, slots=True)
class AuthorizedCatalogItemContext:
    """Verified input catalog item, parent farm, active membership, and user."""

    item: InputCatalogItem
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedInventoryLotContext:
    """Verified inventory lot, parent catalog item, farm, active membership, and user."""

    lot: InventoryLot
    item: InputCatalogItem
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedApplicationLogContext:
    """Verified application log, parent parcel, farm, active membership, and user."""

    application: ApplicationLog
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedCostEntryContext:
    """Verified cost entry, parent farm, active membership, and user."""

    cost: CostEntry
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedHarvestRecordContext:
    """Verified harvest record, parent parcel, farm, active membership, and user."""

    harvest: HarvestRecord
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


def require_catalog_item_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedCatalogItemContext]:
    """Resolve input catalog item by ID, verify non-archived, and enforce BOLA."""

    def _dependency(
        item_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedCatalogItemContext:
        item = session.get(InputCatalogItem, item_id)
        if item is None or item.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Input catalog item not found.",
            )
        farm, membership = authorize_farm_access(session, user.id, item.farm_id, permission)
        return AuthorizedCatalogItemContext(
            item=item,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_inventory_lot_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedInventoryLotContext]:
    """Resolve inventory lot by ID, verify non-archived, and enforce BOLA."""

    def _dependency(
        lot_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedInventoryLotContext:
        lot = session.get(InventoryLot, lot_id)
        if lot is None or lot.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Inventory lot not found.",
            )
        item = session.get(InputCatalogItem, lot.input_item_id)
        if item is None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Input catalog item not found.",
            )
        farm, membership = authorize_farm_access(session, user.id, lot.farm_id, permission)
        return AuthorizedInventoryLotContext(
            lot=lot,
            item=item,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_application_log_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedApplicationLogContext]:
    """Resolve application log and parent parcel, verify non-archived, and enforce BOLA."""

    def _dependency(
        application_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedApplicationLogContext:
        application = session.get(ApplicationLog, application_id)
        if application is None or application.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Application log not found.",
            )
        parcel = session.get(Parcel, application.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedApplicationLogContext(
            application=application,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_cost_entry_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedCostEntryContext]:
    """Resolve cost entry by ID, verify non-archived, and enforce BOLA."""

    def _dependency(
        cost_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedCostEntryContext:
        cost = session.get(CostEntry, cost_id)
        if cost is None or cost.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Cost entry not found.")
        farm, membership = authorize_farm_access(session, user.id, cost.farm_id, permission)
        return AuthorizedCostEntryContext(
            cost=cost,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_harvest_record_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedHarvestRecordContext]:
    """Resolve harvest record and parent parcel, verify non-archived, and enforce BOLA."""

    def _dependency(
        harvest_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedHarvestRecordContext:
        harvest = session.get(HarvestRecord, harvest_id)
        if harvest is None or harvest.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Harvest record not found.",
            )
        parcel = session.get(Parcel, harvest.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedHarvestRecordContext(
            harvest=harvest,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency
