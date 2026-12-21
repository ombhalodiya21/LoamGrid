# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import CITEXT, ENUM, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class FarmRole(str, Enum):
    """Canonical RBAC roles for cooperative multi-farm access."""

    FARMER = "farmer"
    AGRONOMIST = "agronomist"
    RESEARCHER = "researcher"
    ADMIN = "admin"


class MembershipStatus(str, Enum):
    """Membership lifecycle state within a farm."""

    ACTIVE = "active"
    SUSPENDED = "suspended"


farm_role_enum = ENUM(
    *[role.value for role in FarmRole],
    name="farm_role",
    create_type=False,
)

membership_status_enum = ENUM(
    *[status.value for status in MembershipStatus],
    name="membership_status",
    create_type=False,
)


class Farm(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Tenant farm boundary root with timezone, country code, and optional default center."""

    __tablename__ = "farms"

    name: Mapped[str] = mapped_column(String(140), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    default_location: Mapped[WKBElement | None] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False),
        nullable=True,
        default=None,
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_farms_owner_user_id", "owner_user_id"),
        Index("ix_farms_archived_at", "archived_at"),
        Index("ix_farms_default_location", "default_location", postgresql_using="gist"),
    )


class FarmMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit user membership and RBAC role assignment for a farm."""

    __tablename__ = "farm_memberships"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[FarmRole] = mapped_column(
        ENUM(
            FarmRole,
            name="farm_role",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    status: Mapped[MembershipStatus] = mapped_column(
        ENUM(
            MembershipStatus,
            name="membership_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=MembershipStatus.ACTIVE,
        server_default=text("'active'"),
    )

    __table_args__ = (
        UniqueConstraint("farm_id", "user_id", name="uq_farm_memberships_farm_user"),
        Index("ix_farm_memberships_user_status", "user_id", "status"),
        Index("ix_farm_memberships_farm_role_status", "farm_id", "role", "status"),
    )


class FarmInvitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-use expiring cooperative invitation bound to an email address."""

    __tablename__ = "farm_invitations"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    invited_email: Mapped[str] = mapped_column(CITEXT(), nullable=False)
    role: Mapped[FarmRole] = mapped_column(
        ENUM(
            FarmRole,
            name="farm_role",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index("ix_farm_invitations_farm_email", "farm_id", "invited_email"),
    )


class FarmQuota(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-farm resource ceiling enforcing zero-cost operational boundaries."""

    __tablename__ = "farm_quotas"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    max_parcels: Mapped[int] = mapped_column(Integer, nullable=False)
    max_parcel_area_ha: Mapped[float] = mapped_column(Float, nullable=False)
    max_total_area_ha: Mapped[float] = mapped_column(Float, nullable=False)
    max_daily_stac_jobs: Mapped[int] = mapped_column(Integer, nullable=False)
    max_storage_mb: Mapped[int] = mapped_column(Integer, nullable=False)
