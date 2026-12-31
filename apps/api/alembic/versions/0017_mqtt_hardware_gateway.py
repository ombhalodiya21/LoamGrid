# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Extend devices for MQTT hardware gateway and create mqtt_ingest_logs table.

Revision ID: 0017_mqtt_hardware_gateway
Revises: 0016_vra_prescriptions
Create Date: 2026-12-31 04:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017_mqtt_hardware_gateway"
down_revision = "0016_vra_prescriptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    mqtt_payload_profile_enum = postgresql.ENUM(
        "loamgrid_v1",
        "flat_kv_json",
        "ttn_lorawan_uplink",
        name="mqtt_payload_profile",
        create_type=False,
    )
    mqtt_ingest_status_enum = postgresql.ENUM(
        "accepted",
        "rejected_auth",
        "rejected_virtual",
        "rejected_validation",
        "rejected_rate_limit",
        "rejected_interval",
        name="mqtt_ingest_status",
        create_type=False,
    )

    bind = op.get_bind()
    mqtt_payload_profile_enum.create(bind, checkfirst=True)
    mqtt_ingest_status_enum.create(bind, checkfirst=True)

    op.add_column(
        "devices",
        sa.Column(
            "mqtt_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "devices",
        sa.Column("mqtt_topic_prefix", sa.String(length=180), nullable=True),
    )
    op.add_column(
        "devices",
        sa.Column(
            "mqtt_payload_profile",
            mqtt_payload_profile_enum,
            server_default=sa.text("'loamgrid_v1'"),
            nullable=False,
        ),
    )
    op.add_column(
        "devices",
        sa.Column(
            "min_ingest_interval_seconds",
            sa.Integer(),
            server_default=sa.text("300"),
            nullable=False,
        ),
    )
    op.add_column(
        "devices",
        sa.Column("last_mqtt_ingest_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_devices_min_ingest_interval_range",
        "devices",
        "min_ingest_interval_seconds >= 60 AND min_ingest_interval_seconds <= 86400",
    )

    op.create_table(
        "mqtt_ingest_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "broker_source",
            sa.String(length=32),
            server_default=sa.text("'emqx_serverless'"),
            nullable=False,
        ),
        sa.Column("mqtt_topic", sa.String(length=240), nullable=True),
        sa.Column("mqtt_client_id", sa.String(length=128), nullable=True),
        sa.Column("device_code_claimed", sa.String(length=64), nullable=True),
        sa.Column("status", mqtt_ingest_status_enum, nullable=False),
        sa.Column(
            "readings_received",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "readings_ingested",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_detail", sa.String(length=240), nullable=True),
        sa.Column(
            "payload_bytes",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_mqtt_ingest_logs_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_mqtt_ingest_logs_device_id_devices"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mqtt_ingest_logs")),
    )
    op.create_index(
        op.f("ix_mqtt_ingest_logs_farm_id"),
        "mqtt_ingest_logs",
        ["farm_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mqtt_ingest_logs_device_id"),
        "mqtt_ingest_logs",
        ["device_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mqtt_ingest_logs_received_at"),
        "mqtt_ingest_logs",
        ["received_at"],
        unique=False,
    )
    op.create_index(
        "ix_mqtt_ingest_logs_farm_received_desc",
        "mqtt_ingest_logs",
        ["farm_id", sa.literal_column("received_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_mqtt_ingest_logs_device_received_desc",
        "mqtt_ingest_logs",
        ["device_id", sa.literal_column("received_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_mqtt_ingest_logs_device_received_desc", table_name="mqtt_ingest_logs")
    op.drop_index("ix_mqtt_ingest_logs_farm_received_desc", table_name="mqtt_ingest_logs")
    op.drop_index(op.f("ix_mqtt_ingest_logs_received_at"), table_name="mqtt_ingest_logs")
    op.drop_index(op.f("ix_mqtt_ingest_logs_device_id"), table_name="mqtt_ingest_logs")
    op.drop_index(op.f("ix_mqtt_ingest_logs_farm_id"), table_name="mqtt_ingest_logs")
    op.drop_table("mqtt_ingest_logs")

    op.drop_constraint("ck_devices_min_ingest_interval_range", "devices", type_="check")
    op.drop_column("devices", "last_mqtt_ingest_at")
    op.drop_column("devices", "min_ingest_interval_seconds")
    op.drop_column("devices", "mqtt_payload_profile")
    op.drop_column("devices", "mqtt_topic_prefix")
    op.drop_column("devices", "mqtt_enabled")

    bind = op.get_bind()
    postgresql.ENUM(name="mqtt_ingest_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="mqtt_payload_profile", create_type=False).drop(bind, checkfirst=True)
