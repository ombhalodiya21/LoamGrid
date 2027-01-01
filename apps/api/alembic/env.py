# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from loamgrid_core.config import get_settings
from loamgrid_core.models import (  # noqa: F401
    advisories,
    analytics,
    auth,
    benchmarks,
    exports,
    farms,
    infra,
    operations,
    parcels,
    research,
    satellite,
    scouting,
    soil,
    telemetry,
    vra,
    weather,
    zones,
)
from loamgrid_core.models.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

POSTGIS_IGNORED_TABLES = {
    "spatial_ref_sys",
    "geography_columns",
    "geometry_columns",
    "raster_columns",
    "raster_overviews",
}

POSTGIS_IGNORED_PREFIXES = (
    "tiger",
    "topology",
    "addr",
    "county",
    "cousub",
    "edges",
    "faces",
    "featnames",
    "geocode_settings",
    "loader_",
    "pagc_",
    "place",
    "state",
    "street_type_lookup",
    "tabblock",
    "tract",
    "zcta5",
    "zip_",
)


def include_object(
    _obj: object,
    name: str | None,
    type_: str,
    _reflected: bool,
    _compare_to: object,
) -> bool:
    """Ignore PostGIS and TIGER system tables during Alembic autogenerate."""
    if type_ == "table" and name is not None:
        if name in POSTGIS_IGNORED_TABLES:
            return False
        if name.startswith(POSTGIS_IGNORED_PREFIXES):
            return False
    return True


def _resolve_database_url() -> str:
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return configured
    direct_url = os.environ.get("DATABASE_DIRECT_URL", "").strip()
    if direct_url:
        if not direct_url.startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_DIRECT_URL must use the 'postgresql+psycopg://' driver scheme.")
        return direct_url
    return get_settings().effective_direct_database_url


def run_migrations_offline() -> None:
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _resolve_database_url()

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
