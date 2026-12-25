# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import (
    AuthorizedFarmContext,
    FarmPermission,
    require_farm_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_email_adapter
from loamgrid_api.routers.ws import get_ws_broker
from loamgrid_api.schemas.farms import (
    ArchiveFarmResponse,
    CreateFarmRequest,
    CreateInvitationRequest,
    FarmListResponse,
    FarmMemberListResponse,
    FarmMemberSummary,
    FarmQuotaStatusResponse,
    FarmSummary,
    RemoveMemberResponse,
    TransferOwnershipRequest,
    UpdateFarmRequest,
    UpdateMemberRequest,
)
from loamgrid_api.schemas.invitations import (
    FarmInvitationListResponse,
    FarmInvitationSummary,
    RevokeInvitationResponse,
)
from loamgrid_api.services import farm_service, invitation_service
from loamgrid_api.services.quota_service import QuotaService
from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1/farms", tags=["farms"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "",
    response_model=FarmListResponse,
    responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}},
    summary="List authorized non-archived farms for the verified user",
)
def list_farms(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
) -> FarmListResponse:
    return farm_service.list_user_farms(session, user=user, limit=limit, offset=offset)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=FarmSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a new farm with initial admin membership and default resource quotas",
)
def create_farm(
    payload: CreateFarmRequest,
    request: Request,
    user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FarmSummary:
    return farm_service.create_farm(
        session,
        user=user,
        payload=payload,
        settings=settings,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/{farm_id}",
    response_model=FarmSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get details for an authorized farm",
)
def get_farm(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> FarmSummary:
    return farm_service.get_farm_detail(session, farm=ctx.farm, membership=ctx.membership)


@router.patch(
    "/{farm_id}",
    response_model=FarmSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update farm name, country, timezone, or default location",
)
def update_farm(
    payload: UpdateFarmRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FarmSummary:
    return farm_service.update_farm(
        session,
        farm=ctx.farm,
        membership=ctx.membership,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/{farm_id}",
    response_model=ArchiveFarmResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a farm and revoke all pending invitations",
)
def archive_farm(
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveFarmResponse:
    return farm_service.archive_farm(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        ws_broker=get_ws_broker(request),
    )


@router.get(
    "/{farm_id}/members",
    response_model=FarmMemberListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List paginated members of an authorized farm",
)
def list_farm_members(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> FarmMemberListResponse:
    return farm_service.list_farm_members(
        session,
        farm=ctx.farm,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/{farm_id}/members/{member_id}",
    response_model=FarmMemberSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a farm member's role or status",
)
def update_farm_member(
    member_id: uuid.UUID,
    payload: UpdateMemberRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FarmMemberSummary:
    return farm_service.update_member(
        session,
        farm=ctx.farm,
        member_id=member_id,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        ws_broker=get_ws_broker(request),
    )


@router.delete(
    "/{farm_id}/members/{member_id}",
    response_model=RemoveMemberResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
    },
    summary="Remove a farm member (admin) or leave voluntarily (self-leave)",
)
def remove_farm_member(
    member_id: uuid.UUID,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> RemoveMemberResponse:
    return farm_service.remove_member(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        actor_membership=ctx.membership,
        member_id=member_id,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        ws_broker=get_ws_broker(request),
    )


@router.post(
    "/{farm_id}/transfer-ownership",
    response_model=FarmSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Transfer farm ownership atomically to an active verified member",
)
def transfer_farm_ownership(
    payload: TransferOwnershipRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FarmSummary:
    return farm_service.transfer_ownership(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        actor_membership=ctx.membership,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/{farm_id}/invitations",
    response_model=FarmInvitationListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List cooperative invitations for a farm",
)
def list_farm_invitations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
) -> FarmInvitationListResponse:
    return invitation_service.list_farm_invitations(
        session,
        farm=ctx.farm,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{farm_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    response_model=FarmInvitationSummary,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
    summary="Send a single-use expiring cooperative invitation email",
)
def create_farm_invitation(
    payload: CreateInvitationRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    email_adapter: EmailAdapter = Depends(get_email_adapter),
    settings: Settings = Depends(get_app_settings),
) -> FarmInvitationSummary:
    enforce_rate_limit(
        request=request,
        scope=f"farm.invitation.create:{ctx.farm.id}",
        limit=20,
        window_seconds=300,
        email=str(payload.email),
        settings=settings,
    )
    return invitation_service.create_invitation(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        email_adapter=email_adapter,
        settings=settings,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/{farm_id}/invitations/{invitation_id}",
    response_model=RevokeInvitationResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
    },
    summary="Revoke a pending cooperative invitation",
)
def revoke_farm_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> RevokeInvitationResponse:
    return invitation_service.revoke_invitation(
        session,
        farm=ctx.farm,
        invitation_id=invitation_id,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/{farm_id}/quotas",
    response_model=FarmQuotaStatusResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Return resource quota ceilings and live usage counts for a farm",
)
def get_farm_quotas(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> FarmQuotaStatusResponse:
    return QuotaService.get_quota_status(session, ctx.farm.id)
