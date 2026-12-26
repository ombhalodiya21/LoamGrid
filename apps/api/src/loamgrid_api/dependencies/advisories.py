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
from loamgrid_core.models.advisories import Advisory, FieldTask
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership


@dataclass(frozen=True, slots=True)
class AuthorizedAdvisoryContext:
    """Verified advisory, parent farm, active membership, and authenticated user."""

    advisory: Advisory
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedFieldTaskContext:
    """Verified field task, parent farm, active membership, and authenticated user."""

    task: FieldTask
    farm: Farm
    membership: FarmMembership
    user: User


def require_advisory_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedAdvisoryContext]:
    """Resolve advisory by ID and enforce BOLA permission on its parent farm."""

    def _dependency(
        advisory_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedAdvisoryContext:
        advisory = session.get(Advisory, advisory_id)
        if advisory is None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Advisory not found.",
            )
        farm, membership = authorize_farm_access(session, user.id, advisory.farm_id, permission)
        return AuthorizedAdvisoryContext(
            advisory=advisory,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_task_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedFieldTaskContext]:
    """Resolve non-archived field task by ID and enforce BOLA permission on its parent farm."""

    def _dependency(
        task_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedFieldTaskContext:
        task = session.get(FieldTask, task_id)
        if task is None or task.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Field task not found.",
            )
        farm, membership = authorize_farm_access(session, user.id, task.farm_id, permission)
        return AuthorizedFieldTaskContext(
            task=task,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency
