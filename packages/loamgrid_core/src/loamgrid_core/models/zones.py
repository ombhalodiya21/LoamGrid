# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum
from typing import Any

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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


class ZoneMapStatus(str, Enum):
    """Lifecycle status for a parcel management zone clustering run."""

    QUEUED = "queued"
    RUNNING = "running"
    READY = "ready"
    INSUFFICIENT_INPUTS = "insufficient_inputs"
    FAILED = "failed"


class ZoneClusteringMethod(str, Enum):
    """Deterministic clustering algorithm version identifier."""

    KMEANS_QUANTILE_SEEDED = "kmeans_quantile_seeded"


zone_map_status_enum = ENUM(
    *[s.value for s in ZoneMapStatus],
    name="zone_map_status",
    create_type=False,
)

zone_clustering_method_enum = ENUM(
    *[m.value for m in ZoneClusteringMethod],
    name="zone_clustering_method",
    create_type=False,
)


class ZoneMap(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Multi-date Sentinel-2 clustered management zone map scoped to a parcel."""

    __tablename__ = "zone_maps"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    season_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    status: Mapped[ZoneMapStatus] = mapped_column(
        ENUM(
            ZoneMapStatus,
            name="zone_map_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=ZoneMapStatus.QUEUED,
        server_default=text("'queued'"),
    )
    clustering_method: Mapped[ZoneClusteringMethod] = mapped_column(
        ENUM(
            ZoneClusteringMethod,
            name="zone_clustering_method",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=ZoneClusteringMethod.KMEANS_QUANTILE_SEEDED,
        server_default=text("'kmeans_quantile_seeded'"),
    )
    method_version: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="management-zones-kmeans-v1.0",
        server_default=text("'management-zones-kmeans-v1.0'"),
    )
    target_zone_count: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_zone_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    index_codes_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    min_scenes_required: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default=text("3"),
    )
    min_valid_pixel_fraction: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.50,
        server_default=text("0.5"),
    )
    despeckle_passes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=2,
        server_default=text("2"),
    )
    min_zone_pixels: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=9,
        server_default=text("9"),
    )
    source_scene_ids_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    source_scene_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    effective_native_resolution_m: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10,
        server_default=text("10"),
    )
    output_resolution_m: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10,
        server_default=text("10"),
    )
    resampling_method: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="native_10m",
        server_default=text("'native_10m'"),
    )
    valid_composite_pixel_fraction: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=None
    )
    is_user_edited: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    status_reason: Mapped[str | None] = mapped_column(String(280), nullable=True, default=None)
    assumptions_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint(
            "target_zone_count >= 2 AND target_zone_count <= 5",
            name="ck_zone_maps_target_zone_count_range",
        ),
        Index(
            "ix_zone_maps_parcel_created_archived",
            "parcel_id",
            desc("created_at"),
            "archived_at",
        ),
        Index(
            "ix_zone_maps_farm_status_archived",
            "farm_id",
            "status",
            "archived_at",
        ),
    )


class ManagementZone(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Individual vectorized management zone polygon clipped strictly inside a parcel boundary."""

    __tablename__ = "management_zones"

    zone_map_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("zone_maps.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    zone_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    zone_code: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), nullable=False)
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("MULTIPOLYGON", srid=4326, spatial_index=True),
        nullable=False,
    )
    area_ha: Mapped[float] = mapped_column(Float, nullable=False)
    area_pct: Mapped[float] = mapped_column(Float, nullable=False)
    pixel_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    primary_index_mean: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    primary_index_std: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    primary_index_p10: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    primary_index_p90: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    index_stats_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    is_user_edited: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    merged_from_codes_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)

    __table_args__ = (
        UniqueConstraint("zone_map_id", "zone_rank", name="uq_management_zones_map_rank"),
        Index("ix_management_zones_map_rank", "zone_map_id", "zone_rank"),
    )
