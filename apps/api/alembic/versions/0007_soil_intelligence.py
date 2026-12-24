# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create soil_estimates, soil_samples, soil_lab_results tables and enums.

Revision ID: 0007_soil_intelligence
Revises: 0006_weather_and_water_balance
Create Date: 2026-12-24 09:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0007_soil_intelligence"
down_revision = "0006_weather_and_water_balance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    soil_property_code_enum = postgresql.ENUM(
        "phh2o",
        "soc",
        "nitrogen",
        "clay",
        "sand",
        "silt",
        "bdod",
        "cec",
        name="soil_property_code",
        create_type=False,
    )
    soil_depth_interval_enum = postgresql.ENUM(
        "0-5cm",
        "5-15cm",
        "15-30cm",
        "30-60cm",
        "60-100cm",
        "100-200cm",
        name="soil_depth_interval",
        create_type=False,
    )
    soil_estimate_status_enum = postgresql.ENUM(
        "available",
        "unavailable_masked",
        name="soil_estimate_status",
        create_type=False,
    )
    soil_analyte_code_enum = postgresql.ENUM(
        "ph",
        "organic_carbon_pct",
        "clay_pct",
        "sand_pct",
        "silt_pct",
        "bulk_density_g_cm3",
        "cec_cmol_kg",
        "nitrogen_ppm",
        "phosphorus_ppm",
        "potassium_ppm",
        "ec_ds_m",
        name="soil_analyte_code",
        create_type=False,
    )

    bind = op.get_bind()
    soil_property_code_enum.create(bind, checkfirst=True)
    soil_depth_interval_enum.create(bind, checkfirst=True)
    soil_estimate_status_enum.create(bind, checkfirst=True)
    soil_analyte_code_enum.create(bind, checkfirst=True)

    op.create_table(
        "soil_estimates",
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
            server_default=sa.text("'soilgrids'"),
            nullable=False,
        ),
        sa.Column(
            "provider_version",
            sa.String(length=32),
            server_default=sa.text("'v2.0'"),
            nullable=False,
        ),
        sa.Column("spatial_cell_key", sa.String(length=120), nullable=False),
        sa.Column("query_lon", sa.Float(), nullable=False),
        sa.Column("query_lat", sa.Float(), nullable=False),
        sa.Column(
            "spatial_resolution_m",
            sa.Integer(),
            server_default=sa.text("250"),
            nullable=False,
        ),
        sa.Column("property_code", soil_property_code_enum, nullable=False),
        sa.Column("depth_label", soil_depth_interval_enum, nullable=False),
        sa.Column("depth_top_cm", sa.Integer(), nullable=False),
        sa.Column("depth_bottom_cm", sa.Integer(), nullable=False),
        sa.Column("mean_value", sa.Float(), nullable=True),
        sa.Column("q05_value", sa.Float(), nullable=True),
        sa.Column("q50_value", sa.Float(), nullable=True),
        sa.Column("q95_value", sa.Float(), nullable=True),
        sa.Column("uncertainty_value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("mapped_unit", sa.String(length=24), nullable=False),
        sa.Column("conversion_factor", sa.Float(), nullable=False),
        sa.Column("status", soil_estimate_status_enum, nullable=False),
        sa.Column("source_identifier", sa.String(length=160), nullable=False),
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
            name=op.f("fk_soil_estimates_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_soil_estimates_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_soil_estimates")),
        sa.UniqueConstraint(
            "parcel_id",
            "provider",
            "property_code",
            "depth_label",
            name="uq_soil_estimates_parcel_prop_depth",
        ),
    )
    op.create_index(
        "ix_soil_estimates_parcel_prop_depth_top",
        "soil_estimates",
        ["parcel_id", "property_code", "depth_top_cm"],
        unique=False,
    )

    op.create_table(
        "soil_samples",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sample_code", sa.String(length=64), nullable=False),
        sa.Column(
            "location",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column("sampled_at", sa.Date(), nullable=False),
        sa.Column("depth_top_cm", sa.Integer(), nullable=False),
        sa.Column("depth_bottom_cm", sa.Integer(), nullable=False),
        sa.Column("lab_name", sa.String(length=140), nullable=True),
        sa.Column("lab_report_id", sa.String(length=120), nullable=True),
        sa.Column("lab_method", sa.String(length=140), nullable=True),
        sa.Column("within_parcel_boundary", sa.Boolean(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_soil_samples_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_soil_samples_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_soil_samples_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_soil_samples")),
    )
    op.create_index(
        "uq_soil_samples_parcel_code_active",
        "soil_samples",
        ["parcel_id", "sample_code"],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL"),
    )
    op.create_index(
        "ix_soil_samples_parcel_sampled_archived",
        "soil_samples",
        ["parcel_id", sa.literal_column("sampled_at DESC"), "archived_at"],
        unique=False,
    )

    op.create_table(
        "soil_lab_results",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("sample_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analyte_code", soil_analyte_code_enum, nullable=False),
        sa.Column("measured_value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("analytical_method", sa.String(length=120), nullable=True),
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
            ["sample_id"],
            ["soil_samples.id"],
            name=op.f("fk_soil_lab_results_sample_id_soil_samples"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_soil_lab_results")),
        sa.UniqueConstraint(
            "sample_id",
            "analyte_code",
            name="uq_soil_lab_results_sample_analyte",
        ),
    )
    op.create_index(
        op.f("ix_soil_lab_results_sample_id"),
        "soil_lab_results",
        ["sample_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_soil_lab_results_sample_id"), table_name="soil_lab_results")
    op.drop_table("soil_lab_results")

    op.drop_index("ix_soil_samples_parcel_sampled_archived", table_name="soil_samples")
    op.drop_index("uq_soil_samples_parcel_code_active", table_name="soil_samples")
    op.drop_table("soil_samples")

    op.drop_index("ix_soil_estimates_parcel_prop_depth_top", table_name="soil_estimates")
    op.drop_table("soil_estimates")

    bind = op.get_bind()
    postgresql.ENUM(name="soil_analyte_code", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="soil_estimate_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="soil_depth_interval", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="soil_property_code", create_type=False).drop(bind, checkfirst=True)
