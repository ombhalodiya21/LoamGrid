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


def test_migrations_0001_to_0005_offline_upgrade_and_downgrade_sql() -> None:
    cfg = _alembic_config()
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions("base", "head"))
    revision_ids = [rev.revision for rev in revisions]
    assert revision_ids == [
        "0005_enrichment_circuits",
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
        "provider_circuits",
        "provider_rate_windows",
    ):
        assert f"CREATE TABLE {expected_table}" in upgrade_sql

    assert "CREATE TYPE circuit_state" in upgrade_sql
    assert "uq_jobs_active_dedupe_key" in upgrade_sql
    assert "ix_jobs_farm_created_desc" in upgrade_sql
    assert "ix_jobs_resource_created_desc" in upgrade_sql
    assert "ck_jobs_progress_pct_range" in upgrade_sql
    assert "INSERT INTO provider_circuits" in upgrade_sql

    downgrade_0005_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0005_buf):
        command.downgrade(
            _alembic_config(),
            "0005_enrichment_circuits:0004_parcels_features_seasons",
            sql=True,
        )
    downgrade_0005_sql = downgrade_0005_buf.getvalue()

    for expected_table in ("provider_rate_windows", "provider_circuits"):
        assert f"DROP TABLE {expected_table}" in downgrade_0005_sql
    assert "DROP INDEX uq_jobs_active_dedupe_key" in downgrade_0005_sql
    assert "DROP INDEX ix_jobs_farm_created_desc" in downgrade_0005_sql
    assert "DROP INDEX ix_jobs_resource_created_desc" in downgrade_0005_sql
    assert "DROP TYPE circuit_state" in downgrade_0005_sql


def test_migration_0005_live_round_trip_when_integration_enabled() -> None:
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
        assert rev == "0005_enrichment_circuits"
        circuit_count = conn.execute(text("SELECT COUNT(*) FROM provider_circuits")).scalar_one()
        assert circuit_count == 4

    command.downgrade(cfg, "0004_parcels_features_seasons")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0004_parcels_features_seasons"

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0005_enrichment_circuits"
        circuit_count = conn.execute(text("SELECT COUNT(*) FROM provider_circuits")).scalar_one()
        assert circuit_count == 4
    engine.dispose()
