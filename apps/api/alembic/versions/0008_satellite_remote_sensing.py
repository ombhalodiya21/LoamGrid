# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create satellite_scenes, raster_assets, index_summaries tables and enums.

Revision ID: 0008_satellite_remote_sensing
Revises: 0007_soil_intelligence
Create Date: 2026-12-25 09:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_satellite_remote_sensing"
down_revision = "0007_soil_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    satellite_scene_status_enum = postgresql.ENUM(
        "ready",
        "unavailable_cloudy",
        "failed",
        name="satellite_scene_status",
        create_type=False,
    )
    spectral_index_code_enum = postgresql.ENUM(
        "ndvi",
        "ndmi",
        "evi",
        "ndre",
        name="spectral_index_code",
        create_type=False,
    )
    raster_asset_kind_enum = postgresql.ENUM(
        "cog_float32",
        "overlay_webp",
        name="raster_asset_kind",
        create_type=False,
    )

    bind = op.get_bind()
    satellite_scene_status_enum.create(bind, checkfirst=True)
    spectral_index_code_enum.create(bind, checkfirst=True)
    raster_asset_kind_enum.create(bind, checkfirst=True)

    op.create_table(
        "satellite_scenes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "provider",
            sa.String(length=64),
            server_default=sa.text("'planetary_computer'"),
            nullable=False,
        ),
        sa.Column(
            "collection",
            sa.String(length=64),
            server_default=sa.text("'sentinel-2-l2a'"),
            nullable=False,
        ),
        sa.Column("stac_item_id", sa.String(length=160), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processing_baseline", sa.String(length=32), nullable=True),
        sa.Column("stac_cloud_cover_pct", sa.Float(), nullable=True),
        sa.Column(
            "scl_mask_version",
            sa.String(length=32),
            server_default=sa.text("'scl-mask-v1.0'"),
            nullable=False,
        ),
        sa.Column("scl_excluded_classes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "total_parcel_pixels",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "valid_parcel_pixels",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("valid_pixel_fraction", sa.Float(), nullable=False),
        sa.Column("cloud_shadow_fraction", sa.Float(), nullable=False),
        sa.Column("nodata_fraction", sa.Float(), nullable=False),
        sa.Column(
            "min_valid_fraction_threshold",
            sa.Float(),
            server_default=sa.text("0.5"),
            nullable=False,
        ),
        sa.Column("status", satellite_scene_status_enum, nullable=False),
        sa.Column("unavailable_reason", sa.String(length=240), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_stale_cache",
            sa.Boolean(),
            server_default=sa.text("false"),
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
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_satellite_scenes_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_satellite_scenes_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_satellite_scenes")),
        sa.UniqueConstraint(
            "parcel_id",
            "stac_item_id",
            name="uq_satellite_scenes_parcel_item",
        ),
    )
    op.create_index(
        "ix_satellite_scenes_parcel_acquired_desc",
        "satellite_scenes",
        ["parcel_id", sa.literal_column("acquired_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_satellite_scenes_farm_acquired_desc",
        "satellite_scenes",
        ["farm_id", sa.literal_column("acquired_at DESC")],
        unique=False,
    )

    op.create_table(
        "raster_assets",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("scene_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("index_code", spectral_index_code_enum, nullable=False),
        sa.Column("asset_kind", raster_asset_kind_enum, nullable=False),
        sa.Column("object_key", sa.String(length=320), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("crs_epsg", sa.Integer(), nullable=False),
        sa.Column("native_resolution_m", sa.Integer(), nullable=False),
        sa.Column("output_resolution_m", sa.Integer(), nullable=False),
        sa.Column("resampling_method", sa.String(length=32), nullable=False),
        sa.Column("bounds_wgs84", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=False),
        sa.Column("height_px", sa.Integer(), nullable=False),
        sa.Column("nodata_value", sa.Float(), nullable=True),
        sa.Column("color_ramp_version", sa.String(length=32), nullable=True),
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
            ["scene_id"],
            ["satellite_scenes.id"],
            name=op.f("fk_raster_assets_scene_id_satellite_scenes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_raster_assets_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_raster_assets_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raster_assets")),
        sa.UniqueConstraint("object_key", name=op.f("uq_raster_assets_object_key")),
        sa.UniqueConstraint(
            "scene_id",
            "index_code",
            "asset_kind",
            name="uq_raster_assets_scene_index_kind",
        ),
    )
    op.create_index(
        op.f("ix_raster_assets_scene_id"),
        "raster_assets",
        ["scene_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_raster_assets_farm_id"),
        "raster_assets",
        ["farm_id"],
        unique=False,
    )

    op.create_table(
        "index_summaries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("scene_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("index_code", spectral_index_code_enum, nullable=False),
        sa.Column("native_resolution_m", sa.Integer(), nullable=False),
        sa.Column("resampling_method", sa.String(length=32), nullable=False),
        sa.Column("method_version", sa.String(length=64), nullable=False),
        sa.Column("valid_pixel_count", sa.Integer(), nullable=False),
        sa.Column("valid_pixel_fraction", sa.Float(), nullable=False),
        sa.Column("mean_value", sa.Float(), nullable=True),
        sa.Column("median_value", sa.Float(), nullable=True),
        sa.Column("std_value", sa.Float(), nullable=True),
        sa.Column("min_value", sa.Float(), nullable=True),
        sa.Column("max_value", sa.Float(), nullable=True),
        sa.Column("p10_value", sa.Float(), nullable=True),
        sa.Column("p25_value", sa.Float(), nullable=True),
        sa.Column("p75_value", sa.Float(), nullable=True),
        sa.Column("p90_value", sa.Float(), nullable=True),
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
            ["scene_id"],
            ["satellite_scenes.id"],
            name=op.f("fk_index_summaries_scene_id_satellite_scenes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_index_summaries_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_index_summaries_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_index_summaries")),
        sa.UniqueConstraint(
            "scene_id",
            "index_code",
            name="uq_index_summaries_scene_index",
        ),
    )
    op.create_index(
        "ix_index_summaries_parcel_code_created_desc",
        "index_summaries",
        ["parcel_id", "index_code", sa.literal_column("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_index_summaries_parcel_code_created_desc", table_name="index_summaries")
    op.drop_table("index_summaries")

    op.drop_index(op.f("ix_raster_assets_farm_id"), table_name="raster_assets")
    op.drop_index(op.f("ix_raster_assets_scene_id"), table_name="raster_assets")
    op.drop_table("raster_assets")

    op.drop_index("ix_satellite_scenes_farm_acquired_desc", table_name="satellite_scenes")
    op.drop_index("ix_satellite_scenes_parcel_acquired_desc", table_name="satellite_scenes")
    op.drop_table("satellite_scenes")

    bind = op.get_bind()
    postgresql.ENUM(name="raster_asset_kind", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="spectral_index_code", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="satellite_scene_status", create_type=False).drop(bind, checkfirst=True)
