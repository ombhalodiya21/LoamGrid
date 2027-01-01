# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Add season_rollups table for Phase 20 multi-season analytics.

Revision ID: 0019_season_rollups
Revises: 0018_cooperative_benchmarks
Create Date: 2027-01-01 10:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0019_season_rollups"
down_revision = "0018_cooperative_benchmarks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    rollup_calibration_status_enum = postgresql.ENUM(
        "calibrated",
        "default_uncalibrated",
        name="rollup_calibration_status",
        create_type=False,
    )
    crop_rotation_family_enum = postgresql.ENUM(
        "cereal",
        "legume",
        "oilseed",
        "fiber",
        "root_tuber",
        "vegetable",
        "forage",
        "other",
        name="crop_rotation_family",
        create_type=False,
    )

    bind = op.get_bind()
    rollup_calibration_status_enum.create(bind, checkfirst=True)
    crop_rotation_family_enum.create(bind, checkfirst=True)

    op.create_table(
        "season_rollups",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_year", sa.Integer(), nullable=False),
        sa.Column("crop_name", sa.String(length=100), nullable=False),
        sa.Column("crop_slug", sa.String(length=80), nullable=False),
        sa.Column(
            "crop_family",
            crop_rotation_family_enum,
            server_default=sa.text("'other'"),
            nullable=False,
        ),
        sa.Column("sowing_date", sa.Date(), nullable=True),
        sa.Column("harvest_date", sa.Date(), nullable=True),
        sa.Column("parcel_area_ha", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column(
            "harvest_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("harvested_area_ha", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("total_harvest_kg", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("yield_t_ha", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column(
            "phi_warning_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "water_balance_status",
            sa.String(length=32),
            server_default=sa.text("'insufficient_inputs'"),
            nullable=False,
        ),
        sa.Column(
            "water_balance_days_computed",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("total_precip_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("effective_precip_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("irrigation_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("total_et0_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("total_etc_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("peak_deficit_mm", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("total_gdd", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("water_use_efficiency_kg_m3", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column(
            "calibration_status",
            rollup_calibration_status_enum,
            server_default=sa.text("'default_uncalibrated'"),
            nullable=False,
        ),
        sa.Column("calibration_source", sa.String(length=32), nullable=True),
        sa.Column(
            "taw_mm_used",
            sa.Float(),
            server_default=sa.text("100.0"),
            nullable=False,
        ),
        sa.Column("active_calibration_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "ready_scene_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "cloudy_scene_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("peak_ndvi", sa.Float(), nullable=True),
        sa.Column("peak_ndvi_date", sa.Date(), nullable=True),
        sa.Column("mean_ndvi", sa.Float(), nullable=True),
        sa.Column("integrated_ndvi", sa.Float(), nullable=True),
        sa.Column("peak_ndmi", sa.Float(), nullable=True),
        sa.Column("mean_ndmi", sa.Float(), nullable=True),
        sa.Column(
            "spectral_20m_disclosed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "applied_n_kg_ha",
            sa.Numeric(precision=10, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "applied_p2o5_kg_ha",
            sa.Numeric(precision=10, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "applied_k2o_kg_ha",
            sa.Numeric(precision=10, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "application_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "scouting_event_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "economics_by_currency_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "is_stale",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "method_version",
            sa.String(length=64),
            server_default=sa.text("'multi-season-analytics-v1.0'"),
            nullable=False,
        ),
        sa.Column(
            "assumptions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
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
            ["active_calibration_id"],
            ["parcel_calibrations.id"],
            name=op.f("fk_season_rollups_active_calibration_id_parcel_calibrations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_season_rollups_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_season_rollups_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_season_rollups_season_id_seasons"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_season_rollups")),
        sa.UniqueConstraint("parcel_id", "season_id", name="uq_season_rollups_parcel_season"),
    )
    op.create_index(op.f("ix_season_rollups_farm_id"), "season_rollups", ["farm_id"], unique=False)
    op.create_index(
        op.f("ix_season_rollups_parcel_id"), "season_rollups", ["parcel_id"], unique=False
    )
    op.create_index(
        op.f("ix_season_rollups_season_id"), "season_rollups", ["season_id"], unique=False
    )
    op.create_index(
        op.f("ix_season_rollups_season_year"), "season_rollups", ["season_year"], unique=False
    )
    op.create_index(
        op.f("ix_season_rollups_crop_slug"), "season_rollups", ["crop_slug"], unique=False
    )
    op.create_index(
        op.f("ix_season_rollups_is_stale"), "season_rollups", ["is_stale"], unique=False
    )
    op.create_index(
        "ix_season_rollups_farm_year_crop",
        "season_rollups",
        ["farm_id", "season_year", "crop_slug"],
        unique=False,
    )
    op.create_index(
        "ix_season_rollups_farm_stale",
        "season_rollups",
        ["farm_id", "is_stale"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_season_rollups_farm_stale", table_name="season_rollups")
    op.drop_index("ix_season_rollups_farm_year_crop", table_name="season_rollups")
    op.drop_index(op.f("ix_season_rollups_is_stale"), table_name="season_rollups")
    op.drop_index(op.f("ix_season_rollups_crop_slug"), table_name="season_rollups")
    op.drop_index(op.f("ix_season_rollups_season_year"), table_name="season_rollups")
    op.drop_index(op.f("ix_season_rollups_season_id"), table_name="season_rollups")
    op.drop_index(op.f("ix_season_rollups_parcel_id"), table_name="season_rollups")
    op.drop_index(op.f("ix_season_rollups_farm_id"), table_name="season_rollups")
    op.drop_table("season_rollups")

    bind = op.get_bind()
    postgresql.ENUM(name="crop_rotation_family", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="rollup_calibration_status", create_type=False).drop(
        bind, checkfirst=True
    )
