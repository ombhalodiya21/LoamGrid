# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Extend jobs with provider/progress/dedupe and add provider_circuits & provider_rate_windows.

Revision ID: 0005_enrichment_circuits
Revises: 0004_parcels_features_seasons
Create Date: 2026-12-22 10:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_enrichment_circuits"
down_revision = "0004_parcels_features_seasons"
branch_labels = None
depends_on = None

SEEDED_PROVIDERS: tuple[str, ...] = (
    "open_meteo",
    "nasa_power",
    "soilgrids",
    "planetary_computer",
)


def upgrade() -> None:
    circuit_state_enum = postgresql.ENUM(
        "closed",
        "open",
        "half_open",
        name="circuit_state",
        create_type=False,
    )
    circuit_state_enum.create(op.get_bind(), checkfirst=True)

    op.add_column("jobs", sa.Column("provider", sa.String(length=64), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("triggered_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "progress_pct",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.add_column("jobs", sa.Column("stage_label", sa.String(length=80), nullable=True))

    op.create_foreign_key(
        op.f("fk_jobs_triggered_by_user_id_users"),
        "jobs",
        "users",
        ["triggered_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_jobs_progress_pct_range",
        "jobs",
        "progress_pct >= 0 AND progress_pct <= 100",
    )

    op.create_index(
        "uq_jobs_active_dedupe_key",
        "jobs",
        ["dedupe_key"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running') AND dedupe_key IS NOT NULL"),
    )
    op.create_index(
        "ix_jobs_farm_created_desc",
        "jobs",
        ["farm_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_jobs_resource_created_desc",
        "jobs",
        ["resource_type", "resource_id", sa.literal_column("created_at DESC")],
        unique=False,
    )

    op.create_table(
        "provider_circuits",
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column(
            "state",
            circuit_state_enum,
            server_default=sa.text("'closed'"),
            nullable=False,
        ),
        sa.Column(
            "consecutive_failures",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "failure_threshold",
            sa.Integer(),
            server_default=sa.text("4"),
            nullable=False,
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("last_error_message", sa.String(length=255), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("provider", name=op.f("pk_provider_circuits")),
    )

    op.create_table(
        "provider_rate_windows",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "request_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_rate_windows")),
        sa.UniqueConstraint("provider", "window_start", name="uq_provider_rate_window"),
    )

    bind = op.get_bind()
    seed_stmt = sa.text(
        """
        INSERT INTO provider_circuits (provider, state, consecutive_failures, failure_threshold)
        VALUES (:provider, 'closed', 0, 4)
        ON CONFLICT (provider) DO NOTHING
        """
    )
    for provider_name in SEEDED_PROVIDERS:
        bind.execute(seed_stmt, {"provider": provider_name})


def downgrade() -> None:
    op.drop_table("provider_rate_windows")
    op.drop_table("provider_circuits")

    op.drop_index("ix_jobs_resource_created_desc", table_name="jobs")
    op.drop_index("ix_jobs_farm_created_desc", table_name="jobs")
    op.drop_index("uq_jobs_active_dedupe_key", table_name="jobs")

    op.drop_constraint("ck_jobs_progress_pct_range", "jobs", type_="check")
    op.drop_constraint(
        op.f("fk_jobs_triggered_by_user_id_users"),
        "jobs",
        type_="foreignkey",
    )

    op.drop_column("jobs", "stage_label")
    op.drop_column("jobs", "progress_pct")
    op.drop_column("jobs", "triggered_by_user_id")
    op.drop_column("jobs", "provider")

    postgresql.ENUM(name="circuit_state", create_type=False).drop(
        op.get_bind(),
        checkfirst=True,
    )
