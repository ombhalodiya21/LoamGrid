# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

import jwt
from fastapi import Depends
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.deps import get_db_session
from loamgrid_api.errors import AppError
from loamgrid_api.services.ws_broker import WsTicketStore
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.telemetry import Device
from loamgrid_core.security import create_ws_ticket, decode_ws_ticket


@dataclass(frozen=True, slots=True)
class AuthorizedDeviceContext:
    """Verified telemetry device, optional parcel, parent farm, membership, and user."""

    device: Device
    parcel: Parcel | None
    farm: Farm
    membership: FarmMembership
    user: User


def require_device_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedDeviceContext]:
    """Resolve active device by ID and enforce centralized farm BOLA permission."""

    def _dependency(
        device_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedDeviceContext:
        device = session.get(Device, device_id)
        if device is None or device.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Device not found.")
        farm, membership = authorize_farm_access(session, user.id, device.farm_id, permission)
        parcel: Parcel | None = None
        if device.parcel_id is not None:
            candidate = session.get(Parcel, device.parcel_id)
            if candidate is not None and candidate.archived_at is None:
                parcel = candidate
        return AuthorizedDeviceContext(
            device=device,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def issue_ws_ticket(*, user: User, settings: Settings) -> tuple[str, int]:
    """Issue a signed 60-second single-use WebSocket ticket for an authenticated user."""
    return create_ws_ticket(user_id=user.id, settings=settings, ttl_seconds=60)


def consume_ws_ticket(
    raw_ticket: str | None,
    *,
    db: Session,
    settings: Settings,
    ticket_store: WsTicketStore,
) -> User | None:
    """Validate and single-use consume a WS ticket, returning the active verified User or None."""
    if not raw_ticket or not raw_ticket.strip():
        return None
    try:
        payload = decode_ws_ticket(raw_ticket.strip(), settings=settings)
        user_id = uuid.UUID(str(payload["sub"]))
        jti = str(payload["jti"])
        exp_ts = float(payload["exp"])
    except (jwt.InvalidTokenError, ValueError, KeyError, TypeError):
        return None

    user = db.get(User, user_id)
    if (
        user is None
        or not user.is_active
        or user.archived_at is not None
        or user.email_verified_at is None
    ):
        return None

    if not ticket_store.consume_jti(jti, exp_ts):
        return None

    return user


def is_valid_ws_origin(origin: str | None, *, settings: Settings) -> bool:
    """Verify WebSocket Origin header against normalized CORS_ALLOW_ORIGINS when provided."""
    if origin is None:
        return True
    normalized = origin.strip().rstrip("/").lower()
    if not normalized:
        return False
    allowed = {item.strip().rstrip("/").lower() for item in settings.CORS_ALLOW_ORIGINS}
    return normalized in allowed
