# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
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


class FieldEventCategory(str, Enum):
    """Canonical field scouting & observation categories."""

    SCOUTING = "scouting"
    PEST_DISEASE = "pest_disease"
    WATER_IRRIGATION = "water_irrigation"
    CROP_STAGE = "crop_stage"
    SOIL_OBSERVATION = "soil_observation"
    DAMAGE_WEATHER = "damage_weather"
    MAINTENANCE = "maintenance"
    GENERAL_NOTE = "general_note"


class FieldEventSeverity(str, Enum):
    """Field observation severity level."""

    INFO = "info"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class LocationSource(str, Enum):
    """Provenance of the field event point coordinates."""

    GPS_LIVE = "gps_live"
    MAP_PIN = "map_pin"
    PARCEL_LABEL_POINT = "parcel_label_point"


class AttachmentStatus(str, Enum):
    """Attachment lifecycle states from direct upload to EXIF-sanitized availability."""

    PENDING_UPLOAD = "pending_upload"
    PROCESSING_EXIF = "processing_exif"
    READY = "ready"
    REJECTED = "rejected"


field_event_category_enum = ENUM(
    *[m.value for m in FieldEventCategory],
    name="field_event_category",
    create_type=False,
)

field_event_severity_enum = ENUM(
    *[m.value for m in FieldEventSeverity],
    name="field_event_severity",
    create_type=False,
)

location_source_enum = ENUM(
    *[m.value for m in LocationSource],
    name="location_source",
    create_type=False,
)

attachment_status_enum = ENUM(
    *[m.value for m in AttachmentStatus],
    name="attachment_status",
    create_type=False,
)


class FieldEvent(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Offline-first field scouting observation bound to a parcel and GPS/map location."""

    __tablename__ = "field_events"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    season_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    client_event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    category: Mapped[FieldEventCategory] = mapped_column(
        ENUM(
            FieldEventCategory,
            name="field_event_category",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    severity: Mapped[FieldEventSeverity] = mapped_column(
        ENUM(
            FieldEventSeverity,
            name="field_event_severity",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=FieldEventSeverity.INFO,
        server_default=text("'info'"),
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    tags_json: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=True),
        nullable=False,
    )
    within_parcel_boundary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
    gps_accuracy_m: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
        default=None,
    )
    location_source: Mapped[LocationSource] = mapped_column(
        ENUM(
            LocationSource,
            name="location_source",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=LocationSource.GPS_LIVE,
        server_default=text("'gps_live'"),
    )
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        UniqueConstraint(
            "farm_id",
            "client_event_id",
            name="uq_field_events_farm_client_id",
        ),
        Index("ix_field_events_farm_id", "farm_id"),
        Index("ix_field_events_parcel_id", "parcel_id"),
        Index(
            "ix_field_events_parcel_observed_desc",
            "parcel_id",
            desc("observed_at"),
            "archived_at",
        ),
        Index(
            "ix_field_events_farm_updated_desc",
            "farm_id",
            desc("updated_at"),
        ),
    )


class Attachment(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Photo attachment linked to a field event; raw uploads are sanitized to remove EXIF."""

    __tablename__ = "attachments"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    field_event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("field_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        default=None,
    )
    status: Mapped[AttachmentStatus] = mapped_column(
        ENUM(
            AttachmentStatus,
            name="attachment_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=AttachmentStatus.PENDING_UPLOAD,
        server_default=text("'pending_upload'"),
    )
    original_filename: Mapped[str] = mapped_column(String(180), nullable=False)
    declared_mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_mime_type: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    staging_object_key: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        default=None,
    )
    object_key: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        unique=True,
        default=None,
    )
    thumbnail_object_key: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        unique=True,
        default=None,
    )
    byte_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    width_px: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    height_px: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    sha256_checksum: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    exif_stripped: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    exif_stripped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    rejection_reason: Mapped[str | None] = mapped_column(
        String(240),
        nullable=True,
        default=None,
    )
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index("ix_attachments_farm_id", "farm_id"),
        Index("ix_attachments_field_event_id", "field_event_id"),
        Index(
            "uq_attachments_farm_client_id",
            "farm_id",
            "client_attachment_id",
            unique=True,
            postgresql_where=text("client_attachment_id IS NOT NULL"),
            sqlite_where=text("client_attachment_id IS NOT NULL"),
        ),
        Index(
            "ix_attachments_event_status_archived",
            "field_event_id",
            "status",
            "archived_at",
        ),
    )
