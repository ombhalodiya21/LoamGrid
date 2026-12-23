# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create weather_records and water_balances tables and enums.

Revision ID: 0006_weather_and_water_balance
Revises: 0005_enrichment_circuits
Create Date: 2026-12-23 09:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_weather_and_water_balance"
down_revision = "0005_enrichment_circuits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    weather_data_kind_enum = postgresql.ENUM(
        "observed",
        "forecast",
        "reanalysis",
        name="weather_data_kind",
        create_type=False,
    )
    weather_granularity_enum = postgresql.ENUM(
        "daily",
        "hourly",
        name="weather_granularity",
        create_type=False,
    )
    water_balance_status_enum = postgresql.ENUM(
        "computed",
        "insufficient_inputs",
        name="water_balance_status",
        create_type=False,
    )

    bind = op.get_bind()
    weather_data_kind_enum.create(bind, checkfirst=True)
    weather_granularity_enum.create(bind, checkfirst=True)
    water_balance_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "weather_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("data_kind", weather_data_kind_enum, nullable=False),
        sa.Column("granularity", weather_granularity_enum, nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("timezone_name", sa.String(length=64), nullable=False),
        sa.Column("elevation_m", sa.Float(), nullable=True),
        sa.Column("temp_c", sa.Float(), nullable=True),
        sa.Column("tmin_c", sa.Float(), nullable=True),
        sa.Column("tmax_c", sa.Float(), nullable=True),
        sa.Column("rh_pct", sa.Float(), nullable=True),
        sa.Column("rh_min_pct", sa.Float(), nullable=True),
        sa.Column("rh_max_pct", sa.Float(), nullable=True),
        sa.Column("precip_mm", sa.Float(), nullable=True),
        sa.Column("precip_prob_pct", sa.Float(), nullable=True),
        sa.Column("wind_10m_ms", sa.Float(), nullable=True),
        sa.Column("wind_gust_10m_ms", sa.Float(), nullable=True),
        sa.Column("wind_2m_ms", sa.Float(), nullable=True),
        sa.Column("solar_rad_mj_m2", sa.Float(), nullable=True),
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
            name=op.f("fk_weather_records_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_weather_records_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_weather_records")),
        sa.UniqueConstraint(
            "parcel_id",
            "provider",
            "data_kind",
            "granularity",
            "observed_at",
            name="uq_weather_records_key",
        ),
    )

    op.create_index(
        "ix_weather_records_parcel_gran_kind_date",
        "weather_records",
        ["parcel_id", "granularity", "data_kind", "local_date"],
        unique=False,
    )
    op.create_index(
        "ix_weather_records_parcel_gran_obs_desc",
        "weather_records",
        ["parcel_id", "granularity", sa.literal_column("observed_at DESC")],
        unique=False,
    )

    op.create_table(
        "water_balances",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("season_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("balance_date", sa.Date(), nullable=False),
        sa.Column("weather_data_kind", weather_data_kind_enum, nullable=False),
        sa.Column("weather_provider", sa.String(length=64), nullable=False),
        sa.Column("et0_mm", sa.Float(), nullable=True),
        sa.Column("kc", sa.Float(), nullable=True),
        sa.Column("etc_mm", sa.Float(), nullable=True),
        sa.Column("crop_stage", sa.String(length=24), nullable=True),
        sa.Column("precip_mm", sa.Float(), nullable=True),
        sa.Column("effective_precip_mm", sa.Float(), nullable=True),
        sa.Column(
            "irrigation_mm",
            sa.Float(),
            server_default=sa.text("0.0"),
            nullable=False,
        ),
        sa.Column("daily_balance_mm", sa.Float(), nullable=True),
        sa.Column("cumulative_deficit_mm", sa.Float(), nullable=True),
        sa.Column("gdd_daily", sa.Float(), nullable=True),
        sa.Column("gdd_cumulative", sa.Float(), nullable=True),
        sa.Column("status", water_balance_status_enum, nullable=False),
        sa.Column(
            "missing_inputs",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("method_version", sa.String(length=64), nullable=False),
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
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_water_balances_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_water_balances_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["season_id"],
            ["seasons.id"],
            name=op.f("fk_water_balances_season_id_seasons"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_water_balances")),
        sa.UniqueConstraint(
            "parcel_id",
            "season_id",
            "balance_date",
            name="uq_water_balances_parcel_season_date",
        ),
    )

    op.create_index(
        "ix_water_balances_parcel_season_date",
        "water_balances",
        ["parcel_id", "season_id", "balance_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_water_balances_parcel_season_date", table_name="water_balances")
    op.drop_table("water_balances")

    op.drop_index("ix_weather_records_parcel_gran_obs_desc", table_name="weather_records")
    op.drop_index("ix_weather_records_parcel_gran_kind_date", table_name="weather_records")
    op.drop_table("weather_records")

    bind = op.get_bind()
    postgresql.ENUM(name="water_balance_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="weather_granularity", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="weather_data_kind", create_type=False).drop(bind, checkfirst=True)
