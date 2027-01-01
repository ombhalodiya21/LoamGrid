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


def test_migrations_0001_to_0015_offline_upgrade_and_downgrade_sql() -> None:
    cfg = _alembic_config()
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions("base", "head"))
    revision_ids = [rev.revision for rev in revisions]
    assert revision_ids == [
        "0019_season_rollups",
        "0018_cooperative_benchmarks",
        "0017_mqtt_hardware_gateway",
        "0016_vra_prescriptions",
        "0015_management_zones",
        "0014_calibrations_experiments",
        "0013_advisories_tasks_digests",
        "0012_operations_inventory_econ",
        "0011_field_events_attachments",
        "0010_research_exports",
        "0009_devices_and_sensor_readings",
        "0008_satellite_remote_sensing",
        "0007_soil_intelligence",
        "0006_weather_and_water_balance",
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
        "weather_records",
        "water_balances",
        "soil_estimates",
        "soil_samples",
        "soil_lab_results",
        "satellite_scenes",
        "raster_assets",
        "index_summaries",
        "devices",
        "sensor_readings",
        "research_exports",
        "field_events",
        "attachments",
        "input_catalog",
        "inventory_lots",
        "application_logs",
        "cost_entries",
        "harvest_records",
        "advisories",
        "field_tasks",
        "notification_preferences",
        "digest_deliveries",
        "parcel_calibrations",
        "research_experiments",
        "zone_maps",
        "management_zones",
        "vra_prescriptions",
        "vra_zone_rates",
        "mqtt_ingest_logs",
        "benchmark_opt_ins",
        "cooperative_benchmarks",
        "season_rollups",
    ):
        assert f"CREATE TABLE {expected_table}" in upgrade_sql

    assert "CREATE TYPE circuit_state" in upgrade_sql
    assert "CREATE TYPE weather_data_kind" in upgrade_sql
    assert "CREATE TYPE weather_granularity" in upgrade_sql
    assert "CREATE TYPE water_balance_status" in upgrade_sql
    assert "CREATE TYPE soil_property_code" in upgrade_sql
    assert "CREATE TYPE soil_depth_interval" in upgrade_sql
    assert "CREATE TYPE soil_estimate_status" in upgrade_sql
    assert "CREATE TYPE soil_analyte_code" in upgrade_sql
    assert "uq_jobs_active_dedupe_key" in upgrade_sql
    assert "ix_jobs_farm_created_desc" in upgrade_sql
    assert "ix_jobs_resource_created_desc" in upgrade_sql
    assert "ck_jobs_progress_pct_range" in upgrade_sql
    assert "INSERT INTO provider_circuits" in upgrade_sql
    assert "uq_weather_records_key" in upgrade_sql
    assert "uq_water_balances_parcel_season_date" in upgrade_sql
    assert "uq_soil_estimates_parcel_prop_depth" in upgrade_sql
    assert "uq_soil_samples_parcel_code_active" in upgrade_sql
    assert "uq_soil_lab_results_sample_analyte" in upgrade_sql
    assert "CREATE TYPE satellite_scene_status" in upgrade_sql
    assert "CREATE TYPE spectral_index_code" in upgrade_sql
    assert "CREATE TYPE raster_asset_kind" in upgrade_sql
    assert "uq_satellite_scenes_parcel_item" in upgrade_sql
    assert "uq_raster_assets_scene_index_kind" in upgrade_sql
    assert "uq_index_summaries_scene_index" in upgrade_sql
    assert "CREATE TYPE device_type" in upgrade_sql
    assert "CREATE TYPE device_status" in upgrade_sql
    assert "CREATE TYPE sensor_data_kind" in upgrade_sql
    assert "CREATE TYPE sensor_metric_code" in upgrade_sql
    assert "uq_devices_active_farm_code" in upgrade_sql
    assert "uq_sensor_readings_dedupe" in upgrade_sql
    assert "ix_sensor_readings_device_observed_desc" in upgrade_sql
    assert "ix_sensor_readings_parcel_kind_metric_observed_desc" in upgrade_sql
    assert "ix_sensor_readings_farm_observed_desc" in upgrade_sql
    assert "CREATE TYPE export_format" in upgrade_sql
    assert "CREATE TYPE export_status" in upgrade_sql
    assert "uq_research_exports_object_key" in upgrade_sql
    assert "ix_research_exports_farm_created_desc" in upgrade_sql
    assert "ix_research_exports_status_expires" in upgrade_sql
    assert "CREATE TYPE field_event_category" in upgrade_sql
    assert "CREATE TYPE field_event_severity" in upgrade_sql
    assert "CREATE TYPE location_source" in upgrade_sql
    assert "CREATE TYPE attachment_status" in upgrade_sql
    assert "uq_field_events_farm_client_id" in upgrade_sql
    assert "ix_field_events_parcel_observed_desc" in upgrade_sql
    assert "ix_field_events_farm_updated_desc" in upgrade_sql
    assert "uq_attachments_farm_client_id" in upgrade_sql
    assert "ix_attachments_event_status_archived" in upgrade_sql
    assert "CREATE TYPE input_category" in upgrade_sql
    assert "CREATE TYPE measurement_unit" in upgrade_sql
    assert "CREATE TYPE operation_type" in upgrade_sql
    assert "CREATE TYPE cost_category" in upgrade_sql
    assert "uq_input_catalog_active_farm_name" in upgrade_sql
    assert "ix_inventory_lots_farm_item_archived" in upgrade_sql
    assert "ix_application_logs_parcel_date_archived" in upgrade_sql
    assert "ix_cost_entries_farm_incurred_archived" in upgrade_sql
    assert "ix_harvest_records_parcel_harvested_archived" in upgrade_sql
    assert "CREATE TYPE advisory_severity" in upgrade_sql
    assert "CREATE TYPE advisory_status" in upgrade_sql
    assert "CREATE TYPE task_priority" in upgrade_sql
    assert "CREATE TYPE task_status" in upgrade_sql
    assert "CREATE TYPE digest_frequency" in upgrade_sql
    assert "uq_advisories_active_fingerprint" in upgrade_sql
    assert "ix_advisories_farm_status_sev_eval_desc" in upgrade_sql
    assert "ix_field_tasks_farm_status_due" in upgrade_sql
    assert "uq_notification_prefs_user_farm" in upgrade_sql
    assert "uq_digest_deliveries_scheduled_once" in upgrade_sql
    assert "CREATE TYPE calibration_source" in upgrade_sql
    assert "uq_parcel_calibrations_active_season" in upgrade_sql
    assert "uq_parcel_calibrations_active_parcel" in upgrade_sql
    assert "ix_research_experiments_farm_created_archived" in upgrade_sql
    assert "CREATE TYPE zone_map_status" in upgrade_sql
    assert "CREATE TYPE zone_clustering_method" in upgrade_sql
    assert "uq_management_zones_map_rank" in upgrade_sql
    assert "ix_zone_maps_parcel_created_archived" in upgrade_sql
    assert "ix_zone_maps_farm_status_archived" in upgrade_sql
    assert "CREATE TYPE vra_operation_type" in upgrade_sql
    assert "CREATE TYPE vra_rate_unit" in upgrade_sql
    assert "CREATE TYPE vra_export_format" in upgrade_sql
    assert "CREATE TYPE vra_prescription_status" in upgrade_sql
    assert "uq_vra_zone_rates_rx_rank" in upgrade_sql
    assert "ix_vra_prescriptions_parcel_created_archived" in upgrade_sql
    assert "ix_vra_prescriptions_farm_status_expires" in upgrade_sql
    assert "CREATE TYPE mqtt_payload_profile" in upgrade_sql
    assert "CREATE TYPE mqtt_ingest_status" in upgrade_sql
    assert "ck_devices_min_ingest_interval_range" in upgrade_sql
    assert "ix_mqtt_ingest_logs_farm_received_desc" in upgrade_sql
    assert "ix_mqtt_ingest_logs_device_received_desc" in upgrade_sql
    assert "CREATE TYPE benchmark_metric_code" in upgrade_sql
    assert "ck_coop_benchmarks_min_k5" in upgrade_sql
    assert "uq_coop_benchmarks_cohort_metric" in upgrade_sql
    assert "ix_coop_benchmarks_scope" in upgrade_sql
    assert "ix_benchmark_opt_ins_opted_region" in upgrade_sql
    assert "CREATE TYPE rollup_calibration_status" in upgrade_sql
    assert "CREATE TYPE crop_rotation_family" in upgrade_sql
    assert "uq_season_rollups_parcel_season" in upgrade_sql
    assert "ix_season_rollups_farm_year_crop" in upgrade_sql
    assert "ix_season_rollups_farm_stale" in upgrade_sql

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

    downgrade_0006_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0006_buf):
        command.downgrade(
            _alembic_config(),
            "0006_weather_and_water_balance:0005_enrichment_circuits",
            sql=True,
        )
    downgrade_0006_sql = downgrade_0006_buf.getvalue()

    for expected_table in ("water_balances", "weather_records"):
        assert f"DROP TABLE {expected_table}" in downgrade_0006_sql
    assert "DROP TYPE water_balance_status" in downgrade_0006_sql
    assert "DROP TYPE weather_granularity" in downgrade_0006_sql
    assert "DROP TYPE weather_data_kind" in downgrade_0006_sql

    downgrade_0007_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0007_buf):
        command.downgrade(
            _alembic_config(),
            "0007_soil_intelligence:0006_weather_and_water_balance",
            sql=True,
        )
    downgrade_0007_sql = downgrade_0007_buf.getvalue()

    for expected_table in ("soil_lab_results", "soil_samples", "soil_estimates"):
        assert f"DROP TABLE {expected_table}" in downgrade_0007_sql
    assert "DROP TYPE soil_analyte_code" in downgrade_0007_sql
    assert "DROP TYPE soil_estimate_status" in downgrade_0007_sql
    assert "DROP TYPE soil_depth_interval" in downgrade_0007_sql
    assert "DROP TYPE soil_property_code" in downgrade_0007_sql

    downgrade_0008_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0008_buf):
        command.downgrade(
            _alembic_config(),
            "0008_satellite_remote_sensing:0007_soil_intelligence",
            sql=True,
        )
    downgrade_0008_sql = downgrade_0008_buf.getvalue()

    for expected_table in ("index_summaries", "raster_assets", "satellite_scenes"):
        assert f"DROP TABLE {expected_table}" in downgrade_0008_sql
    assert "DROP TYPE raster_asset_kind" in downgrade_0008_sql
    assert "DROP TYPE spectral_index_code" in downgrade_0008_sql
    assert "DROP TYPE satellite_scene_status" in downgrade_0008_sql

    downgrade_0009_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0009_buf):
        command.downgrade(
            _alembic_config(),
            "0009_devices_and_sensor_readings:0008_satellite_remote_sensing",
            sql=True,
        )
    downgrade_0009_sql = downgrade_0009_buf.getvalue()

    for expected_table in ("sensor_readings", "devices"):
        assert f"DROP TABLE {expected_table}" in downgrade_0009_sql
    assert "DROP TYPE sensor_metric_code" in downgrade_0009_sql
    assert "DROP TYPE sensor_data_kind" in downgrade_0009_sql
    assert "DROP TYPE device_status" in downgrade_0009_sql
    assert "DROP TYPE device_type" in downgrade_0009_sql

    downgrade_0010_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0010_buf):
        command.downgrade(
            _alembic_config(),
            "0010_research_exports:0009_devices_and_sensor_readings",
            sql=True,
        )
    downgrade_0010_sql = downgrade_0010_buf.getvalue()

    assert "DROP TABLE research_exports" in downgrade_0010_sql
    assert "DROP TYPE export_status" in downgrade_0010_sql
    assert "DROP TYPE export_format" in downgrade_0010_sql

    downgrade_0011_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0011_buf):
        command.downgrade(
            _alembic_config(),
            "0011_field_events_attachments:0010_research_exports",
            sql=True,
        )
    downgrade_0011_sql = downgrade_0011_buf.getvalue()

    assert "DROP TABLE attachments" in downgrade_0011_sql
    assert "DROP TABLE field_events" in downgrade_0011_sql
    assert "DROP TYPE attachment_status" in downgrade_0011_sql
    assert "DROP TYPE location_source" in downgrade_0011_sql
    assert "DROP TYPE field_event_severity" in downgrade_0011_sql
    assert "DROP TYPE field_event_category" in downgrade_0011_sql

    downgrade_0012_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0012_buf):
        command.downgrade(
            _alembic_config(),
            "0012_operations_inventory_econ:0011_field_events_attachments",
            sql=True,
        )
    downgrade_0012_sql = downgrade_0012_buf.getvalue()

    for expected_table in (
        "harvest_records",
        "cost_entries",
        "application_logs",
        "inventory_lots",
        "input_catalog",
    ):
        assert f"DROP TABLE {expected_table}" in downgrade_0012_sql
    assert "DROP TYPE cost_category" in downgrade_0012_sql
    assert "DROP TYPE operation_type" in downgrade_0012_sql
    assert "DROP TYPE measurement_unit" in downgrade_0012_sql
    assert "DROP TYPE input_category" in downgrade_0012_sql

    downgrade_0013_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0013_buf):
        command.downgrade(
            _alembic_config(),
            "0013_advisories_tasks_digests:0012_operations_inventory_econ",
            sql=True,
        )
    downgrade_0013_sql = downgrade_0013_buf.getvalue()

    for expected_table in (
        "digest_deliveries",
        "notification_preferences",
        "field_tasks",
        "advisories",
    ):
        assert f"DROP TABLE {expected_table}" in downgrade_0013_sql
    assert "DROP TYPE digest_frequency" in downgrade_0013_sql
    assert "DROP TYPE task_status" in downgrade_0013_sql
    assert "DROP TYPE task_priority" in downgrade_0013_sql
    assert "DROP TYPE advisory_status" in downgrade_0013_sql
    assert "DROP TYPE advisory_severity" in downgrade_0013_sql

    downgrade_0014_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0014_buf):
        command.downgrade(
            _alembic_config(),
            "0014_calibrations_experiments:0013_advisories_tasks_digests",
            sql=True,
        )
    downgrade_0014_sql = downgrade_0014_buf.getvalue()

    for expected_table in ("research_experiments", "parcel_calibrations"):
        assert f"DROP TABLE {expected_table}" in downgrade_0014_sql
    assert "DROP TYPE calibration_source" in downgrade_0014_sql

    downgrade_0015_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0015_buf):
        command.downgrade(
            _alembic_config(),
            "0015_management_zones:0014_calibrations_experiments",
            sql=True,
        )
    downgrade_0015_sql = downgrade_0015_buf.getvalue()

    for expected_table in ("management_zones", "zone_maps"):
        assert f"DROP TABLE {expected_table}" in downgrade_0015_sql
    assert "DROP TYPE zone_clustering_method" in downgrade_0015_sql
    assert "DROP TYPE zone_map_status" in downgrade_0015_sql

    downgrade_0016_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0016_buf):
        command.downgrade(
            _alembic_config(),
            "0016_vra_prescriptions:0015_management_zones",
            sql=True,
        )
    downgrade_0016_sql = downgrade_0016_buf.getvalue()

    for expected_table in ("vra_zone_rates", "vra_prescriptions"):
        assert f"DROP TABLE {expected_table}" in downgrade_0016_sql
    assert "DROP TYPE vra_prescription_status" in downgrade_0016_sql
    assert "DROP TYPE vra_export_format" in downgrade_0016_sql
    assert "DROP TYPE vra_rate_unit" in downgrade_0016_sql
    assert "DROP TYPE vra_operation_type" in downgrade_0016_sql

    downgrade_0017_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0017_buf):
        command.downgrade(
            _alembic_config(),
            "0017_mqtt_hardware_gateway:0016_vra_prescriptions",
            sql=True,
        )
    downgrade_0017_sql = downgrade_0017_buf.getvalue()

    assert "DROP TABLE mqtt_ingest_logs" in downgrade_0017_sql
    assert "DROP COLUMN mqtt_enabled" in downgrade_0017_sql
    assert "DROP TYPE mqtt_ingest_status" in downgrade_0017_sql
    assert "DROP TYPE mqtt_payload_profile" in downgrade_0017_sql

    downgrade_0018_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0018_buf):
        command.downgrade(
            _alembic_config(),
            "0018_cooperative_benchmarks:0017_mqtt_hardware_gateway",
            sql=True,
        )
    downgrade_0018_sql = downgrade_0018_buf.getvalue()

    assert "DROP TABLE cooperative_benchmarks" in downgrade_0018_sql
    assert "DROP TABLE benchmark_opt_ins" in downgrade_0018_sql
    assert "DROP TYPE benchmark_metric_code" in downgrade_0018_sql

    downgrade_0019_buf = io.StringIO()
    with contextlib.redirect_stdout(downgrade_0019_buf):
        command.downgrade(
            _alembic_config(),
            "0019_season_rollups:0018_cooperative_benchmarks",
            sql=True,
        )
    downgrade_0019_sql = downgrade_0019_buf.getvalue()

    assert "DROP TABLE season_rollups" in downgrade_0019_sql
    assert "DROP TYPE crop_rotation_family" in downgrade_0019_sql
    assert "DROP TYPE rollup_calibration_status" in downgrade_0019_sql


def test_migration_0017_live_round_trip_when_integration_enabled() -> None:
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
        assert rev == "0019_season_rollups"
        circuit_count = conn.execute(text("SELECT COUNT(*) FROM provider_circuits")).scalar_one()
        assert circuit_count == 4

    command.downgrade(cfg, "0018_cooperative_benchmarks")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0018_cooperative_benchmarks"

    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one()
        assert rev == "0019_season_rollups"
        circuit_count = conn.execute(text("SELECT COUNT(*) FROM provider_circuits")).scalar_one()
        assert circuit_count == 4
    engine.dispose()
