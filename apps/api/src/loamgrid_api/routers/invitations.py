# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import get_optional_current_user, require_verified_user
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session
from loamgrid_api.schemas.invitations import (
    AcceptInvitationRequest,
    AcceptInvitationResponse,
    InvitationPreviewResponse,
)
from loamgrid_api.services import invitation_service
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1/invitations", tags=["invitations"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/preview",
    response_model=InvitationPreviewResponse,
    responses={
        401: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Read-only scanner-safe preview of a cooperative invitation token",
)
def preview_invitation(
    request: Request,
    token: str = Query(min_length=1, max_length=256),
    current_user: User | None = Depends(get_optional_current_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> InvitationPreviewResponse:
    enforce_rate_limit(
        request=request,
        scope="invitations.preview",
        limit=30,
        window_seconds=60,
        settings=settings,
    )
    return invitation_service.preview_invitation(
        session,
        raw_token=token,
        current_user=current_user,
    )


@router.post(
    "/accept",
    response_model=AcceptInvitationResponse,
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Accept a single-use cooperative invitation as the invited verified user",
)
def accept_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    current_user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AcceptInvitationResponse:
    enforce_rate_limit(
        request=request,
        scope="invitations.accept",
        limit=15,
        window_seconds=300,
        email=current_user.email,
        settings=settings,
    )
    return invitation_service.accept_invitation(
        session,
        raw_token=payload.token,
        current_user=current_user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
