# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create vra_prescriptions and vra_zone_rates tables for Phase 17 VRA prescriptions.

Revision ID: 0016_vra_prescriptions
Revises: 0015_management_zones
Create Date: 2026-12-30 04:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0016_vra_prescriptions"
down_revision = "0015_management_zones"
branch_labels = None
depends_on = None


def upgrade() -> None:
    vra_operation_type_enum = postgresql.ENUM(
        "fertilization",
        "spraying",
        "seeding",
        "amendment",
        name="vra_operation_type",
        create_type=False,
    )
    vra_rate_unit_enum = postgresql.ENUM(
        "kg_ha",
        "g_ha",
        "l_ha",
        "ml_ha",
        "seeds_ha",
        "units_ha",
        name="vra_rate_unit",
        create_type=False,
    )
    vra_export_format_enum = postgresql.ENUM(
        "shapefile_zip",
        "isoxml_zip",
        "both",
        name="vra_export_format",
        create_type=False,
    )
    vra_prescription_status_enum = postgresql.ENUM(
        "draft",
        "approved",
        "exporting",
        "ready",
        "failed",
        "expired",
        name="vra_prescription_status",
        create_type=False,
    )

    bind = op.get_bind()
    vra_operation_type_enum.create(bind, checkfirst=True)
    vra_rate_unit_enum.create(bind, checkfirst=True)
    vra_export_format_enum.create(bind, checkfirst=True)
    vra_prescription_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "vra_prescriptions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("zone_map_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("input_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("product_name", sa.String(length=140), nullable=False),
        sa.Column("operation_type", vra_operation_type_enum, nullable=False),
        sa.Column("rate_unit", vra_rate_unit_enum, nullable=False),
        sa.Column(
            "default_out_of_zone_rate",
            sa.Numeric(precision=14, scale=4),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("max_allowed_rate", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("total_area_ha", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("total_product_quantity", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("total_product_unit", sa.String(length=16), nullable=False),
        sa.Column("weighted_avg_rate", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column(
            "effective_native_resolution_m",
            sa.Integer(),
            server_default=sa.text("10"),
            nullable=False,
        ),
        sa.Column(
            "source_scene_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "status",
            vra_prescription_status_enum,
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column(
            "export_format",
            vra_export_format_enum,
            server_default=sa.text("'both'"),
            nullable=False,
        ),
        sa.Column(
            "label_safety_acknowledged",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("shapefile_object_key", sa.String(length=320), nullable=True),
        sa.Column("shapefile_filename", sa.String(length=180), nullable=True),
        sa.Column(
            "shapefile_byte_size",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("shapefile_sha256", sa.String(length=64), nullable=True),
        sa.Column("isoxml_object_key", sa.String(length=320), nullable=True),
        sa.Column("isoxml_filename", sa.String(length=180), nullable=True),
        sa.Column(
            "isoxml_byte_size",
            sa.BigInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("isoxml_sha256", sa.String(length=64), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=240), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            "default_out_of_zone_rate >= 0",
            name=op.f("ck_vra_prescriptions_default_rate_nonneg"),
        ),
        sa.CheckConstraint(
            "max_allowed_rate IS NULL OR max_allowed_rate >= 0",
            name=op.f("ck_vra_prescriptions_max_allowed_rate_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_vra_prescriptions_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_vra_prescriptions_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["zone_map_id"],
            ["zone_maps.id"],
            name=op.f("fk_vra_prescriptions_zone_map_id_zone_maps"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_vra_prescriptions_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["input_item_id"],
            ["input_catalog.id"],
            name=op.f("fk_vra_prescriptions_input_item_id_input_catalog"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["users.id"],
            name=op.f("fk_vra_prescriptions_approved_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_vra_prescriptions_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_vra_prescriptions_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vra_prescriptions")),
        sa.UniqueConstraint(
            "shapefile_object_key",
            name=op.f("uq_vra_prescriptions_shapefile_object_key"),
        ),
        sa.UniqueConstraint(
            "isoxml_object_key",
            name=op.f("uq_vra_prescriptions_isoxml_object_key"),
        ),
    )
    op.create_index(
        op.f("ix_vra_prescriptions_farm_id"),
        "vra_prescriptions",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_vra_prescriptions_parcel_id"),
        "vra_prescriptions",
        ["parcel_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_vra_prescriptions_zone_map_id"),
        "vra_prescriptions",
        ["zone_map_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_vra_prescriptions_input_item_id"),
        "vra_prescriptions",
        ["input_item_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_vra_prescriptions_job_id"),
        "vra_prescriptions",
        ["job_id"],
        unique=False,
    )
    op.create_index(
        "ix_vra_prescriptions_parcel_created_archived",
        "vra_prescriptions",
        ["parcel_id", sa.literal_column("created_at DESC"), "archived_at"],
        unique=False,
    )
    op.create_index(
        "ix_vra_prescriptions_farm_status_expires",
        "vra_prescriptions",
        ["farm_id", "status", "expires_at"],
        unique=False,
    )

    op.create_table(
        "vra_zone_rates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("prescription_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("management_zone_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("zone_rank", sa.Integer(), nullable=False),
        sa.Column("zone_code", sa.String(length=16), nullable=False),
        sa.Column("zone_label", sa.String(length=80), nullable=False),
        sa.Column("color_hex", sa.String(length=7), nullable=False),
        sa.Column(
            "geometry",
            Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column("area_ha", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("target_rate_per_ha", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("zone_total_quantity", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("rationale", sa.String(length=240), nullable=True),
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
        sa.CheckConstraint(
            "target_rate_per_ha IS NULL OR target_rate_per_ha >= 0",
            name=op.f("ck_vra_zone_rates_target_rate_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["prescription_id"],
            ["vra_prescriptions.id"],
            name=op.f("fk_vra_zone_rates_prescription_id_vra_prescriptions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["management_zone_id"],
            ["management_zones.id"],
            name=op.f("fk_vra_zone_rates_management_zone_id_management_zones"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vra_zone_rates")),
        sa.UniqueConstraint("prescription_id", "zone_rank", name="uq_vra_zone_rates_rx_rank"),
    )
    op.create_index(
        op.f("ix_vra_zone_rates_prescription_id"),
        "vra_zone_rates",
        ["prescription_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_vra_zone_rates_prescription_id"), table_name="vra_zone_rates")
    op.drop_table("vra_zone_rates")

    op.drop_index("ix_vra_prescriptions_farm_status_expires", table_name="vra_prescriptions")
    op.drop_index("ix_vra_prescriptions_parcel_created_archived", table_name="vra_prescriptions")
    op.drop_index(op.f("ix_vra_prescriptions_job_id"), table_name="vra_prescriptions")
    op.drop_index(op.f("ix_vra_prescriptions_input_item_id"), table_name="vra_prescriptions")
    op.drop_index(op.f("ix_vra_prescriptions_zone_map_id"), table_name="vra_prescriptions")
    op.drop_index(op.f("ix_vra_prescriptions_parcel_id"), table_name="vra_prescriptions")
    op.drop_index(op.f("ix_vra_prescriptions_farm_id"), table_name="vra_prescriptions")
    op.drop_table("vra_prescriptions")

    bind = op.get_bind()
    postgresql.ENUM(name="vra_prescription_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="vra_export_format", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="vra_rate_unit", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="vra_operation_type", create_type=False).drop(bind, checkfirst=True)
