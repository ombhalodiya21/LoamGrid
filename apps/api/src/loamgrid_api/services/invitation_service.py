# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.farms import CreateInvitationRequest
from loamgrid_api.schemas.invitations import (
    AcceptInvitationResponse,
    FarmInvitationListResponse,
    FarmInvitationSummary,
    InvitationPreviewResponse,
    InvitationStatus,
    RevokeInvitationResponse,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.email_templates import build_farm_invitation_email
from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import (
    Farm,
    FarmInvitation,
    FarmMembership,
    MembershipStatus,
)
from loamgrid_core.security import (
    generate_opaque_token,
    hash_opaque_token,
    normalize_email,
)

logger = logging.getLogger(__name__)


def mask_email(email: str) -> str:
    """Mask an email address for unauthenticated invitation previews (e.g. a***@example.com)."""
    normalized = normalize_email(email)
    local, sep, domain = normalized.partition("@")
    if not sep or not domain:
        return "***"
    first_char = local[0] if local else "*"
    return f"{first_char}***@{domain}"


def _compute_invitation_status(
    invitation: FarmInvitation,
    *,
    now: datetime,
) -> InvitationStatus:
    if invitation.accepted_at is not None:
        return "accepted"
    if invitation.revoked_at is not None:
        return "revoked"
    if invitation.expires_at <= now:
        return "expired"
    return "pending"


def _to_invitation_summary(
    invitation: FarmInvitation,
    *,
    inviter_name: str | None,
    now: datetime,
) -> FarmInvitationSummary:
    return FarmInvitationSummary(
        id=invitation.id,
        farm_id=invitation.farm_id,
        invited_email=invitation.invited_email,
        role=invitation.role,
        status=_compute_invitation_status(invitation, now=now),
        invited_by_user_id=invitation.invited_by_user_id,
        invited_by_name=inviter_name,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        revoked_at=invitation.revoked_at,
        created_at=invitation.created_at,
    )


def list_farm_invitations(
    db: Session,
    *,
    farm: Farm,
    limit: int,
    offset: int,
) -> FarmInvitationListResponse:
    """List paginated cooperative invitations for an authorized farm."""
    now = datetime.now(UTC)
    total = int(
        db.execute(
            select(func.count(FarmInvitation.id)).where(FarmInvitation.farm_id == farm.id)
        ).scalar_one()
        or 0
    )

    rows = db.execute(
        select(FarmInvitation, User.display_name)
        .outerjoin(User, User.id == FarmInvitation.invited_by_user_id)
        .where(FarmInvitation.farm_id == farm.id)
        .order_by(FarmInvitation.created_at.desc(), FarmInvitation.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        _to_invitation_summary(inv, inviter_name=inviter_name, now=now)
        for inv, inviter_name in rows
    ]
    return FarmInvitationListResponse(items=items, total=total, limit=limit, offset=offset)


def create_invitation(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateInvitationRequest,
    email_adapter: EmailAdapter,
    settings: Settings,
    request_id: str,
    ip_address: str,
) -> FarmInvitationSummary:
    """Create a single-use cooperative invitation, revoking any prior pending invite for that email."""
    invited_email = normalize_email(str(payload.email))

    existing_active = db.execute(
        select(FarmMembership)
        .join(User, User.id == FarmMembership.user_id)
        .where(
            FarmMembership.farm_id == farm.id,
            User.email == invited_email,
            FarmMembership.status == MembershipStatus.ACTIVE,
        )
    ).scalar_one_or_none()
    if existing_active is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="This email already belongs to an active member of the farm.",
        )

    now = datetime.now(UTC)
    db.execute(
        update(FarmInvitation)
        .where(
            FarmInvitation.farm_id == farm.id,
            FarmInvitation.invited_email == invited_email,
            FarmInvitation.accepted_at.is_(None),
            FarmInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    raw_token = generate_opaque_token()
    invitation = FarmInvitation(
        farm_id=farm.id,
        invited_by_user_id=actor.id,
        invited_email=invited_email,
        role=payload.role,
        token_hash=hash_opaque_token(raw_token),
        expires_at=now + timedelta(days=settings.FARM_INVITATION_TTL_DAYS),
    )
    db.add(invitation)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="farm.invitation.create",
        resource_type="farm_invitation",
        resource_id=str(invitation.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "role": payload.role.value,
            "email_domain": invited_email.split("@", 1)[-1],
        },
    )

    accept_url = f"{settings.WEB_BASE_URL}/invitations/accept?token={raw_token}"
    message = build_farm_invitation_email(
        to_email=invited_email,
        farm_name=farm.name,
        inviter_name=actor.display_name,
        role=payload.role.value,
        accept_url=accept_url,
        ttl_days=settings.FARM_INVITATION_TTL_DAYS,
    )

    try:
        email_adapter.send(message)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning(
            "Farm invitation email delivery failed (%s)",
            type(exc).__name__,
        )
        raise AppError(
            status_code=503,
            code="provider_unavailable",
            message="Unable to deliver invitation email right now. Try again shortly.",
        ) from exc

    db.commit()
    db.refresh(invitation)

    return _to_invitation_summary(invitation, inviter_name=actor.display_name, now=now)


def revoke_invitation(
    db: Session,
    *,
    farm: Farm,
    invitation_id: uuid.UUID,
    actor: User,
    request_id: str,
    ip_address: str,
) -> RevokeInvitationResponse:
    """Revoke a pending farm invitation."""
    invitation = db.execute(
        select(FarmInvitation).where(
            FarmInvitation.id == invitation_id,
            FarmInvitation.farm_id == farm.id,
        )
    ).scalar_one_or_none()
    if invitation is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Invitation not found.",
        )

    if invitation.accepted_at is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Accepted invitations cannot be revoked.",
        )

    if invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(UTC)
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="farm.invitation.revoke",
            resource_type="farm_invitation",
            resource_id=str(invitation.id),
            request_id=request_id,
            ip_address=ip_address,
        )
        db.commit()

    return RevokeInvitationResponse(id=invitation.id, farm_id=farm.id)


