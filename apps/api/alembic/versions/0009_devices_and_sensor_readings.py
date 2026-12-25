# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Create devices and sensor_readings tables and telemetry enums.

Revision ID: 0009_devices_and_sensor_readings
Revises: 0008_satellite_remote_sensing
Create Date: 2026-12-25 10:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision = "0009_devices_and_sensor_readings"
down_revision = "0008_satellite_remote_sensing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    device_type_enum = postgresql.ENUM(
        "soil_probe",
        "weather_station",
        "rain_gauge",
        "flow_meter",
        "virtual_node",
        name="device_type",
        create_type=False,
    )
    device_status_enum = postgresql.ENUM(
        "active",
        "inactive",
        "archived",
        name="device_status",
        create_type=False,
    )
    sensor_data_kind_enum = postgresql.ENUM(
        "observed",
        "simulated",
        name="sensor_data_kind",
        create_type=False,
    )
    sensor_metric_code_enum = postgresql.ENUM(
        "soil_moisture_pct",
        "soil_temp_c",
        "soil_ec_ds_m",
        "rainfall_mm",
        "air_temp_c",
        "air_rh_pct",
        "battery_pct",
        name="sensor_metric_code",
        create_type=False,
    )

    bind = op.get_bind()
    device_type_enum.create(bind, checkfirst=True)
    device_status_enum.create(bind, checkfirst=True)
    sensor_data_kind_enum.create(bind, checkfirst=True)
    sensor_metric_code_enum.create(bind, checkfirst=True)

    op.create_table(
        "devices",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("device_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("device_type", device_type_enum, nullable=False),
        sa.Column(
            "location",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=True),
            nullable=False,
        ),
        sa.Column(
            "within_parcel_boundary",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "is_virtual",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "status",
            device_status_enum,
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("credential_hash", sa.String(length=128), nullable=True),
        sa.Column("credential_prefix", sa.String(length=16), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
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
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_devices_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_devices_parcel_id_parcels"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_devices_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
    )
    op.create_index(op.f("ix_devices_farm_id"), "devices", ["farm_id"], unique=False)
    op.create_index(op.f("ix_devices_parcel_id"), "devices", ["parcel_id"], unique=False)
    op.create_index(
        "uq_devices_active_farm_code",
        "devices",
        ["farm_id", "device_code"],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL"),
    )
    op.create_index(
        "ix_devices_farm_parcel_archived",
        "devices",
        ["farm_id", "parcel_id", "archived_at"],
        unique=False,
    )

    op.create_table(
        "sensor_readings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("farm_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parcel_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("data_kind", sensor_data_kind_enum, nullable=False),
        sa.Column("metric_code", sensor_metric_code_enum, nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_tag", sa.String(length=64), nullable=False),
        sa.Column("scenario_name", sa.String(length=32), nullable=True),
        sa.Column(
            "quality_flag",
            sa.String(length=24),
            server_default=sa.text("'ok'"),
            nullable=False,
        ),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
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
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_sensor_readings_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["farm_id"],
            ["farms.id"],
            name=op.f("fk_sensor_readings_farm_id_farms"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parcel_id"],
            ["parcels.id"],
            name=op.f("fk_sensor_readings_parcel_id_parcels"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sensor_readings")),
        sa.UniqueConstraint(
            "device_id",
            "data_kind",
            "metric_code",
            "observed_at",
            name="uq_sensor_readings_dedupe",
        ),
    )
    op.create_index(
        "ix_sensor_readings_device_observed_desc",
        "sensor_readings",
        ["device_id", sa.literal_column("observed_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_sensor_readings_parcel_kind_metric_observed_desc",
        "sensor_readings",
        ["parcel_id", "data_kind", "metric_code", sa.literal_column("observed_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_sensor_readings_farm_observed_desc",
        "sensor_readings",
        ["farm_id", sa.literal_column("observed_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_sensor_readings_farm_observed_desc", table_name="sensor_readings")
    op.drop_index(
        "ix_sensor_readings_parcel_kind_metric_observed_desc",
        table_name="sensor_readings",
    )
    op.drop_index("ix_sensor_readings_device_observed_desc", table_name="sensor_readings")
    op.drop_table("sensor_readings")

    op.drop_index("ix_devices_farm_parcel_archived", table_name="devices")
    op.drop_index("uq_devices_active_farm_code", table_name="devices")
    op.drop_index(op.f("ix_devices_parcel_id"), table_name="devices")
    op.drop_index(op.f("ix_devices_farm_id"), table_name="devices")
    op.drop_table("devices")

    bind = op.get_bind()
    postgresql.ENUM(name="sensor_metric_code", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="sensor_data_kind", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="device_status", create_type=False).drop(bind, checkfirst=True)
    postgresql.ENUM(name="device_type", create_type=False).drop(bind, checkfirst=True)
