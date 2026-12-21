# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.deps import get_db_session
from loamgrid_api.errors import AppError
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmRole, MembershipStatus


class FarmPermission(str, Enum):
    """Granular farm-scoped RBAC permissions verified on REST and WebSocket routes."""

    FARM_READ = "farm_read"
    ANALYSIS_TRIGGER = "analysis_trigger"
    EXPORT_CREATE = "export_create"
    OPERATIONS_WRITE = "operations_write"
    PARCEL_WRITE = "parcel_write"
    FARM_MANAGE = "farm_manage"


PERMISSION_ROLES: dict[FarmPermission, frozenset[FarmRole]] = {
    FarmPermission.FARM_READ: frozenset(
        {FarmRole.ADMIN, FarmRole.FARMER, FarmRole.AGRONOMIST, FarmRole.RESEARCHER}
    ),
    FarmPermission.ANALYSIS_TRIGGER: frozenset(
        {FarmRole.ADMIN, FarmRole.FARMER, FarmRole.AGRONOMIST, FarmRole.RESEARCHER}
    ),
    FarmPermission.EXPORT_CREATE: frozenset(
        {FarmRole.ADMIN, FarmRole.FARMER, FarmRole.AGRONOMIST, FarmRole.RESEARCHER}
    ),
    FarmPermission.OPERATIONS_WRITE: frozenset(
        {FarmRole.ADMIN, FarmRole.FARMER, FarmRole.AGRONOMIST}
    ),
    FarmPermission.PARCEL_WRITE: frozenset({FarmRole.ADMIN, FarmRole.FARMER}),
    FarmPermission.FARM_MANAGE: frozenset({FarmRole.ADMIN}),
}


@dataclass(frozen=True, slots=True)
class AuthorizedFarmContext:
    """Verified farm tenant, active membership, and authenticated user."""

    farm: Farm
    membership: FarmMembership
    user: User


def authorize_farm_access(
    db: Session,
    user_id: uuid.UUID,
    farm_id: uuid.UUID,
    permission: FarmPermission,
) -> tuple[Farm, FarmMembership]:
    """Verify farm existence, active membership, and role permission (REST & WebSocket)."""
    farm = db.get(Farm, farm_id)
    if farm is None or farm.archived_at is not None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Farm not found.",
        )

    membership = db.execute(
        select(FarmMembership).where(
            FarmMembership.farm_id == farm.id,
            FarmMembership.user_id == user_id,
        )
    ).scalar_one_or_none()

    if membership is None or membership.status != MembershipStatus.ACTIVE:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="You do not have active membership for this farm.",
        )

    allowed_roles = PERMISSION_ROLES[permission]
    if membership.role not in allowed_roles:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Your farm role does not permit this action.",
        )

    return farm, membership


def require_farm_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedFarmContext]:
    """Build a FastAPI dependency enforcing verified-user BOLA authorization for a farm."""

    def _dependency(
        farm_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedFarmContext:
        farm, membership = authorize_farm_access(session, user.id, farm_id, permission)
        return AuthorizedFarmContext(farm=farm, membership=membership, user=user)

    return _dependency
