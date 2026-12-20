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


def test_migration_0002_offline_upgrade_and_downgrade_sql() -> None:
    cfg = _alembic_config()
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions("base", "head"))
    revision_ids = [rev.revision for rev in revisions]
    assert revision_ids == ["0002_auth_identity_and_audit", "0001_bootstrap_infra"]

    upgrade_buf = io.StringIO()
    with contextlib.redirect_stdout(upgrade_buf):
        command.upgrade(_alembic_config(), "head", sql=True)
    upgrade_sql = upgrade_buf.getvalue()

    for expected_table in ("users", "auth_sessions", "email_tokens", "audit_events"):
        assert f"CREATE TABLE {expected_table}" in upgrade_sql
    assert "CREATE TYPE preferred_units" in upgrade_sql
    assert "CREATE TYPE email_token_purpose" in upgrade_sql

    downgrade_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_buf):
        command.downgrade(
            _alembic_config(),
            "0002_auth_identity_and_audit:0001_bootstrap_infra",
            sql=True,
        )
    downgrade_sql = downgrade_buf.getvalue()

    for expected_table in ("audit_events", "email_tokens", "auth_sessions", "users"):
        assert f"DROP TABLE {expected_table}" in downgrade_sql
    assert "DROP TYPE email_token_purpose" in downgrade_sql
    assert "DROP TYPE preferred_units" in downgrade_sql


def test_migration_0002_live_round_trip_when_integration_enabled() -> None:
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
        assert rev == "0002_auth_identity_and_audit"

    command.downgrade(cfg, "0001_bootstrap_infra")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0001_bootstrap_infra"

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0002_auth_identity_and_audit"
    engine.dispose()
