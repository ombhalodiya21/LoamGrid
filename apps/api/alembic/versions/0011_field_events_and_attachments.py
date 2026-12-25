# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create field_events and attachments tables and scouting enums.

Revision ID: 0011_field_events_attachments
Revises: 0010_research_exports
Create Date: 2026-12-25 16:30:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0011_field_events_attachments"
down_revision = "0010_research_exports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    field_event_category_enum = postgresql.ENUM(
        "scouting",
        "pest_disease",
        "water_irrigation",
        "crop_stage",
        "soil_observation",
        "damage_weather",
        "maintenance",
        "general_note",
        name="field_event_category",
        create_type=False,
    )
    field_event_severity_enum = postgresql.ENUM(
        "info",
        "low",
        "moderate",
        "high",
        name="field_event_severity",
        create_type=False,
    )
    location_source_enum = postgresql.ENUM(
        "gps_live",
        "map_pin",
        "parcel_label_point",
        name="location_source",
        create_type=False,
    )
    attachment_status_enum = postgresql.ENUM(
        "pending_upload",
        "processing_exif",
        "ready",
        "rejected",
        name="attachment_status",
        create_type=False,
    )

    bind = op.get_bind()
    field_event_category_enum.create(bind, checkfirst=True)
    field_event_severity_enum.create(bind, checkfirst=True)
    location_source_enum.create(bind, checkfirst=True)
    attachment_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "field_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("client_event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("category", field_event_category_enum, nullable=False),
        sa.Column(
            "severity",
            field_event_severity_enum,
            server_default=sa.text("'info'"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "tags_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "location",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column("within_parcel_boundary", sa.Boolean(), nullable=False),
        sa.Column("gps_accuracy_m", sa.Float(), nullable=True),
        sa.Column(
            "location_source",
            location_source_enum,
            server_default=sa.text("'gps_live'"),
            nullable=False,
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_field_events_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_field_events_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_field_events_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_field_events_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_field_events_updated_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_field_events")),
        sa.UniqueConstraint(
            "farm_id",
            "client_event_id",
            name="uq_field_events_farm_client_id",
        ),
    )
    op.create_index(
        op.f("ix_field_events_farm_id"),
        "field_events",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_field_events_parcel_id"),
        "field_events",
        ["parcel_id"],
        unique=False,
    )
    op.create_index(
        "ix_field_events_parcel_observed_desc",
        "field_events",
        ["parcel_id", sa.literal_column("observed_at DESC"), "archived_at"],
        unique=False,
    )
    op.create_index(
        "ix_field_events_farm_updated_desc",
        "field_events",
        ["farm_id", sa.literal_column("updated_at DESC")],
        unique=False,
    )

    op.create_table(
        "attachments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("field_event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("client_attachment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            attachment_status_enum,
            server_default=sa.text("'pending_upload'"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(length=180), nullable=False),
        sa.Column("declared_mime_type", sa.String(length=64), nullable=False),
        sa.Column("verified_mime_type", sa.String(length=64), nullable=True),
        sa.Column("staging_object_key", sa.String(length=320), nullable=True),
        sa.Column("object_key", sa.String(length=320), nullable=True),
        sa.Column("thumbnail_object_key", sa.String(length=320), nullable=True),
        sa.Column(
            "byte_size",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("width_px", sa.Integer(), nullable=True),
        sa.Column("height_px", sa.Integer(), nullable=True),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
        sa.Column(
            "exif_stripped",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("exif_stripped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=240), nullable=True),
        sa.Column("uploaded_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_attachments_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_attachments_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["field_event_id"],
            ["field_events.id"],
            name=op.f("fk_attachments_field_event_id_field_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_user_id"],
            ["users.id"],
            name=op.f("fk_attachments_uploaded_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attachments")),
        sa.UniqueConstraint("object_key", name=op.f("uq_attachments_object_key")),
        sa.UniqueConstraint(
            "thumbnail_object_key",
            name=op.f("uq_attachments_thumbnail_object_key"),
        ),
    )
    op.create_index(
        op.f("ix_attachments_farm_id"),
        "attachments",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_attachments_field_event_id"),
        "attachments",
        ["field_event_id"],
        unique=False,
    )
    op.create_index(
        "uq_attachments_farm_client_id",
        "attachments",
        ["farm_id", "client_attachment_id"],
        unique=True,
        postgresql_where=sa.text("client_attachment_id IS NOT NULL"),
    )
    op.create_index(
        "ix_attachments_event_status_archived",
        "attachments",
        ["field_event_id", "status", "archived_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_attachments_event_status_archived", table_name="attachments")
    op.drop_index(
        "uq_attachments_farm_client_id",
        table_name="attachments",
        postgresql_where=sa.text("client_attachment_id IS NOT NULL"),
    )
    op.drop_index(op.f("ix_attachments_field_event_id"), table_name="attachments")
    op.drop_index(op.f("ix_attachments_farm_id"), table_name="attachments")
    op.drop_table("attachments")

    op.drop_index("ix_field_events_farm_updated_desc", table_name="field_events")
    op.drop_index("ix_field_events_parcel_observed_desc", table_name="field_events")
    op.drop_index(op.f("ix_field_events_parcel_id"), table_name="field_events")
    op.drop_index(op.f("ix_field_events_farm_id"), table_name="field_events")
    op.drop_table("field_events")

    bind = op.get_bind()
    postgresql.ENUM(name="attachment_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="location_source", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="field_event_severity", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="field_event_category", create_type=False).drop(bind, checkfirst=True)
