# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create advisories, field_tasks, notification_preferences, and digest_deliveries.

Revision ID: 0013_advisories_tasks_digests
Revises: 0012_operations_inventory_econ
Create Date: 2026-12-26 13:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_advisories_tasks_digests"
down_revision = "0012_operations_inventory_econ"
branch_labels = None
depends_on = None


def upgrade() -> None:
    advisory_severity_enum = postgresql.ENUM(
        "info",
        "moderate",
        "high",
        name="advisory_severity",
        create_type=False,
    )
    advisory_status_enum = postgresql.ENUM(
        "open",
        "acknowledged",
        "resolved",
        "dismissed",
        name="advisory_status",
        create_type=False,
    )
    task_priority_enum = postgresql.ENUM(
        "low",
        "medium",
        "high",
        "urgent",
        name="task_priority",
        create_type=False,
    )
    task_status_enum = postgresql.ENUM(
        "todo",
        "in_progress",
        "done",
        "cancelled",
        name="task_status",
        create_type=False,
    )
    digest_frequency_enum = postgresql.ENUM(
        "off",
        "daily",
        "weekly",
        name="digest_frequency",
        create_type=False,
    )

    bind = op.get_bind()
    advisory_severity_enum.create(bind, checkfirst=True)
    advisory_status_enum.create(bind, checkfirst=True)
    task_priority_enum.create(bind, checkfirst=True)
    task_status_enum.create(bind, checkfirst=True)
    digest_frequency_enum.create(bind, checkfirst=True)

    op.create_table(
        "advisories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("fingerprint", sa.String(length=160), nullable=False),
        sa.Column("severity", advisory_severity_enum, nullable=False),
        sa.Column(
            "status",
            advisory_status_enum,
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column("epistemic_badge", sa.String(length=24), nullable=False),
        sa.Column("data_kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column(
            "method_version",
            sa.String(length=64),
            server_default=sa.text("'advisory-rules-v1.0'"),
            nullable=False,
        ),
        sa.Column(
            "thresholds_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "evidence_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("advisory_boundary_note", sa.String(length=320), nullable=False),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_reason", sa.String(length=240), nullable=True),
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
            name=op.f("fk_advisories_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_advisories_parcel_id_parcels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["acknowledged_by_user_id"],
            ["users.id"],
            name=op.f("fk_advisories_acknowledged_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_advisories")),
    )
    op.create_index(op.f("ix_advisories_farm_id"), "advisories", ["farm_id"], unique=False)
    op.create_index(op.f("ix_advisories_parcel_id"), "advisories", ["parcel_id"], unique=False)
    op.create_index(
        "uq_advisories_active_fingerprint",
        "advisories",
        ["farm_id", "fingerprint"],
        unique=True,
        postgresql_where=sa.text("status IN ('open', 'acknowledged')"),
    )
    op.create_index(
        "ix_advisories_farm_status_sev_eval_desc",
        "advisories",
        ["farm_id", "status", "severity", sa.literal_column("last_evaluated_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_advisories_parcel_status",
        "advisories",
        ["parcel_id", "status"],
        unique=False,
    )

    op.create_table(
        "field_tasks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("advisory_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "category",
            sa.String(length=48),
            server_default=sa.text("'inspection'"),
            nullable=False,
        ),
        sa.Column(
            "priority",
            task_priority_enum,
            server_default=sa.text("'medium'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            task_status_enum,
            server_default=sa.text("'todo'"),
            nullable=False,
        ),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("assigned_to_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("completed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completion_notes", sa.Text(), nullable=True),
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
            name=op.f("fk_field_tasks_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_field_tasks_parcel_id_parcels"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["advisory_id"],
            ["advisories.id"],
            name=op.f("fk_field_tasks_advisory_id_advisories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_to_user_id"],
            ["users.id"],
            name=op.f("fk_field_tasks_assigned_to_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_field_tasks_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["completed_by_user_id"],
            ["users.id"],
            name=op.f("fk_field_tasks_completed_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_field_tasks")),
    )
    op.create_index(op.f("ix_field_tasks_farm_id"), "field_tasks", ["farm_id"], unique=False)
    op.create_index(op.f("ix_field_tasks_parcel_id"), "field_tasks", ["parcel_id"], unique=False)
    op.create_index(op.f("ix_field_tasks_advisory_id"), "field_tasks", ["advisory_id"], unique=False)
    op.create_index(op.f("ix_field_tasks_due_date"), "field_tasks", ["due_date"], unique=False)
    op.create_index(
        op.f("ix_field_tasks_assigned_to_user_id"),
        "field_tasks",
        ["assigned_to_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_field_tasks_farm_status_due",
        "field_tasks",
        ["farm_id", "status", sa.literal_column("due_date ASC")],
        unique=False,
    )
    op.create_index(
        "ix_field_tasks_assigned_status",
        "field_tasks",
        ["assigned_to_user_id", "status"],
        unique=False,
    )

    op.create_table(
        "notification_preferences",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "digest_frequency",
            digest_frequency_enum,
            server_default=sa.text("'off'"),
            nullable=False,
        ),
        sa.Column(
            "digest_hour_local",
            sa.Integer(),
            server_default=sa.text("7"),
            nullable=False,
        ),
        sa.Column(
            "digest_weekday",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "include_open_advisories",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "include_due_tasks",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "include_low_stock",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "send_when_empty",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("last_digest_sent_at", sa.DateTime(timezone=True), nullable=True),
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
            "digest_hour_local >= 0 AND digest_hour_local <= 23",
            name=op.f("ck_notification_preferences_digest_hour_range"),
        ),
        sa.CheckConstraint(
            "digest_weekday >= 0 AND digest_weekday <= 6",
            name=op.f("ck_notification_preferences_digest_weekday_range"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notification_preferences_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_notification_preferences_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification_preferences")),
        sa.UniqueConstraint("user_id", "farm_id", name="uq_notification_prefs_user_farm"),
    )

    op.create_table(
        "digest_deliveries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("digest_local_date", sa.Date(), nullable=False),
        sa.Column(
            "delivery_kind",
            sa.String(length=24),
            server_default=sa.text("'scheduled'"),
            nullable=False,
        ),
        sa.Column(
            "advisory_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "due_task_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'sent'"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_digest_deliveries_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_digest_deliveries_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_digest_deliveries")),
    )
    op.create_index(
        "uq_digest_deliveries_scheduled_once",
        "digest_deliveries",
        ["user_id", "farm_id", "digest_local_date"],
        unique=True,
        postgresql_where=sa.text("delivery_kind = 'scheduled'"),
    )
    op.create_index(
        "ix_digest_deliveries_farm_date",
        "digest_deliveries",
        ["farm_id", sa.literal_column("digest_local_date DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_digest_deliveries_farm_date", table_name="digest_deliveries")
    op.drop_index("uq_digest_deliveries_scheduled_once", table_name="digest_deliveries")
    op.drop_table("digest_deliveries")

    op.drop_table("notification_preferences")

    op.drop_index("ix_field_tasks_assigned_status", table_name="field_tasks")
    op.drop_index("ix_field_tasks_farm_status_due", table_name="field_tasks")
    op.drop_index(op.f("ix_field_tasks_assigned_to_user_id"), table_name="field_tasks")
    op.drop_index(op.f("ix_field_tasks_due_date"), table_name="field_tasks")
    op.drop_index(op.f("ix_field_tasks_advisory_id"), table_name="field_tasks")
    op.drop_index(op.f("ix_field_tasks_parcel_id"), table_name="field_tasks")
    op.drop_index(op.f("ix_field_tasks_farm_id"), table_name="field_tasks")
    op.drop_table("field_tasks")

    op.drop_index("ix_advisories_parcel_status", table_name="advisories")
    op.drop_index("ix_advisories_farm_status_sev_eval_desc", table_name="advisories")
    op.drop_index("uq_advisories_active_fingerprint", table_name="advisories")
    op.drop_index(op.f("ix_advisories_parcel_id"), table_name="advisories")
    op.drop_index(op.f("ix_advisories_farm_id"), table_name="advisories")
    op.drop_table("advisories")

    bind = op.get_bind()
    postgresql.ENUM(name="digest_frequency", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="task_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="task_priority", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="advisory_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="advisory_severity", create_type=False).drop(bind, checkfirst=True)
