# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create research_exports table and export_format / export_status enums.

Revision ID: 0010_research_exports
Revises: 0009_devices_and_sensor_readings
Create Date: 2026-12-25 14:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_research_exports"
down_revision = "0009_devices_and_sensor_readings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    export_format_enum = postgresql.ENUM(
        "geojson",
        "csv",
        "json",
        name="export_format",
        create_type=False,
    )
    export_status_enum = postgresql.ENUM(
        "queued",
        "running",
        "succeeded",
        "failed",
        "expired",
        name="export_status",
        create_type=False,
    )

    bind = op.get_bind()
    export_format_enum.create(bind, checkfirst=True)
    export_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "research_exports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("format", export_format_enum, nullable=False),
        sa.Column(
            "status",
            export_status_enum,
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("domains_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("filters_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("object_key", sa.String(length=320), nullable=True),
        sa.Column("filename", sa.String(length=180), nullable=True),
        sa.Column("mime_type", sa.String(length=80), nullable=True),
        sa.Column("byte_size", sa.BigInteger(), nullable=True),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
        sa.Column(
            "row_counts_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "provenance_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=240), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_research_exports_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.id"],
            name=op.f("fk_research_exports_requested_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_research_exports_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_exports")),
        sa.UniqueConstraint("object_key", name=op.f("uq_research_exports_object_key")),
    )
    op.create_index(
        op.f("ix_research_exports_farm_id"),
        "research_exports",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_exports_job_id"),
        "research_exports",
        ["job_id"],
        unique=False,
    )
    op.create_index(
        "ix_research_exports_farm_created_desc",
        "research_exports",
        ["farm_id", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_research_exports_status_expires",
        "research_exports",
        ["status", "expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_research_exports_status_expires", table_name="research_exports")
    op.drop_index("ix_research_exports_farm_created_desc", table_name="research_exports")
    op.drop_index(op.f("ix_research_exports_job_id"), table_name="research_exports")
    op.drop_index(op.f("ix_research_exports_farm_id"), table_name="research_exports")
    op.drop_table("research_exports")

    bind = op.get_bind()
    postgresql.ENUM(name="export_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="export_format", create_type=False).drop(bind, checkfirst=True)
