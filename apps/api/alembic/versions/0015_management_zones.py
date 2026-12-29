# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create zone_maps and management_zones tables for Phase 16 Management Zones.

Revision ID: 0015_management_zones
Revises: 0014_calibrations_experiments
Create Date: 2026-12-29 04:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0015_management_zones"
down_revision = "0014_calibrations_experiments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    zone_map_status_enum = postgresql.ENUM(
        "queued",
        "running",
        "ready",
        "insufficient_inputs",
        "failed",
        name="zone_map_status",
        create_type=False,
    )
    zone_clustering_method_enum = postgresql.ENUM(
        "kmeans_quantile_seeded",
        name="zone_clustering_method",
        create_type=False,
    )

    bind = op.get_bind()
    zone_map_status_enum.create(bind, checkfirst=True)
    zone_clustering_method_enum.create(bind, checkfirst=True)

    op.create_table(
        "zone_maps",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column(
            "status",
            zone_map_status_enum,
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column(
            "clustering_method",
            zone_clustering_method_enum,
            server_default=sa.text("'kmeans_quantile_seeded'"),
            nullable=False,
        ),
        sa.Column(
            "method_version",
            sa.String(length=64),
            server_default=sa.text("'management-zones-kmeans-v1.0'"),
            nullable=False,
        ),
        sa.Column("target_zone_count", sa.Integer(), nullable=False),
        sa.Column(
            "actual_zone_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "index_codes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column(
            "min_scenes_required",
            sa.Integer(),
            server_default=sa.text("3"),
            nullable=False,
        ),
        sa.Column(
            "min_valid_pixel_fraction",
            sa.Float(),
            server_default=sa.text("0.5"),
            nullable=False,
        ),
        sa.Column(
            "despeckle_passes",
            sa.Integer(),
            server_default=sa.text("2"),
            nullable=False,
        ),
        sa.Column(
            "min_zone_pixels",
            sa.Integer(),
            server_default=sa.text("9"),
            nullable=False,
        ),
        sa.Column(
            "source_scene_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "source_scene_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "effective_native_resolution_m",
            sa.Integer(),
            server_default=sa.text("10"),
            nullable=False,
        ),
        sa.Column(
            "output_resolution_m",
            sa.Integer(),
            server_default=sa.text("10"),
            nullable=False,
        ),
        sa.Column(
            "resampling_method",
            sa.String(length=32),
            server_default=sa.text("'native_10m'"),
            nullable=False,
        ),
        sa.Column("valid_composite_pixel_fraction", sa.Float(), nullable=True),
        sa.Column(
            "is_user_edited",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("status_reason", sa.String(length=280), nullable=True),
        sa.Column(
            "assumptions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "target_zone_count >= 2 AND target_zone_count <= 5",
            name=op.f("ck_zone_maps_target_zone_count_range"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_zone_maps_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_zone_maps_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_zone_maps_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_zone_maps_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_zone_maps_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_zone_maps")),
    )
    op.create_index(op.f("ix_zone_maps_farm_id"), "zone_maps", ["farm_id"], unique=False)
    op.create_index(op.f("ix_zone_maps_parcel_id"), "zone_maps", ["parcel_id"], unique=False)
    op.create_index(op.f("ix_zone_maps_job_id"), "zone_maps", ["job_id"], unique=False)
    op.create_index(
        "ix_zone_maps_parcel_created_archived",
        "zone_maps",
        ["parcel_id", sa.literal_column("created_at DESC"), "archived_at"],
        unique=False,
    )
    op.create_index(
        "ix_zone_maps_farm_status_archived",
        "zone_maps",
        ["farm_id", "status", "archived_at"],
        unique=False,
    )

    op.create_table(
        "management_zones",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("zone_map_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("zone_rank", sa.Integer(), nullable=False),
        sa.Column("zone_code", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("color_hex", sa.String(length=7), nullable=False),
        sa.Column(
            "geometry",
            Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column("area_ha", sa.Float(), nullable=False),
        sa.Column("area_pct", sa.Float(), nullable=False),
        sa.Column(
            "pixel_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("primary_index_mean", sa.Float(), nullable=True),
        sa.Column("primary_index_std", sa.Float(), nullable=True),
        sa.Column("primary_index_p10", sa.Float(), nullable=True),
        sa.Column("primary_index_p90", sa.Float(), nullable=True),
        sa.Column(
            "index_stats_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "is_user_edited",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "merged_from_codes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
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
            ["zone_map_id"],
            ["zone_maps.id"],
            name=op.f("fk_management_zones_zone_map_id_zone_maps"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_management_zones_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_management_zones_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_management_zones")),
        sa.UniqueConstraint("zone_map_id", "zone_rank", name="uq_management_zones_map_rank"),
    )
    op.create_index(
        op.f("ix_management_zones_zone_map_id"),
        "management_zones",
        ["zone_map_id"],
        unique=False,
    )
    op.create_index(
        "ix_management_zones_map_rank",
        "management_zones",
        ["zone_map_id", "zone_rank"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_management_zones_map_rank", table_name="management_zones")
    op.drop_index(op.f("ix_management_zones_zone_map_id"), table_name="management_zones")
    op.drop_table("management_zones")

    op.drop_index("ix_zone_maps_farm_status_archived", table_name="zone_maps")
    op.drop_index("ix_zone_maps_parcel_created_archived", table_name="zone_maps")
    op.drop_index(op.f("ix_zone_maps_job_id"), table_name="zone_maps")
    op.drop_index(op.f("ix_zone_maps_parcel_id"), table_name="zone_maps")
    op.drop_index(op.f("ix_zone_maps_farm_id"), table_name="zone_maps")
    op.drop_table("zone_maps")

    bind = op.get_bind()
    postgresql.ENUM(name="zone_clustering_method", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="zone_map_status", create_type=False).drop(bind, checkfirst=True)
