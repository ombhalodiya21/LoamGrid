# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create parcel_calibrations and research_experiments tables.

Revision ID: 0014_calibrations_experiments
Revises: 0013_advisories_tasks_digests
Create Date: 2026-12-26 16:30:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_calibrations_experiments"
down_revision = "0013_advisories_tasks_digests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    calibration_source_enum = postgresql.ENUM(
        "lab_calibrated",
        "sensor_calibrated",
        "field_trial",
        "agronomist_override",
        name="calibration_source",
        create_type=False,
    )

    bind = op.get_bind()
    calibration_source_enum.create(bind, checkfirst=True)

    op.create_table(
        "parcel_calibrations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("calibration_source", calibration_source_enum, nullable=False),
        sa.Column("taw_mm", sa.Float(), nullable=True),
        sa.Column("root_depth_m", sa.Float(), nullable=True),
        sa.Column("kc_ini_override", sa.Float(), nullable=True),
        sa.Column("kc_mid_override", sa.Float(), nullable=True),
        sa.Column("kc_end_override", sa.Float(), nullable=True),
        sa.Column("soil_sample_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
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
            "taw_mm IS NULL OR (taw_mm >= 20.0 AND taw_mm <= 350.0)",
            name=op.f("ck_parcel_calibrations_taw_mm_range"),
        ),
        sa.CheckConstraint(
            "root_depth_m IS NULL OR (root_depth_m >= 0.1 AND root_depth_m <= 3.0)",
            name=op.f("ck_parcel_calibrations_root_depth_m_range"),
        ),
        sa.CheckConstraint(
            "kc_ini_override IS NULL OR (kc_ini_override >= 0.15 AND kc_ini_override <= 1.60)",
            name=op.f("ck_parcel_calibrations_kc_ini_override_range"),
        ),
        sa.CheckConstraint(
            "kc_mid_override IS NULL OR (kc_mid_override >= 0.15 AND kc_mid_override <= 1.60)",
            name=op.f("ck_parcel_calibrations_kc_mid_override_range"),
        ),
        sa.CheckConstraint(
            "kc_end_override IS NULL OR (kc_end_override >= 0.15 AND kc_end_override <= 1.60)",
            name=op.f("ck_parcel_calibrations_kc_end_override_range"),
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_parcel_calibrations_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_parcel_calibrations_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_parcel_calibrations_season_id_seasons"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["soil_sample_id"],
            ["soil_samples.id"],
            name=op.f("fk_parcel_calibrations_soil_sample_id_soil_samples"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_parcel_calibrations_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parcel_calibrations")),
    )
    op.create_index(
        op.f("ix_parcel_calibrations_farm_id"),
        "parcel_calibrations",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_parcel_calibrations_parcel_id"),
        "parcel_calibrations",
        ["parcel_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_parcel_calibrations_season_id"),
        "parcel_calibrations",
        ["season_id"],
        unique=False,
    )
    op.create_index(
        "uq_parcel_calibrations_active_season",
        "parcel_calibrations",
        ["parcel_id", "season_id"],
        unique=True,
        postgresql_where=sa.text(
            "is_active IS TRUE AND archived_at IS NULL AND season_id IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_parcel_calibrations_active_parcel",
        "parcel_calibrations",
        ["parcel_id"],
        unique=True,
        postgresql_where=sa.text(
            "is_active IS TRUE AND archived_at IS NULL AND season_id IS NULL"
        ),
    )
    op.create_index(
        "ix_parcel_calibrations_parcel_active_archived",
        "parcel_calibrations",
        ["parcel_id", "is_active", "archived_at"],
        unique=False,
    )

    op.create_table(
        "research_experiments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("hypothesis_notes", sa.Text(), nullable=True),
        sa.Column(
            "parcel_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column(
            "metrics_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "include_simulated_telemetry",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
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
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_research_experiments_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_research_experiments_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_experiments")),
    )
    op.create_index(
        op.f("ix_research_experiments_farm_id"),
        "research_experiments",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        "ix_research_experiments_farm_created_archived",
        "research_experiments",
        ["farm_id", sa.literal_column("created_at DESC"), "archived_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_research_experiments_farm_created_archived", table_name="research_experiments")
    op.drop_index(op.f("ix_research_experiments_farm_id"), table_name="research_experiments")
    op.drop_table("research_experiments")

    op.drop_index("ix_parcel_calibrations_parcel_active_archived", table_name="parcel_calibrations")
    op.drop_index("uq_parcel_calibrations_active_parcel", table_name="parcel_calibrations")
    op.drop_index("uq_parcel_calibrations_active_season", table_name="parcel_calibrations")
    op.drop_index(op.f("ix_parcel_calibrations_season_id"), table_name="parcel_calibrations")
    op.drop_index(op.f("ix_parcel_calibrations_parcel_id"), table_name="parcel_calibrations")
    op.drop_index(op.f("ix_parcel_calibrations_farm_id"), table_name="parcel_calibrations")
    op.drop_table("parcel_calibrations")

    bind = op.get_bind()
    postgresql.ENUM(name="calibration_source", create_type=False).drop(bind, checkfirst=True)
