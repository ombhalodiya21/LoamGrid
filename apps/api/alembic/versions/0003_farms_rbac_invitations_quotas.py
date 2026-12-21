# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create farms, farm_memberships, farm_invitations, farm_quotas, and audit_events.farm_id FK.

Revision ID: 0003_farms_rbac_and_quotas
Revises: 0002_auth_identity_and_audit
Create Date: 2026-12-21 04:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0003_farms_rbac_and_quotas"
down_revision = "0002_auth_identity_and_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    farm_role_enum = postgresql.ENUM(
        "farmer",
        "agronomist",
        "researcher",
        "admin",
        name="farm_role",
        create_type=False,
    )
    farm_role_enum.create(op.get_bind(), checkfirst=True)

    membership_status_enum = postgresql.ENUM(
        "active",
        "suspended",
        name="membership_status",
        create_type=False,
    )
    membership_status_enum.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "farms",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column(
            "default_location",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["users.id"],
            name=op.f("fk_farms_owner_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_farms")),
    )
    op.create_index("ix_farms_owner_user_id", "farms", ["owner_user_id"], unique=False)
    op.create_index("ix_farms_archived_at", "farms", ["archived_at"], unique=False)
    op.create_index(
        "ix_farms_default_location",
        "farms",
        ["default_location"],
        unique=False,
        postgresql_using="gist",
    )

    op.create_table(
        "farm_memberships",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", farm_role_enum, nullable=False),
        sa.Column(
            "status",
            membership_status_enum,
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_farm_memberships_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_farm_memberships_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_farm_memberships")),
        sa.UniqueConstraint("farm_id", "user_id", name="uq_farm_memberships_farm_user"),
    )
    op.create_index(
        "ix_farm_memberships_user_status",
        "farm_memberships",
        ["user_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_farm_memberships_farm_role_status",
        "farm_memberships",
        ["farm_id", "role", "status"],
        unique=False,
    )

    op.create_table(
        "farm_invitations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("invited_email", postgresql.CITEXT(), nullable=False),
        sa.Column("role", farm_role_enum, nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_farm_invitations_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_user_id"],
            ["users.id"],
            name=op.f("fk_farm_invitations_invited_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_farm_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_farm_invitations_token_hash")),
    )
    op.create_index(
        "ix_farm_invitations_farm_email",
        "farm_invitations",
        ["farm_id", "invited_email"],
        unique=False,
    )

    op.create_table(
        "farm_quotas",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("max_parcels", sa.Integer(), nullable=False),
        sa.Column("max_parcel_area_ha", sa.Float(), nullable=False),
        sa.Column("max_total_area_ha", sa.Float(), nullable=False),
        sa.Column("max_daily_stac_jobs", sa.Integer(), nullable=False),
        sa.Column("max_storage_mb", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_farm_quotas_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_farm_quotas")),
        sa.UniqueConstraint("farm_id", name=op.f("uq_farm_quotas_farm_id")),
    )

    op.execute(
        sa.text(
            "UPDATE audit_events SET farm_id = NULL "
            "WHERE farm_id IS NOT NULL AND farm_id NOT IN (SELECT id FROM farms)"
        )
    )
    op.create_foreign_key(
        op.f("fk_audit_events_farm_id_farms"),
        "audit_events",
        "farms",
        ["farm_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_audit_events_farm_id_farms"),
        "audit_events",
        type_="foreignkey",
    )
    op.execute(sa.text("UPDATE audit_events SET farm_id = NULL WHERE farm_id IS NOT NULL"))

    op.drop_table("farm_quotas")

    op.drop_index("ix_farm_invitations_farm_email", table_name="farm_invitations")
    op.drop_table("farm_invitations")

    op.drop_index("ix_farm_memberships_farm_role_status", table_name="farm_memberships")
    op.drop_index("ix_farm_memberships_user_status", table_name="farm_memberships")
    op.drop_table("farm_memberships")

    op.drop_index("ix_farms_default_location", table_name="farms")
    op.drop_index("ix_farms_archived_at", table_name="farms")
    op.drop_index("ix_farms_owner_user_id", table_name="farms")
    op.drop_table("farms")

    membership_status_enum = postgresql.ENUM(
        "active",
        "suspended",
        name="membership_status",
        create_type=False,
    )
    membership_status_enum.drop(op.get_bind(), checkfirst=True)

    farm_role_enum = postgresql.ENUM(
        "farmer",
        "agronomist",
        "researcher",
        "admin",
        name="farm_role",
        create_type=False,
    )
    farm_role_enum.drop(op.get_bind(), checkfirst=True)
