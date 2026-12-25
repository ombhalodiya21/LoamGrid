# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class SatelliteSceneStatus(str, Enum):
    """Processing status for a parcel-scoped Sentinel-2 L2A scene evaluation."""

    READY = "ready"
    UNAVAILABLE_CLOUDY = "unavailable_cloudy"
    FAILED = "failed"


class SpectralIndexCode(str, Enum):
    """Supported parcel spectral index codes."""

    NDVI = "ndvi"
    NDMI = "ndmi"
    EVI = "evi"
    NDRE = "ndre"


class RasterAssetKind(str, Enum):
    """Persisted raster artifact kind in object storage."""

    COG_FLOAT32 = "cog_float32"
    OVERLAY_WEBP = "overlay_webp"


satellite_scene_status_enum = ENUM(
    *[s.value for s in SatelliteSceneStatus],
    name="satellite_scene_status",
    create_type=False,
)

spectral_index_code_enum = ENUM(
    *[c.value for c in SpectralIndexCode],
    name="spectral_index_code",
    create_type=False,
)

raster_asset_kind_enum = ENUM(
    *[k.value for k in RasterAssetKind],
    name="raster_asset_kind",
    create_type=False,
)


class SatelliteScene(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Parcel-scoped Copernicus Sentinel-2 L2A scene evaluation with SCL cloud gating."""

    __tablename__ = "satellite_scenes"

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
    provider: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="planetary_computer",
        server_default=text("'planetary_computer'"),
    )
    collection: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="sentinel-2-l2a",
        server_default=text("'sentinel-2-l2a'"),
    )
    stac_item_id: Mapped[str] = mapped_column(String(160), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processing_baseline: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    stac_cloud_cover_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    scl_mask_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="scl-mask-v1.0",
        server_default=text("'scl-mask-v1.0'"),
    )
    scl_excluded_classes: Mapped[list[int]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: [0, 1, 3, 8, 9, 10, 11],
    )
    total_parcel_pixels: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    valid_parcel_pixels: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    valid_pixel_fraction: Mapped[float] = mapped_column(Float, nullable=False)
    cloud_shadow_fraction: Mapped[float] = mapped_column(Float, nullable=False)
    nodata_fraction: Mapped[float] = mapped_column(Float, nullable=False)
    min_valid_fraction_threshold: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.50,
        server_default=text("0.5"),
    )
    status: Mapped[SatelliteSceneStatus] = mapped_column(
        ENUM(
            SatelliteSceneStatus,
            name="satellite_scene_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    unavailable_reason: Mapped[str | None] = mapped_column(String(240), nullable=True, default=None)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_stale_cache: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    __table_args__ = (
        UniqueConstraint("parcel_id", "stac_item_id", name="uq_satellite_scenes_parcel_item"),
        Index(
            "ix_satellite_scenes_parcel_acquired_desc",
            "parcel_id",
            desc("acquired_at"),
        ),
        Index(
            "ix_satellite_scenes_farm_acquired_desc",
            "farm_id",
            desc("acquired_at"),
        ),
    )


class RasterAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted masked Float32 COG or EPSG:3857 RGBA WebP overlay in object storage."""

    __tablename__ = "raster_assets"

    scene_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("satellite_scenes.id", ondelete="CASCADE"),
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
        index=True,
    )
    index_code: Mapped[SpectralIndexCode] = mapped_column(
        ENUM(
            SpectralIndexCode,
            name="spectral_index_code",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    asset_kind: Mapped[RasterAssetKind] = mapped_column(
        ENUM(
            RasterAssetKind,
            name="raster_asset_kind",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    object_key: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    crs_epsg: Mapped[int] = mapped_column(Integer, nullable=False)
    native_resolution_m: Mapped[int] = mapped_column(Integer, nullable=False)
    output_resolution_m: Mapped[int] = mapped_column(Integer, nullable=False)
    resampling_method: Mapped[str] = mapped_column(String(32), nullable=False)
    bounds_wgs84: Mapped[list[float]] = mapped_column(JSONB, nullable=False)
    width_px: Mapped[int] = mapped_column(Integer, nullable=False)
    height_px: Mapped[int] = mapped_column(Integer, nullable=False)
    nodata_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    color_ramp_version: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)

    __table_args__ = (
        UniqueConstraint(
            "scene_id",
            "index_code",
            "asset_kind",
            name="uq_raster_assets_scene_index_kind",
        ),
    )


class IndexSummary(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Zonal spectral statistics over SCL-unmasked parcel pixels."""

    __tablename__ = "index_summaries"

    scene_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("satellite_scenes.id", ondelete="CASCADE"),
        nullable=False,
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
    index_code: Mapped[SpectralIndexCode] = mapped_column(
        ENUM(
            SpectralIndexCode,
            name="spectral_index_code",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    native_resolution_m: Mapped[int] = mapped_column(Integer, nullable=False)
    resampling_method: Mapped[str] = mapped_column(String(32), nullable=False)
    method_version: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_pixel_count: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_pixel_fraction: Mapped[float] = mapped_column(Float, nullable=False)

    mean_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    median_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    std_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    min_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    max_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    p10_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    p25_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    p75_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    p90_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)

    __table_args__ = (
        UniqueConstraint("scene_id", "index_code", name="uq_index_summaries_scene_index"),
        Index(
            "ix_index_summaries_parcel_code_created_desc",
            "parcel_id",
            "index_code",
            desc("created_at"),
        ),
    )


# Helper alias for typing JSONB payloads safely without circular imports.
JsonDict = dict[str, Any]
