# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date
from enum import Enum
from typing import Any

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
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


class ParcelStatus(str, Enum):
    """Parcel lifecycle status."""

    ACTIVE = "active"
    FALLOW = "fallow"
    ARCHIVED = "archived"


class FarmFeatureCategory(str, Enum):
    """Permanent non-crop farm infrastructure categories."""

    IRRIGATION_PIPE = "irrigation_pipe"
    DRAIN = "drain"
    GATE = "gate"
    BORE_WELL = "bore_well"
    STORAGE_SHED = "storage_shed"
    ACCESS_TRACK = "access_track"
    POWER_HAZARD = "power_hazard"
    OTHER = "other"


class FeatureGeometryType(str, Enum):
    """Supported GeoJSON geometry types for permanent farm features."""

    POINT = "Point"
    LINESTRING = "LineString"
    POLYGON = "Polygon"


class IrrigationMethod(str, Enum):
    """Crop season irrigation delivery method."""

    RAINFED = "rainfed"
    DRIP = "drip"
    SPRINKLER = "sprinkler"
    FURROW = "furrow"
    FLOOD = "flood"
    PIVOT = "pivot"
    OTHER = "other"


class SeasonStatus(str, Enum):
    """Crop season lifecycle state."""

    PLANNED = "planned"
    ACTIVE = "active"
    HARVESTED = "harvested"
    ARCHIVED = "archived"


parcel_status_enum = ENUM(
    *[s.value for s in ParcelStatus],
    name="parcel_status",
    create_type=False,
)

farm_feature_category_enum = ENUM(
    *[c.value for c in FarmFeatureCategory],
    name="farm_feature_category",
    create_type=False,
)

feature_geometry_type_enum = ENUM(
    *[g.value for g in FeatureGeometryType],
    name="feature_geometry_type",
    create_type=False,
)

irrigation_method_enum = ENUM(
    *[m.value for m in IrrigationMethod],
    name="irrigation_method",
    create_type=False,
)

season_status_enum = ENUM(
    *[s.value for s in SeasonStatus],
    name="season_status",
    create_type=False,
)


class CropPreset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned FAO-56 baseline crop preset with citation and thermal thresholds."""

    __tablename__ = "crop_presets"

    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color_key: Mapped[str] = mapped_column(String(32), nullable=False)
    base_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    upper_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    kc_ini: Mapped[float] = mapped_column(Float, nullable=False)
    kc_mid: Mapped[float] = mapped_column(Float, nullable=False)
    kc_end: Mapped[float] = mapped_column(Float, nullable=False)
    stage_days_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    source_citation: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    region: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="global",
        server_default=text("'global'"),
    )


class Parcel(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Mapped agricultural parcel boundary with PostGIS geodesic area and UTM perimeter."""

    __tablename__ = "parcels"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    parcel_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    boundary: Mapped[WKBElement] = mapped_column(
        Geometry("POLYGON", srid=4326, spatial_index=True),
        nullable=False,
    )
    area_ha: Mapped[float] = mapped_column(Float, nullable=False)
    perimeter_m: Mapped[float] = mapped_column(Float, nullable=False)
    perimeter_crs_epsg: Mapped[int] = mapped_column(Integer, nullable=False)
    centroid: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=True),
        nullable=False,
    )
    status: Mapped[ParcelStatus] = mapped_column(
        ENUM(
            ParcelStatus,
            name="parcel_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=ParcelStatus.ACTIVE,
        server_default=text("'active'"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        UniqueConstraint("farm_id", "parcel_code", name="uq_parcels_farm_parcel_code"),
        Index("ix_parcels_farm_id", "farm_id"),
        Index("ix_parcels_farm_archived", "farm_id", "archived_at"),
    )


class FarmFeature(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Permanent non-crop farm infrastructure feature (point, line, or polygon)."""

    __tablename__ = "farm_features"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    category: Mapped[FarmFeatureCategory] = mapped_column(
        ENUM(
            FarmFeatureCategory,
            name="farm_feature_category",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    geometry_type: Mapped[FeatureGeometryType] = mapped_column(
        ENUM(
            FeatureGeometryType,
            name="feature_geometry_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("GEOMETRY", srid=4326, spatial_index=True),
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index("ix_farm_features_farm_id", "farm_id"),
        Index("ix_farm_features_farm_archived", "farm_id", "archived_at"),
    )


class Season(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Multi-year crop rotation season associated with a parcel and optional FAO-56 preset."""

    __tablename__ = "seasons"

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
    season_year: Mapped[int] = mapped_column(Integer, nullable=False)
    crop_name: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[str | None] = mapped_column(String(100), nullable=True, default=None)
    crop_preset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("crop_presets.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    sowing_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    expected_harvest_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    irrigation_method: Mapped[IrrigationMethod] = mapped_column(
        ENUM(
            IrrigationMethod,
            name="irrigation_method",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=IrrigationMethod.RAINFED,
        server_default=text("'rainfed'"),
    )
    status: Mapped[SeasonStatus] = mapped_column(
        ENUM(
            SeasonStatus,
            name="season_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=SeasonStatus.ACTIVE,
        server_default=text("'active'"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)

    __table_args__ = (
        Index("ix_seasons_parcel_id", "parcel_id"),
        Index("ix_seasons_farm_id", "farm_id"),
        Index(
            "ix_seasons_parcel_year_created",
            "parcel_id",
            season_year.desc(),
            "created_at",
        ),
        Index("ix_seasons_farm_year", "farm_id", "season_year"),
    )