def preview_invitation(
    db: Session,
    *,
    raw_token: str,
    current_user: User | None,
) -> InvitationPreviewResponse:
    """Read-only scanner-safe preview returning masked email and invitation state."""
    cleaned = raw_token.strip()
    if len(cleaned) < 16:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Invitation not found.",
        )

    token_digest = hash_opaque_token(cleaned)
    row = db.execute(
        select(FarmInvitation, Farm, User.display_name)
        .join(Farm, Farm.id == FarmInvitation.farm_id)
        .outerjoin(User, User.id == FarmInvitation.invited_by_user_id)
        .where(FarmInvitation.token_hash == token_digest)
    ).one_or_none()

    if row is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Invitation not found.",
        )

    invitation, farm, inviter_name = row
    if farm.archived_at is not None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Invitation not found.",
        )

    now = datetime.now(UTC)
    inv_status = _compute_invitation_status(invitation, now=now)
    email_matches: bool | None = None
    if current_user is not None:
        email_matches = (
            normalize_email(current_user.email) == normalize_email(invitation.invited_email)
        )

    return InvitationPreviewResponse(
        farm_id=farm.id,
        farm_name=farm.name,
        role=invitation.role,
        inviter_display_name=inviter_name,
        invited_email_masked=mask_email(invitation.invited_email),
        expires_at=invitation.expires_at,
        status=inv_status,
        email_matches=email_matches,
    )


def accept_invitation(
    db: Session,
    *,
    raw_token: str,
    current_user: User,
    request_id: str,
    ip_address: str,
) -> AcceptInvitationResponse:
    """Validate single-use invitation token, enforce email binding, and upsert membership."""
    now = datetime.now(UTC)
    token_digest = hash_opaque_token(raw_token.strip())
    invitation = (
        db.execute(
            select(FarmInvitation)
            .where(FarmInvitation.token_hash == token_digest)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )

    if invitation is None:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Invitation token is invalid.",
            details={"reason": "token_invalid"},
        )

    farm = (
        db.execute(
            select(Farm)
            .where(Farm.id == invitation.farm_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if farm is None or farm.archived_at is not None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Farm not found.",
        )

    if invitation.accepted_at is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Invitation has already been accepted.",
            details={"reason": "invitation_accepted"},
        )

    if invitation.revoked_at is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Invitation has been revoked.",
            details={"reason": "invitation_revoked"},
        )

    if invitation.expires_at <= now:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Invitation has expired.",
            details={"reason": "invitation_expired"},
        )

    if normalize_email(current_user.email) != normalize_email(invitation.invited_email):
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Sign in with the invited email address to accept this invitation.",
            details={"reason": "email_mismatch"},
        )

    invitation.accepted_at = now
    membership = db.execute(
        select(FarmMembership).where(
            FarmMembership.farm_id == farm.id,
            FarmMembership.user_id == current_user.id,
        )
    ).scalar_one_or_none()

    if membership is None:
        membership = FarmMembership(
            farm_id=farm.id,
            user_id=current_user.id,
            role=invitation.role,
            status=MembershipStatus.ACTIVE,
        )
        db.add(membership)
    else:
        membership.role = invitation.role
        membership.status = MembershipStatus.ACTIVE

    db.flush()

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        farm_id=farm.id,
        action="farm.invitation.accept",
        resource_type="farm_invitation",
        resource_id=str(invitation.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"role": invitation.role.value, "membership_id": str(membership.id)},
    )
    db.commit()

    return AcceptInvitationResponse(
        farm_id=farm.id,
        farm_name=farm.name,
        role=invitation.role,
        membership_id=membership.id,
    )
