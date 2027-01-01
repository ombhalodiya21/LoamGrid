# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
import struct
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from loamgrid_api.services.ws_broker import WebSocketBroker

from geoalchemy2 import WKBElement, WKTElement
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.farms import (
    ArchiveFarmResponse,
    CreateFarmRequest,
    FarmListResponse,
    FarmLocationPoint,
    FarmMemberListResponse,
    FarmMemberSummary,
    FarmQuotaLimits,
    FarmSummary,
    RemoveMemberResponse,
    TransferOwnershipRequest,
    UpdateFarmRequest,
    UpdateMemberRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.benchmarks.aggregator import recompute_cooperative_benchmarks
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import (
    DigestFrequency,
    FieldTask,
    NotificationPreference,
    TaskStatus,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.benchmarks import BenchmarkOptIn
from loamgrid_core.models.farms import (
    Farm,
    FarmInvitation,
    FarmMembership,
    FarmQuota,
    FarmRole,
    MembershipStatus,
)

_WKT_POINT_RE = re.compile(
    r"POINT\s*\(\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s+"
    r"([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*\)",
    re.IGNORECASE,
)


def _point_to_wkt(point: FarmLocationPoint | None) -> WKTElement | None:
    if point is None:
        return None
    return WKTElement(f"POINT({point.lon} {point.lat})", srid=4326)


def _decode_wkb_point(raw: bytes) -> FarmLocationPoint | None:
    if len(raw) < 21:
        return None
    endian = "<" if raw[0] == 1 else ">"
    geom_type = struct.unpack(f"{endian}I", raw[1:5])[0]
    has_srid = bool(geom_type & 0x20000000)
    offset = 9 if has_srid else 5
    if len(raw) < offset + 16:
        return None
    lon, lat = struct.unpack(f"{endian}dd", raw[offset : offset + 16])
    return FarmLocationPoint(lon=float(lon), lat=float(lat))


def parse_point_element(element: WKBElement | None) -> FarmLocationPoint | None:
    """Extract (lon, lat) from a GeoAlchemy2 WKB/EWKT Point without C-extension deps."""
    if element is None:
        return None
    data = element.data
    if isinstance(data, (bytes, bytearray, memoryview)):
        return _decode_wkb_point(bytes(data))
    if isinstance(data, str):
        match = _WKT_POINT_RE.search(data)
        if match:
            return FarmLocationPoint(lon=float(match.group(1)), lat=float(match.group(2)))
        try:
            return _decode_wkb_point(bytes.fromhex(data))
        except ValueError:
            return None
    return None


def _to_quota_limits(quota: FarmQuota) -> FarmQuotaLimits:
    return FarmQuotaLimits(
        max_parcels=quota.max_parcels,
        max_parcel_area_ha=quota.max_parcel_area_ha,
        max_total_area_ha=quota.max_total_area_ha,
        max_daily_stac_jobs=quota.max_daily_stac_jobs,
        max_storage_mb=quota.max_storage_mb,
    )


def _build_farm_summary(
    db: Session,
    *,
    farm: Farm,
    membership: FarmMembership,
    quota: FarmQuota | None = None,
    member_count: int | None = None,
) -> FarmSummary:
    resolved_quota = quota or db.execute(
        select(FarmQuota).where(FarmQuota.farm_id == farm.id)
    ).scalar_one()
    resolved_count = (
        member_count
        if member_count is not None
        else int(
            db.execute(
                select(func.count(FarmMembership.id)).where(
                    FarmMembership.farm_id == farm.id,
                    FarmMembership.status == MembershipStatus.ACTIVE,
                )
            ).scalar_one()
            or 0
        )
    )
    return FarmSummary(
        id=farm.id,
        name=farm.name,
        country_code=farm.country_code,
        timezone=farm.timezone,
        default_location=parse_point_element(farm.default_location),
        owner_user_id=farm.owner_user_id,
        my_role=membership.role,
        member_count=resolved_count,
        quotas=_to_quota_limits(resolved_quota),
        created_at=farm.created_at,
        updated_at=farm.updated_at,
    )


def create_farm(
    db: Session,
    *,
    user: User,
    payload: CreateFarmRequest,
    settings: Settings,
    request_id: str,
    ip_address: str,
) -> FarmSummary:
    """Create a farm with initial admin membership, default quotas, and audit event."""
    farm = Farm(
        name=payload.name,
        country_code=payload.country_code,
        timezone=payload.timezone,
        default_location=_point_to_wkt(payload.default_location),
        owner_user_id=user.id,
    )
    db.add(farm)
    db.flush()

    membership = FarmMembership(
        farm_id=farm.id,
        user_id=user.id,
        role=FarmRole.ADMIN,
        status=MembershipStatus.ACTIVE,
    )
    quota = FarmQuota(
        farm_id=farm.id,
        max_parcels=settings.DEFAULT_MAX_PARCELS_PER_FARM,
        max_parcel_area_ha=settings.DEFAULT_MAX_PARCEL_AREA_HA,
        max_total_area_ha=settings.DEFAULT_MAX_TOTAL_AREA_HA,
        max_daily_stac_jobs=settings.DEFAULT_MAX_DAILY_STAC_JOBS,
        max_storage_mb=settings.DEFAULT_MAX_STORAGE_MB,
    )
    db.add(membership)
    db.add(quota)

    record_audit_event(
        db,
        actor_user_id=user.id,
        farm_id=farm.id,
        action="farm.create",
        resource_type="farm",
        resource_id=str(farm.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"country_code": farm.country_code, "timezone": farm.timezone},
    )
    db.commit()
    db.refresh(farm)
    db.refresh(membership)
    db.refresh(quota)

    return _build_farm_summary(
        db,
        farm=farm,
        membership=membership,
        quota=quota,
        member_count=1,
    )


def list_user_farms(
    db: Session,
    *,
    user: User,
    limit: int,
    offset: int,
) -> FarmListResponse:
    """List paginated active non-archived farms for the authenticated user."""
    base_filter = (
        Farm.archived_at.is_(None),
        FarmMembership.user_id == user.id,
        FarmMembership.status == MembershipStatus.ACTIVE,
    )
    total = int(
        db.execute(
            select(func.count(Farm.id))
            .join(FarmMembership, FarmMembership.farm_id == Farm.id)
            .where(*base_filter)
        ).scalar_one()
        or 0
    )

    rows = db.execute(
        select(Farm, FarmMembership, FarmQuota)
        .join(FarmMembership, FarmMembership.farm_id == Farm.id)
        .join(FarmQuota, FarmQuota.farm_id == Farm.id)
        .where(*base_filter)
        .order_by(Farm.created_at.desc(), Farm.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()

    farm_ids = [farm.id for farm, _m, _q in rows]
    counts_by_farm: dict[uuid.UUID, int] = {}
    if farm_ids:
        count_rows = db.execute(
            select(FarmMembership.farm_id, func.count(FarmMembership.id))
            .where(
                FarmMembership.farm_id.in_(farm_ids),
                FarmMembership.status == MembershipStatus.ACTIVE,
            )
            .group_by(FarmMembership.farm_id)
        ).all()
        counts_by_farm = {fid: int(cnt) for fid, cnt in count_rows}

    items = [
        _build_farm_summary(
            db,
            farm=farm,
            membership=membership,
            quota=quota,
            member_count=counts_by_farm.get(farm.id, 1),
        )
        for farm, membership, quota in rows
    ]
    return FarmListResponse(items=items, total=total, limit=limit, offset=offset)


def get_farm_detail(
    db: Session,
    *,
    farm: Farm,
    membership: FarmMembership,
) -> FarmSummary:
    """Return authorized farm details."""
    return _build_farm_summary(db, farm=farm, membership=membership)


def _lock_farm_row(db: Session, farm_id: uuid.UUID) -> Farm:
    """Acquire a Postgres row lock on the active parent farm row before mutating state."""
    farm = (
        db.execute(
            select(Farm)
            .where(Farm.id == farm_id, Farm.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if farm is None:
        raise AppError(status_code=404, code="not_found", message="Farm not found.")
    return farm


def update_farm(
    db: Session,
    *,
    farm: Farm,
    membership: FarmMembership,
    actor: User,
    payload: UpdateFarmRequest,
    request_id: str,
    ip_address: str,
) -> FarmSummary:
    """Update editable farm properties and record structured audit entry."""
    farm = _lock_farm_row(db, farm.id)
    updated_fields: list[str] = []

    if payload.name is not None and payload.name != farm.name:
        farm.name = payload.name
        updated_fields.append("name")

    if payload.country_code is not None and payload.country_code != farm.country_code:
        farm.country_code = payload.country_code
        updated_fields.append("country_code")

    if payload.timezone is not None and payload.timezone != farm.timezone:
        farm.timezone = payload.timezone
        updated_fields.append("timezone")

    if "default_location" in payload.model_fields_set:
        farm.default_location = _point_to_wkt(payload.default_location)  # type: ignore[assignment]
        updated_fields.append("default_location")

    if updated_fields:
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="farm.update",
            resource_type="farm",
            resource_id=str(farm.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={"updated_fields": updated_fields},
        )
        db.commit()
        db.refresh(farm)

    return _build_farm_summary(db, farm=farm, membership=membership)


def archive_farm(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
    ws_broker: WebSocketBroker | None = None,
) -> ArchiveFarmResponse:
    """Soft-archive a farm, revoke pending invitations, and wipe benchmark participation."""
    farm = _lock_farm_row(db, farm.id)
    now = datetime.now(UTC)
    farm.archived_at = now
    db.flush()

    member_user_ids = list(
        db.execute(
            select(FarmMembership.user_id).where(FarmMembership.farm_id == farm.id)
        )
        .scalars()
        .all()
    )

    db.execute(
        update(FarmInvitation)
        .where(
            FarmInvitation.farm_id == farm.id,
            FarmInvitation.accepted_at.is_(None),
            FarmInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    opt_in = (
        db.execute(
            select(BenchmarkOptIn)
            .where(BenchmarkOptIn.farm_id == farm.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if opt_in is not None and opt_in.is_opted_in:
        opt_in.is_opted_in = False
        opt_in.share_economics = False
        opt_in.revoked_by_user_id = actor.id
        opt_in.revoked_at = now
        opt_in.updated_at = now
        db.flush()
        recompute_res = recompute_cooperative_benchmarks(
            db,
            scope_country_codes=[farm.country_code],
        )
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="benchmark_opt_in.revoke_on_farm_archive",
            resource_type="benchmark_opt_in",
            resource_id=str(opt_in.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={
                "cohorts_published": recompute_res.cohorts_published,
                "cohorts_pruned": recompute_res.cohorts_pruned,
            },
        )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="farm.archive",
        resource_type="farm",
        resource_id=str(farm.id),
        request_id=request_id,
        ip_address=ip_address,
    )
    db.commit()

    if ws_broker is not None:
        for uid in member_user_ids:
            ws_broker.revoke_farm_subscriptions_sync(uid, farm.id)

    return ArchiveFarmResponse(id=farm.id, archived_at=now)


def _to_member_summary(
    member: FarmMembership,
    user: User,
    *,
    owner_user_id: uuid.UUID,
) -> FarmMemberSummary:
    return FarmMemberSummary(
        id=member.id,
        farm_id=member.farm_id,
        user_id=member.user_id,
        email=user.email,
        display_name=user.display_name,
        role=member.role,
        status=member.status,
        is_owner=member.user_id == owner_user_id,
        created_at=member.created_at,
        updated_at=member.updated_at,
    )


def list_farm_members(
    db: Session,
    *,
    farm: Farm,
    limit: int,
    offset: int,
) -> FarmMemberListResponse:
    """List paginated memberships for an authorized farm."""
    total = int(
        db.execute(
            select(func.count(FarmMembership.id)).where(FarmMembership.farm_id == farm.id)
        ).scalar_one()
        or 0
    )
    rows = db.execute(
        select(FarmMembership, User)
        .join(User, User.id == FarmMembership.user_id)
        .where(FarmMembership.farm_id == farm.id)
        .order_by(FarmMembership.created_at.asc(), FarmMembership.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        _to_member_summary(member, user, owner_user_id=farm.owner_user_id)
        for member, user in rows
    ]
    return FarmMemberListResponse(items=items, total=total, limit=limit, offset=offset)


def _revoke_member_operational_state(
    db: Session,
    *,
    farm_id: uuid.UUID,
    target_user_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    request_id: str,
    ip_address: str,
) -> None:
    """Turn off farm digest emails and unassign open/in-progress field tasks on member revoke."""
    db.execute(
        update(NotificationPreference)
        .where(
            NotificationPreference.farm_id == farm_id,
            NotificationPreference.user_id == target_user_id,
            NotificationPreference.digest_frequency != DigestFrequency.OFF,
        )
        .values(digest_frequency=DigestFrequency.OFF)
    )

    open_tasks = list(
        db.execute(
            select(FieldTask).where(
                FieldTask.farm_id == farm_id,
                FieldTask.archived_at.is_(None),
                FieldTask.assigned_to_user_id == target_user_id,
                FieldTask.status.in_([TaskStatus.TODO, TaskStatus.IN_PROGRESS]),
            )
        )
        .scalars()
        .all()
    )
    for task in open_tasks:
        task.assigned_to_user_id = None
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            farm_id=farm_id,
            action="field_task.unassign_on_member_revoke",
            resource_type="field_task",
            resource_id=str(task.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={"revoked_user_id": str(target_user_id), "task_status": task.status.value},
        )


def _active_admin_count(db: Session, farm_id: uuid.UUID) -> int:
    count = db.execute(
        select(func.count(FarmMembership.id)).where(
            FarmMembership.farm_id == farm_id,
            FarmMembership.role == FarmRole.ADMIN,
            FarmMembership.status == MembershipStatus.ACTIVE,
        )
    ).scalar_one()
    return int(count or 0)


def update_member(
    db: Session,
    *,
    farm: Farm,
    member_id: uuid.UUID,
    actor: User,
    payload: UpdateMemberRequest,
    request_id: str,
    ip_address: str,
    ws_broker: WebSocketBroker | None = None,
) -> FarmMemberSummary:
    """Update a farm member's role or status while guarding owner and final admin."""
    farm = _lock_farm_row(db, farm.id)
    row = (
        db.execute(
            select(FarmMembership, User)
            .join(User, User.id == FarmMembership.user_id)
            .where(
                FarmMembership.id == member_id,
                FarmMembership.farm_id == farm.id,
            )
            .execution_options(populate_existing=True)
        )
        .one_or_none()
    )
    if row is None:
        raise AppError(status_code=404, code="not_found", message="Farm member not found.")
    target_member, target_user = row

    next_role = payload.role if payload.role is not None else target_member.role
    next_status = payload.status if payload.status is not None else target_member.status

    if target_member.user_id == farm.owner_user_id and (
        next_role != FarmRole.ADMIN or next_status != MembershipStatus.ACTIVE
    ):
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Farm owner must transfer ownership before changing away from active admin.",
            details={"reason": "owner_must_transfer_before_leaving"},
        )

    was_active_admin = (
        target_member.role == FarmRole.ADMIN
        and target_member.status == MembershipStatus.ACTIVE
    )
    remains_active_admin = (
        next_role == FarmRole.ADMIN and next_status == MembershipStatus.ACTIVE
    )
    if was_active_admin and not remains_active_admin and _active_admin_count(db, farm.id) <= 1:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Cannot demote or suspend the last active admin of this farm.",
            details={"reason": "last_admin_cannot_be_removed"},
        )

    updated_fields: list[str] = []
    if payload.role is not None and payload.role != target_member.role:
        target_member.role = payload.role
        updated_fields.append("role")
    if payload.status is not None and payload.status != target_member.status:
        target_member.status = payload.status
        updated_fields.append("status")

    if updated_fields:
        if target_member.status != MembershipStatus.ACTIVE:
            _revoke_member_operational_state(
                db,
                farm_id=farm.id,
                target_user_id=target_member.user_id,
                actor_user_id=actor.id,
                request_id=request_id,
                ip_address=ip_address,
            )
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="farm.member.update",
            resource_type="farm_membership",
            resource_id=str(target_member.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={
                "target_user_id": str(target_member.user_id),
                "role": target_member.role.value,
                "status": target_member.status.value,
            },
        )
        db.commit()
        db.refresh(target_member)
        if ws_broker is not None and target_member.status != MembershipStatus.ACTIVE:
            ws_broker.revoke_farm_subscriptions_sync(target_member.user_id, farm.id)

    return _to_member_summary(target_member, target_user, owner_user_id=farm.owner_user_id)


def remove_member(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    actor_membership: FarmMembership,
    member_id: uuid.UUID,
    request_id: str,
    ip_address: str,
    ws_broker: WebSocketBroker | None = None,
) -> RemoveMemberResponse:
    """Remove a farm member (admin) or leave voluntarily (self-leave), protecting owner/last admin."""
    farm = _lock_farm_row(db, farm.id)
    locked_actor_membership = (
        db.execute(
            select(FarmMembership)
            .where(
                FarmMembership.id == actor_membership.id,
                FarmMembership.farm_id == farm.id,
                FarmMembership.user_id == actor.id,
            )
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if (
        locked_actor_membership is None
        or locked_actor_membership.status != MembershipStatus.ACTIVE
    ):
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="You do not have active membership for this farm.",
        )

    target_member = (
        db.execute(
            select(FarmMembership)
            .where(
                FarmMembership.id == member_id,
                FarmMembership.farm_id == farm.id,
            )
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if target_member is None:
        raise AppError(status_code=404, code="not_found", message="Farm member not found.")

    is_self = target_member.user_id == actor.id
    is_admin = locked_actor_membership.role == FarmRole.ADMIN
    if not is_admin and not is_self:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Only farm admins can remove other members.",
        )

    if target_member.user_id == farm.owner_user_id:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Farm owner must transfer ownership before leaving or being removed.",
            details={"reason": "owner_must_transfer_before_leaving"},
        )

    if (
        target_member.role == FarmRole.ADMIN
        and target_member.status == MembershipStatus.ACTIVE
        and _active_admin_count(db, farm.id) <= 1
    ):
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Cannot remove the last active admin of this farm.",
            details={"reason": "last_admin_cannot_be_removed"},
        )

    removed_id = target_member.id
    target_user_id = target_member.user_id
    db.delete(target_member)
    _revoke_member_operational_state(
        db,
        farm_id=farm.id,
        target_user_id=target_user_id,
        actor_user_id=actor.id,
        request_id=request_id,
        ip_address=ip_address,
    )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="farm.member.leave" if is_self else "farm.member.remove",
        resource_type="farm_membership",
        resource_id=str(removed_id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"target_user_id": str(target_user_id)},
    )
    db.commit()
    if ws_broker is not None:
        ws_broker.revoke_farm_subscriptions_sync(target_user_id, farm.id)

    return RemoveMemberResponse(id=removed_id, farm_id=farm.id)


def transfer_ownership(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    actor_membership: FarmMembership,
    payload: TransferOwnershipRequest,
    request_id: str,
    ip_address: str,
) -> FarmSummary:
    """Atomically transfer farm ownership to an active verified member and promote to admin."""
    farm = _lock_farm_row(db, farm.id)
    if actor.id != farm.owner_user_id:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Only the current farm owner can transfer ownership.",
        )

    if payload.new_owner_user_id == farm.owner_user_id:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Target user is already the farm owner.",
        )

    target_row = (
        db.execute(
            select(FarmMembership, User)
            .join(User, User.id == FarmMembership.user_id)
            .where(
                FarmMembership.farm_id == farm.id,
                FarmMembership.user_id == payload.new_owner_user_id,
            )
            .execution_options(populate_existing=True)
        )
        .one_or_none()
    )
    if target_row is None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Target user must be an active member of this farm before receiving ownership.",
        )
    target_membership, target_user = target_row

    if (
        target_membership.status != MembershipStatus.ACTIVE
        or not target_user.is_active
        or target_user.archived_at is not None
    ):
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Target user must have an active account and active farm membership.",
        )

    previous_owner_id = farm.owner_user_id
    farm.owner_user_id = target_user.id
    target_membership.role = FarmRole.ADMIN

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="farm.transfer_ownership",
        resource_type="farm",
        resource_id=str(farm.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "previous_owner_user_id": str(previous_owner_id),
            "new_owner_user_id": str(target_user.id),
        },
    )
    db.commit()
    db.refresh(farm)

    return _build_farm_summary(db, farm=farm, membership=actor_membership)
