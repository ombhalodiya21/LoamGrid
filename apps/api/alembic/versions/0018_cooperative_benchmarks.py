# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Add benchmark_opt_ins and cooperative_benchmarks with k >= 5 anonymity constraint.

Revision ID: 0018_cooperative_benchmarks
Revises: 0017_mqtt_hardware_gateway
Create Date: 2026-12-31 10:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018_cooperative_benchmarks"
down_revision = "0017_mqtt_hardware_gateway"
branch_labels = None
depends_on = None


def upgrade() -> None:
    benchmark_metric_code_enum = postgresql.ENUM(
        "yield_t_ha",
        "water_use_efficiency_kg_m3",
        "irrigation_mm_season",
        "applied_n_kg_ha",
        "applied_p2o5_kg_ha",
        "applied_k2o_kg_ha",
        "cost_per_ha",
        "gross_revenue_per_ha",
        "net_margin_per_ha",
        name="benchmark_metric_code",
        create_type=False,
    )

    bind = op.get_bind()
    benchmark_metric_code_enum.create(bind, checkfirst=True)

    op.create_table(
        "benchmark_opt_ins",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_opted_in",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("region_code", sa.String(length=64), nullable=False),
        sa.Column(
            "share_yield",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "share_water_efficiency",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "share_nutrients",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "share_economics",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "consent_version",
            sa.String(length=32),
            server_default=sa.text("'benchmark-consent-v1.0'"),
            nullable=False,
        ),
        sa.Column("opted_in_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("opted_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
            name=op.f("fk_benchmark_opt_ins_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["opted_in_by_user_id"],
            ["users.id"],
            name=op.f("fk_benchmark_opt_ins_opted_in_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by_user_id"],
            ["users.id"],
            name=op.f("fk_benchmark_opt_ins_revoked_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benchmark_opt_ins")),
        sa.UniqueConstraint("farm_id", name=op.f("uq_benchmark_opt_ins_farm_id")),
    )
    op.create_index(
        op.f("ix_benchmark_opt_ins_farm_id"),
        "benchmark_opt_ins",
        ["farm_id"],
        unique=True,
    )
    op.create_index(
        "ix_benchmark_opt_ins_opted_region",
        "benchmark_opt_ins",
        ["is_opted_in", "region_code"],
        unique=False,
    )

    op.create_table(
        "cooperative_benchmarks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("region_code", sa.String(length=64), nullable=False),
        sa.Column("crop_slug", sa.String(length=80), nullable=False),
        sa.Column("season_year", sa.Integer(), nullable=False),
        sa.Column("metric_code", benchmark_metric_code_enum, nullable=False),
        sa.Column(
            "currency_code",
            sa.String(length=3),
            server_default=sa.text("'N/A'"),
            nullable=False,
        ),
        sa.Column("cohort_farm_count", sa.Integer(), nullable=False),
        sa.Column("cohort_parcel_count", sa.Integer(), nullable=False),
        sa.Column("calibrated_farm_fraction", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("p25_value", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("p50_value", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("p75_value", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("iqr_value", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column(
            "method_version",
            sa.String(length=64),
            server_default=sa.text("'cooperative-benchmark-v1.0'"),
            nullable=False,
        ),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("cohort_farm_count >= 5", name="ck_coop_benchmarks_min_k5"),
        sa.CheckConstraint("cohort_parcel_count >= 5", name="ck_coop_benchmarks_min_parcels_5"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cooperative_benchmarks")),
        sa.UniqueConstraint(
            "country_code",
            "region_code",
            "crop_slug",
            "season_year",
            "metric_code",
            "currency_code",
            name="uq_coop_benchmarks_cohort_metric",
        ),
    )
    op.create_index(
        "ix_coop_benchmarks_scope",
        "cooperative_benchmarks",
        ["country_code", "region_code", "crop_slug", "season_year"],
        unique=False,
    )
    op.create_index(
        "ix_coop_benchmarks_computed_desc",
        "cooperative_benchmarks",
        [sa.literal_column("computed_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_coop_benchmarks_computed_desc", table_name="cooperative_benchmarks")
    op.drop_index("ix_coop_benchmarks_scope", table_name="cooperative_benchmarks")
    op.drop_table("cooperative_benchmarks")

    op.drop_index("ix_benchmark_opt_ins_opted_region", table_name="benchmark_opt_ins")
    op.drop_index(op.f("ix_benchmark_opt_ins_farm_id"), table_name="benchmark_opt_ins")
    op.drop_table("benchmark_opt_ins")

    bind = op.get_bind()
    postgresql.ENUM(name="benchmark_metric_code", create_type=False).drop(bind, checkfirst=True)
