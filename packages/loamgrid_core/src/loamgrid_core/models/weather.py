# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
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


class WeatherDataKind(str, Enum):
    """Meteorological record origin classification (strictly separated)."""

    OBSERVED = "observed"
    FORECAST = "forecast"
    REANALYSIS = "reanalysis"


class WeatherGranularity(str, Enum):
    """Temporal granularity of stored weather records."""

    DAILY = "daily"
    HOURLY = "hourly"


class WaterBalanceStatus(str, Enum):
    """Computation status for a daily FAO-56 water balance row."""

    COMPUTED = "computed"
    INSUFFICIENT_INPUTS = "insufficient_inputs"


weather_data_kind_enum = ENUM(
    *[k.value for k in WeatherDataKind],
    name="weather_data_kind",
    create_type=False,
)

weather_granularity_enum = ENUM(
    *[g.value for g in WeatherGranularity],
    name="weather_granularity",
    create_type=False,
)

water_balance_status_enum = ENUM(
    *[s.value for s in WaterBalanceStatus],
    name="water_balance_status",
    create_type=False,
)


class WeatherRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Parcel-scoped meteorological observation, forecast, or reanalysis row in SI units."""

    __tablename__ = "weather_records"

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
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    data_kind: Mapped[WeatherDataKind] = mapped_column(
        ENUM(
            WeatherDataKind,
            name="weather_data_kind",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    granularity: Mapped[WeatherGranularity] = mapped_column(
        ENUM(
            WeatherGranularity,
            name="weather_granularity",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(64), nullable=False)
    elevation_m: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)

    temp_c: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    tmin_c: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    tmax_c: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    rh_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    rh_min_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    rh_max_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    precip_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    precip_prob_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    wind_10m_ms: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    wind_gust_10m_ms: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    wind_2m_ms: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    solar_rad_mj_m2: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)

    source_identifier: Mapped[str] = mapped_column(String(160), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_stale_cache: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    __table_args__ = (
        UniqueConstraint(
            "parcel_id",
            "provider",
            "data_kind",
            "granularity",
            "observed_at",
            name="uq_weather_records_key",
        ),
        Index(
            "ix_weather_records_parcel_gran_kind_date",
            "parcel_id",
            "granularity",
            "data_kind",
            "local_date",
        ),
        Index(
            "ix_weather_records_parcel_gran_obs_desc",
            "parcel_id",
            "granularity",
            desc("observed_at"),
        ),
    )


class WaterBalance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Daily FAO-56 water balance and capped GDD output per parcel and crop season."""

    __tablename__ = "water_balances"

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
    season_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="CASCADE"),
        nullable=False,
    )
    balance_date: Mapped[date] = mapped_column(Date, nullable=False)
    weather_data_kind: Mapped[WeatherDataKind] = mapped_column(
        ENUM(
            WeatherDataKind,
            name="weather_data_kind",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    weather_provider: Mapped[str] = mapped_column(String(64), nullable=False)

    et0_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    kc: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    etc_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    crop_stage: Mapped[str | None] = mapped_column(String(24), nullable=True, default=None)
    precip_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    effective_precip_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    irrigation_mm: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        server_default=text("0.0"),
    )
    daily_balance_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    cumulative_deficit_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    gdd_daily: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    gdd_cumulative: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)

    status: Mapped[WaterBalanceStatus] = mapped_column(
        ENUM(
            WaterBalanceStatus,
            name="water_balance_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    missing_inputs: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    method_version: Mapped[str] = mapped_column(String(64), nullable=False)
    assumptions_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "parcel_id",
            "season_id",
            "balance_date",
            name="uq_water_balances_parcel_season_date",
        ),
        Index(
            "ix_water_balances_parcel_season_date",
            "parcel_id",
            "season_id",
            "balance_date",
        ),
    )
