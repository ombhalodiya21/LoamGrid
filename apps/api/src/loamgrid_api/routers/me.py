# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import get_current_user
from loamgrid_api.dependencies.rate_limit import get_client_ip
from loamgrid_api.deps import get_db_session
from loamgrid_api.schemas.me import UpdateProfileRequest, UserProfileResponse
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1/me", tags=["profile"])


def _to_profile_response(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        email_verified_at=user.email_verified_at,
        preferred_units=user.preferred_units,
        currency_code=user.currency_code,
        locale=user.locale,
        created_at=user.created_at,
    )


@router.get(
    "",
    response_model=UserProfileResponse,
    responses={401: {"model": ErrorEnvelope}},
    summary="Return the authenticated user's profile and unit preferences",
)
def get_me(user: User = Depends(get_current_user)) -> UserProfileResponse:
    return _to_profile_response(user)


@router.patch(
    "",
    response_model=UserProfileResponse,
    responses={
        401: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update display name, measurement units, currency code, or locale",
)
def update_me(
    payload: UpdateProfileRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db_session),
) -> UserProfileResponse:
    updated_fields: list[str] = []

    if payload.display_name is not None and payload.display_name != user.display_name:
        user.display_name = payload.display_name
        updated_fields.append("display_name")

    if payload.preferred_units is not None and payload.preferred_units != user.preferred_units:
        user.preferred_units = payload.preferred_units
        updated_fields.append("preferred_units")

    if payload.currency_code is not None and payload.currency_code != user.currency_code:
        user.currency_code = payload.currency_code
        updated_fields.append("currency_code")

    if payload.locale is not None and payload.locale != user.locale:
        user.locale = payload.locale
        updated_fields.append("locale")

    if updated_fields:
        record_audit_event(
            session,
            actor_user_id=user.id,
            action="profile.update",
            resource_type="user",
            resource_id=str(user.id),
            request_id=str(getattr(request.state, "request_id", "unknown")),
            ip_address=get_client_ip(request),
            detail={"updated_fields": updated_fields},
        )
        session.commit()
        session.refresh(user)

    return _to_profile_response(user)
