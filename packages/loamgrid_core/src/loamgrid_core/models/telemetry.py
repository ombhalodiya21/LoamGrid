# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class DeviceType(str, Enum):
    """Supported physical and virtual field telemetry device classes."""

    SOIL_PROBE = "soil_probe"
    WEATHER_STATION = "weather_station"
    RAIN_GAUGE = "rain_gauge"
    FLOW_METER = "flow_meter"
    VIRTUAL_NODE = "virtual_node"


class DeviceStatus(str, Enum):
    """Telemetry device lifecycle state."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"


class SensorDataKind(str, Enum):
    """Strictly separated telemetry origin kind (never blended)."""

    OBSERVED = "observed"
    SIMULATED = "simulated"


class SensorMetricCode(str, Enum):
    """Canonical physical and synthetic sensor telemetry metric channels."""

    SOIL_MOISTURE_PCT = "soil_moisture_pct"
    SOIL_TEMP_C = "soil_temp_c"
    SOIL_EC_DS_M = "soil_ec_ds_m"
    RAINFALL_MM = "rainfall_mm"
    AIR_TEMP_C = "air_temp_c"
    AIR_RH_PCT = "air_rh_pct"
    BATTERY_PCT = "battery_pct"


device_type_enum = ENUM(
    *[m.value for m in DeviceType],
    name="device_type",
    create_type=False,
)

device_status_enum = ENUM(
    *[m.value for m in DeviceStatus],
    name="device_status",
    create_type=False,
)

sensor_data_kind_enum = ENUM(
    *[m.value for m in SensorDataKind],
    name="sensor_data_kind",
    create_type=False,
)

sensor_metric_code_enum = ENUM(
    *[m.value for m in SensorMetricCode],
    name="sensor_metric_code",
    create_type=False,
)


class Device(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Physical field IoT sensor or deterministic virtual simulator node."""

    __tablename__ = "devices"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    device_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    device_type: Mapped[DeviceType] = mapped_column(
        ENUM(
            DeviceType,
            name="device_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=True),
        nullable=False,
    )
    within_parcel_boundary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    is_virtual: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    status: Mapped[DeviceStatus] = mapped_column(
        ENUM(
            DeviceStatus,
            name="device_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=DeviceStatus.ACTIVE,
        server_default=text("'active'"),
    )
    credential_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    credential_prefix: Mapped[str | None] = mapped_column(String(16), nullable=True, default=None)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index(
            "uq_devices_active_farm_code",
            "farm_id",
            "device_code",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
            sqlite_where=text("archived_at IS NULL"),
        ),
        Index(
            "ix_devices_farm_parcel_archived",
            "farm_id",
            "parcel_id",
            "archived_at",
        ),
    )


class SensorReading(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Time-series telemetry point strictly separated by data_kind (observed vs. simulated)."""

    __tablename__ = "sensor_readings"

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    parcel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    data_kind: Mapped[SensorDataKind] = mapped_column(
        ENUM(
            SensorDataKind,
            name="sensor_data_kind",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    metric_code: Mapped[SensorMetricCode] = mapped_column(
        ENUM(
            SensorMetricCode,
            name="sensor_metric_code",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_tag: Mapped[str] = mapped_column(String(64), nullable=False)
    scenario_name: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    quality_flag: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="ok",
        server_default=text("'ok'"),
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    __table_args__ = (
        UniqueConstraint(
            "device_id",
            "data_kind",
            "metric_code",
            "observed_at",
            name="uq_sensor_readings_dedupe",
        ),
        Index(
            "ix_sensor_readings_device_observed_desc",
            "device_id",
            desc("observed_at"),
        ),
        Index(
            "ix_sensor_readings_parcel_kind_metric_observed_desc",
            "parcel_id",
            "data_kind",
            "metric_code",
            desc("observed_at"),
        ),
        Index(
            "ix_sensor_readings_farm_observed_desc",
            "farm_id",
            desc("observed_at"),
        ),
    )
