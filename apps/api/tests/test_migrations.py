# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from loamgrid_core.db import create_db_engine


def _alembic_config() -> Config:
    api_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(api_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(api_dir / "alembic"))
    return cfg


def test_migrations_0001_to_0004_offline_upgrade_and_downgrade_sql() -> None:
    cfg = _alembic_config()
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions("base", "head"))
    revision_ids = [rev.revision for rev in revisions]
    assert revision_ids == [
        "0004_parcels_features_seasons",
        "0003_farms_rbac_and_quotas",
        "0002_auth_identity_and_audit",
        "0001_bootstrap_infra",
    ]

    upgrade_buf = io.StringIO()
    with contextlib.redirect_stdout(upgrade_buf):
        command.upgrade(_alembic_config(), "head", sql=True)
    upgrade_sql = upgrade_buf.getvalue()

    for expected_table in (
        "users",
        "auth_sessions",
        "email_tokens",
        "audit_events",
        "farms",
        "farm_memberships",
        "farm_invitations",
        "farm_quotas",
        "crop_presets",
        "parcels",
        "farm_features",
        "seasons",
    ):
        assert f"CREATE TABLE {expected_table}" in upgrade_sql

    assert "CREATE TYPE parcel_status" in upgrade_sql
    assert "CREATE TYPE farm_feature_category" in upgrade_sql
    assert "CREATE TYPE feature_geometry_type" in upgrade_sql
    assert "CREATE TYPE irrigation_method" in upgrade_sql
    assert "CREATE TYPE season_status" in upgrade_sql
    assert "INSERT INTO crop_presets" in upgrade_sql
    assert "idx_parcels_boundary" in upgrade_sql
    assert "idx_parcels_centroid" in upgrade_sql
    assert "idx_farm_features_geometry" in upgrade_sql

    downgrade_0004_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0004_buf):
        command.downgrade(
            _alembic_config(),
            "0004_parcels_features_seasons:0003_farms_rbac_and_quotas",
            sql=True,
        )
    downgrade_0004_sql = downgrade_0004_buf.getvalue()

    for expected_table in ("seasons", "farm_features", "parcels", "crop_presets"):
        assert f"DROP TABLE {expected_table}" in downgrade_0004_sql
    for enum_name in (
        "season_status",
        "irrigation_method",
        "feature_geometry_type",
        "farm_feature_category",
        "parcel_status",
    ):
        assert f"DROP TYPE {enum_name}" in downgrade_0004_sql


def test_migration_0004_live_round_trip_when_integration_enabled() -> None:
    if os.environ.get("LOAMGRID_RUN_INTEGRATION") != "1":
        pytest.skip("Set LOAMGRID_RUN_INTEGRATION=1 with live PostGIS to run live Alembic round-trip.")

    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
    )
    cfg = _alembic_config()
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    engine = create_db_engine(db_url)
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0004_parcels_features_seasons"
        preset_count = conn.execute(text("SELECT COUNT(*) FROM crop_presets")).scalar_one()
        assert preset_count == 8

    command.downgrade(cfg, "0003_farms_rbac_and_quotas")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0003_farms_rbac_and_quotas"

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0004_parcels_features_seasons"
        preset_count = conn.execute(text("SELECT COUNT(*) FROM crop_presets")).scalar_one()
        assert preset_count == 8
    engine.dispose()
