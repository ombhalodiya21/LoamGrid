# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import csv
import io
import json
import uuid
import zipfile
from datetime import UTC, date, datetime

from loamgrid_core.exports import (
    DEFAULT_EXPORT_DOMAINS,
    EXPORT_METHOD_VERSION,
    EXPORT_SCHEMA_VERSION,
    ExportDatasetBundle,
    ExportDeviceGeoRecord,
    ExportFarmFeatureRecord,
    ExportParcelRecord,
    ExportSatelliteIndexRecord,
    ExportSeasonRecord,
    ExportSensorReadingRecord,
    ExportSoilEstimateRecord,
    ExportSoilLabRecord,
    ExportWaterBalanceRecord,
    ExportWeatherDailyRecord,
    build_provenance_manifest,
    sanitize_csv_cell,
    serialize_csv_zip_bundle,
    serialize_geojson_bundle,
    serialize_json_bundle,
)


def _sample_bundle(*, include_simulated: bool = False) -> tuple[ExportDatasetBundle, dict[str, object]]:
    parcel_id = str(uuid.UUID("11111111-1111-4111-8111-111111111111"))
    farm_id = str(uuid.UUID("22222222-2222-4222-8222-222222222222"))
    export_id = str(uuid.UUID("33333333-3333-4333-8333-333333333333"))
    season_id = str(uuid.UUID("44444444-4444-4444-8444-444444444444"))
    scene_ready_id = str(uuid.UUID("55555555-5555-4555-8555-555555555555"))
    scene_cloudy_id = str(uuid.UUID("66666666-6666-4666-8666-666666666666"))
    sample_id = str(uuid.UUID("77777777-7777-4777-8777-777777777777"))
    hw_dev_id = str(uuid.UUID("88888888-8888-4888-8888-888888888888"))
    vsim_dev_id = str(uuid.UUID("99999999-9999-4999-8999-999999999999"))

    requested_domains = list(DEFAULT_EXPORT_DOMAINS)
    if include_simulated:
        requested_domains.append("telemetry_simulated")

    bundle = ExportDatasetBundle(
        parcels=(
            ExportParcelRecord(
                id=parcel_id,
                parcel_code="P-001",
                name="=CMD|' /C calc'!A0 North Block",
                boundary_geojson={
                    "type": "Polygon",
                    "coordinates": [[[70.8, 22.3], [70.81, 22.3], [70.81, 22.31], [70.8, 22.31], [70.8, 22.3]]],
                },
                centroid_lon=70.805,
                centroid_lat=22.305,
                bbox=[70.8, 22.3, 70.81, 22.31],
                label_point={"longitude": 70.805, "latitude": 22.305},
                area_ha=12.45,
                perimeter_m=1420.5,
                perimeter_crs_epsg=32642,
                area_method="PostGIS GEOGRAPHY geodesic",
                status="active",
                notes="+SUM(1,2)",
                active_season_summary={"crop_name": "Winter Wheat", "season_year": 2026},
                latest_ready_satellite_summary={"stac_item_id": "S2A_READY", "ndvi_mean": 0.64},
                soil_baseline_summary={"soc_0_5_mean": 9.1},
                lab_sample_count=1,
                created_at_utc="2026-12-01T00:00:00Z",
                updated_at_utc="2026-12-20T00:00:00Z",
            ),
        ),
        farm_features=(
            ExportFarmFeatureRecord(
                id=str(uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")),
                name="@HYPERLINK(\"http://evil.invalid\",\"Bore\")",
                category="bore_well",
                geometry_type="Point",
                geometry_geojson={"type": "Point", "coordinates": [70.806, 22.306]},
                notes="-cmd /c whoami",
                created_at_utc="2026-12-01T00:00:00Z",
            ),
        ),
        seasons=(
            ExportSeasonRecord(
                id=season_id,
                parcel_id=parcel_id,
                parcel_code="P-001",
                season_year=2026,
                crop_name="Winter Wheat",
                variety="GW-496",
                crop_preset_slug="winter_wheat",
                sowing_date="2026-11-01",
                expected_harvest_date="2027-03-25",
                irrigation_method="drip",
                status="active",
                notes="-12.45",
                source_citation="FAO-56 Table 12",
                created_at_utc="2026-11-01T00:00:00Z",
            ),
        ),
        weather_daily=(
            ExportWeatherDailyRecord(
                parcel_id=parcel_id,
                parcel_code="P-001",
                local_date="2026-12-20",
                timezone_name="Asia/Kolkata",
                provider="nasa_power",
                data_kind="reanalysis",
                epistemic_badge="ESTIMATED",
                elevation_m=142.0,
                temp_c=18.5,
                tmin_c=10.2,
                tmax_c=26.8,
                rh_pct=52.0,
                rh_min_pct=34.0,
                rh_max_pct=78.0,
                precip_mm=0.0,
                precip_prob_pct=None,
                wind_10m_ms=2.4,
                wind_2m_ms=1.8,
                solar_rad_mj_m2=17.4,
                source_identifier="POWER_DAILY_20261220",
                observed_at_utc="2026-12-20T00:00:00Z",
                retrieved_at_utc="2026-12-21T01:00:00Z",
                is_stale_cache=False,
            ),
        ),
        water_balance=(
            ExportWaterBalanceRecord(
                parcel_id=parcel_id,
                parcel_code="P-001",
                season_id=season_id,
                balance_date="2026-12-20",
                weather_data_kind="reanalysis",
                weather_provider="nasa_power",
                et0_mm=3.45,
                kc=None,
                etc_mm=None,
                crop_stage=None,
                precip_mm=0.0,
                effective_precip_mm=None,
                irrigation_mm=0.0,
                daily_balance_mm=None,
                cumulative_deficit_mm=None,
                gdd_daily=None,
                gdd_cumulative=None,
                status="insufficient_inputs",
                missing_inputs=["season.crop_preset"],
                method_version="fao56-water-balance-v1.0",
                assumptions=["No silent zero fill"],
                computed_at_utc="2026-12-21T01:05:00Z",
            ),
        ),
        soil_estimates_modeled=(
            ExportSoilEstimateRecord(
                parcel_id=parcel_id,
                parcel_code="P-001",
                provider="soilgrids",
                provider_version="v2.0",
                spatial_cell_key="cell_22.305_70.805",
                query_lon=70.805,
                query_lat=22.305,
                spatial_resolution_m=250,
                property_code="soc",
                depth_label="0-5cm",
                depth_top_cm=0,
                depth_bottom_cm=5,
                mean_value=9.1,
                q05_value=5.4,
                q50_value=8.9,
                q95_value=14.2,
                uncertainty_value=8.8,
                unit="g/kg",
                mapped_unit="dg/kg",
                conversion_factor=10.0,
                status="available",
                source_identifier="soilgrids_v2:soc:0-5cm",
                retrieved_at_utc="2026-12-10T09:00:00Z",
                is_stale_cache=False,
            ),
        ),
        soil_lab_measured=(
            ExportSoilLabRecord(
                sample_id=sample_id,
                parcel_id=parcel_id,
                parcel_code="P-001",
                sample_code="LAB-2026-01",
                sampled_at="2026-12-05",
                longitude=70.804,
                latitude=22.304,
                depth_top_cm=0,
                depth_bottom_cm=15,
                within_parcel_boundary=True,
                lab_name="Regional Soil Testing Lab",
                lab_report_id="RPT-2026-88",
                lab_method="Walkley-Black",
                analyte_code="organic_carbon_pct",
                measured_value=1.18,
                unit="%",
                analytical_method="Walkley-Black",
                created_at_utc="2026-12-06T10:00:00Z",
            ),
        ),
        satellite_scenes_and_indices=(
            ExportSatelliteIndexRecord(
                scene_id=scene_ready_id,
                parcel_id=parcel_id,
                parcel_code="P-001",
                stac_item_id="S2A_READY",
                collection="sentinel-2-l2a",
                acquired_at_utc="2026-12-14T05:30:00Z",
                retrieved_at_utc="2026-12-14T08:00:00Z",
                scene_status="ready",
                epistemic_badge="ESTIMATED",
                scl_mask_version="scl-mask-v1.0",
                valid_pixel_fraction=0.94,
                cloud_shadow_fraction=0.06,
                nodata_fraction=0.0,
                unavailable_reason=None,
                is_stale_cache=False,
                index_code="ndmi",
                native_resolution_m=20,
                resampling_method="bilinear",
                method_version="ndmi-scl-v1.0.0",
                mean_value=0.241,
                median_value=0.248,
                std_value=0.042,
                min_value=0.11,
                max_value=0.39,
                p10_value=0.18,
                p90_value=0.32,
            ),
            ExportSatelliteIndexRecord(
                scene_id=scene_cloudy_id,
                parcel_id=parcel_id,
                parcel_code="P-001",
                stac_item_id="S2B_CLOUDY",
                collection="sentinel-2-l2a",
                acquired_at_utc="2026-12-19T05:30:00Z",
                retrieved_at_utc="2026-12-19T08:00:00Z",
                scene_status="unavailable_cloudy",
                epistemic_badge="UNAVAILABLE",
                scl_mask_version="scl-mask-v1.0",
                valid_pixel_fraction=0.12,
                cloud_shadow_fraction=0.88,
                nodata_fraction=0.0,
                unavailable_reason="Valid pixels 12.0% below 50% threshold.",
                is_stale_cache=False,
                index_code=None,
                native_resolution_m=None,
                resampling_method=None,
                method_version="scl-mask-v1.0",
                mean_value=None,
                median_value=None,
                std_value=None,
                min_value=None,
                max_value=None,
                p10_value=None,
                p90_value=None,
            ),
        ),
        sensor_readings_observed=(
            ExportSensorReadingRecord(
                reading_id=str(uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")),
                device_id=hw_dev_id,
                device_code="HW-001",
                device_name="Field Soil Probe",
                device_type="soil_probe",
                is_virtual=False,
                parcel_id=parcel_id,
                parcel_code="P-001",
                longitude=70.805,
                latitude=22.305,
                data_kind="observed",
                epistemic_badge="MEASURED",
                metric_code="soil_moisture_pct",
                value=26.4,
                unit="%",
                observed_at_utc="2026-12-20T06:00:00Z",
                ingested_at_utc="2026-12-20T06:00:05Z",
                source_tag="device_ingest_http",
                scenario_name=None,
                quality_flag="ok",
            ),
        ),
        sensor_readings_simulated=(
            ExportSensorReadingRecord(
                reading_id=str(uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")),
                device_id=vsim_dev_id,
                device_code="VSIM-001",
                device_name="Virtual Simulator Node",
                device_type="virtual_node",
                is_virtual=True,
                parcel_id=parcel_id,
                parcel_code="P-001",
                longitude=70.805,
                latitude=22.305,
                data_kind="simulated",
                epistemic_badge="SYNTHETIC",
                metric_code="soil_moisture_pct",
                value=19.8,
                unit="%",
                observed_at_utc="2026-12-20T07:00:00Z",
                ingested_at_utc="2026-12-20T07:00:01Z",
                source_tag="virtual_simulator",
                scenario_name="drought",
                quality_flag="ok",
            ),
        )
        if include_simulated
        else (),
        devices=(
            ExportDeviceGeoRecord(
                device_id=hw_dev_id,
                device_code="HW-001",
                name="Field Soil Probe",
                device_type="soil_probe",
                is_virtual=False,
                parcel_id=parcel_id,
                parcel_code="P-001",
                longitude=70.805,
                latitude=22.305,
                within_parcel_boundary=True,
                status="active",
                last_seen_at_utc="2026-12-20T06:00:00Z",
            ),
            ExportDeviceGeoRecord(
                device_id=vsim_dev_id,
                device_code="VSIM-001",
                name="Virtual Simulator Node",
                device_type="virtual_node",
                is_virtual=True,
                parcel_id=parcel_id,
                parcel_code="P-001",
                longitude=70.805,
                latitude=22.305,
                within_parcel_boundary=True,
                status="active",
                last_seen_at_utc="2026-12-20T07:00:00Z",
            ),
        ),
        requested_domains=tuple(requested_domains),
        include_farm_features=True,
        include_simulated_telemetry=include_simulated,
    )

    row_counts = {
        "parcels": len(bundle.parcels),
        "farm_features": len(bundle.farm_features),
        "seasons": len(bundle.seasons),
        "weather_daily": len(bundle.weather_daily),
        "water_balance": len(bundle.water_balance),
        "soil_estimates": len(bundle.soil_estimates_modeled),
        "soil_lab": len(bundle.soil_lab_measured),
        "satellite_indices": len(bundle.satellite_scenes_and_indices),
        "telemetry_observed": len(bundle.sensor_readings_observed),
    }
    if include_simulated:
        row_counts["telemetry_simulated"] = len(bundle.sensor_readings_simulated)

    manifest = build_provenance_manifest(
        export_id=export_id,
        farm_meta={
            "id": farm_id,
            "name": "Saurashtra Test Farm",
            "country_code": "IN",
            "timezone": "Asia/Kolkata",
        },
        requested_domains=requested_domains,
        filters={
            "parcel_ids": [parcel_id],
            "start_date": "2026-12-01",
            "end_date": "2026-12-21",
            "include_farm_features": True,
            "include_simulated_telemetry": include_simulated,
        },
        domain_sources={
            "weather_daily": ["POWER_DAILY_20261220"],
            "soil_estimates": ["soilgrids_v2:soc:0-5cm"],
            "soil_lab": ["RPT-2026-88"],
            "satellite_indices": ["S2A_READY", "S2B_CLOUDY"],
            "telemetry_observed": ["HW-001"],
            "telemetry_simulated": ["VSIM-001"] if include_simulated else [],
        },
        row_counts=row_counts,
        generated_at_utc=datetime(2026, 12, 25, 14, 0, 0, tzinfo=UTC),
    )
    return bundle, manifest


def test_csv_formula_safety_neutralizes_injection_and_preserves_negative_numbers() -> None:
    assert sanitize_csv_cell(None) == ""
    assert sanitize_csv_cell(True) == "true"
    assert sanitize_csv_cell(False) == "false"
    assert sanitize_csv_cell(date(2026, 12, 25)) == "2026-12-25"
    assert sanitize_csv_cell(datetime(2026, 12, 25, 14, 0, tzinfo=UTC)) == "2026-12-25T14:00:00Z"

    # Negative numeric literals remain untouched
    assert sanitize_csv_cell(-12.45) == "-12.45"
    assert sanitize_csv_cell("-12.45") == "-12.45"
    assert sanitize_csv_cell("-122.4194") == "-122.4194"
    assert sanitize_csv_cell("-0.145") == "-0.145"
    assert sanitize_csv_cell("-5") == "-5"
    assert sanitize_csv_cell("  -0.08 ") == "  -0.08 "

    # Formula injection triggers receive leading single quote (including leading whitespace/tabs)
    assert sanitize_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_csv_cell("+SUM(1,2)") == "'+SUM(1,2)"
    assert sanitize_csv_cell('@HYPERLINK("http://evil.invalid","x")') == '\'@HYPERLINK("http://evil.invalid","x")'
    assert sanitize_csv_cell("\t=1+1") == "'\t=1+1"
    assert sanitize_csv_cell("\t+2+5") == "'\t+2+5"
    assert sanitize_csv_cell("\r+1+1") == "'\r+1+1"
    assert sanitize_csv_cell("-cmd") == "'-cmd"
    assert sanitize_csv_cell("-cmd /c calc") == "'-cmd /c calc"
    assert sanitize_csv_cell("  =SUM(1,2)") == "'  =SUM(1,2)"
    assert sanitize_csv_cell("  =2+2") == "'  =2+2"
    assert sanitize_csv_cell(" \t@HYPERLINK(\"x\",\"y\")") == "' \t@HYPERLINK(\"x\",\"y\")"
    assert sanitize_csv_cell("abc\x00def") == "abcdef"


def test_csv_zip_pre_1980_timestamp_clamped_to_valid_dos_date() -> None:
    bundle, manifest = _sample_bundle(include_simulated=False)
    manifest["generated_at_utc"] = "1970-01-01T00:00:00Z"
    zip_bytes = serialize_csv_zip_bundle(bundle, manifest)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for info in zf.infolist():
            assert info.date_time[0] >= 1980


def test_geojson_bundle_rfc7946_and_epistemic_separation() -> None:
    bundle, manifest = _sample_bundle(include_simulated=False)
    raw = serialize_geojson_bundle(bundle, manifest)
    doc = json.loads(raw.decode("utf-8"))

    assert doc["type"] == "FeatureCollection"
    assert doc["loamgrid_provenance"]["schema_version"] == EXPORT_SCHEMA_VERSION
    assert doc["loamgrid_provenance"]["method_version"] == EXPORT_METHOD_VERSION

    kinds = [feat["properties"]["feature_kind"] for feat in doc["features"]]
    assert kinds == ["parcel", "farm_feature", "soil_sample", "device"]

    parcel_props = doc["features"][0]["properties"]
    assert parcel_props["area_ha"] == 12.45
    assert parcel_props["perimeter_crs_epsg"] == 32642
    assert parcel_props["soil_baseline_summary"]["epistemic_badge"] == "ESTIMATED"
    assert parcel_props["lab_sample_count"]["epistemic_badge"] == "MEASURED"

    soil_props = doc["features"][2]["properties"]
    assert soil_props["data_kind"] == "lab_measured"
    assert soil_props["epistemic_badge"] == "MEASURED"
    assert soil_props["lab_report_id"] == "RPT-2026-88"

    device_props = doc["features"][3]["properties"]
    assert device_props["is_virtual"] is False
    assert device_props["epistemic_badge"] == "MEASURED"


def test_csv_zip_bundle_separation_nulls_attributions_and_formula_safety() -> None:
    bundle_no_sim, manifest_no_sim = _sample_bundle(include_simulated=False)
    zip_bytes = serialize_csv_zip_bundle(bundle_no_sim, manifest_no_sim)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "provenance_manifest.json" in names
        assert "ATTRIBUTIONS.txt" in names
        assert "soil_estimates_modeled.csv" in names
        assert "soil_lab_measured.csv" in names
        assert "satellite_index_summaries.csv" in names
        assert "sensor_readings_observed.csv" in names
        assert "sensor_readings_simulated.csv" not in names

        attr_txt = zf.read("ATTRIBUTIONS.txt").decode("utf-8")
        assert "Copernicus Sentinel" in attr_txt
        assert "Open-Meteo" in attr_txt
        assert "NASA Langley Research Center" in attr_txt
        assert "ISRIC" in attr_txt

        # Verify formula injection neutralized in parcels.csv & farm_features.csv
        parcel_rows = list(csv.DictReader(io.StringIO(zf.read("parcels.csv").decode("utf-8"))))
        assert parcel_rows[0]["name"].startswith("'=CMD")
        assert parcel_rows[0]["notes"] == "'+SUM(1,2)"

        feat_rows = list(csv.DictReader(io.StringIO(zf.read("farm_features.csv").decode("utf-8"))))
        assert feat_rows[0]["name"].startswith("'@HYPERLINK")
        assert feat_rows[0]["notes"] == "'-cmd /c whoami"

        # Negative numeric literal in seasons.csv stays unquoted
        season_rows = list(csv.DictReader(io.StringIO(zf.read("seasons.csv").decode("utf-8"))))
        assert season_rows[0]["notes"] == "-12.45"

        # Cloud-masked satellite row keeps means blank (NOT 0.0)
        sat_rows = list(
            csv.DictReader(io.StringIO(zf.read("satellite_index_summaries.csv").decode("utf-8")))
        )
        assert len(sat_rows) == 2
        cloudy_row = next(r for r in sat_rows if r["scene_status"] == "unavailable_cloudy")
        assert cloudy_row["epistemic_badge"] == "UNAVAILABLE"
        assert cloudy_row["mean_value"] == ""
        assert cloudy_row["median_value"] == ""

        # Missing water balance inputs stay blank (NOT 0.0)
        wb_rows = list(csv.DictReader(io.StringIO(zf.read("water_balance.csv").decode("utf-8"))))
        assert wb_rows[0]["status"] == "insufficient_inputs"
        assert wb_rows[0]["etc_mm"] == ""

    # Opt-in simulated telemetry includes sensor_readings_simulated.csv cleanly
    bundle_sim, manifest_sim = _sample_bundle(include_simulated=True)
    zip_sim_bytes = serialize_csv_zip_bundle(bundle_sim, manifest_sim)
    with zipfile.ZipFile(io.BytesIO(zip_sim_bytes), "r") as zf:
        assert "sensor_readings_simulated.csv" in zf.namelist()
        sim_rows = list(
            csv.DictReader(io.StringIO(zf.read("sensor_readings_simulated.csv").decode("utf-8")))
        )
        assert len(sim_rows) == 1
        assert sim_rows[0]["data_kind"] == "simulated"
        assert sim_rows[0]["epistemic_badge"] == "SYNTHETIC"
        assert sim_rows[0]["scenario_name"] == "drought"


def test_json_bundle_manifest_and_exact_null_preservation() -> None:
    bundle, manifest = _sample_bundle(include_simulated=False)
    raw = serialize_json_bundle(bundle, manifest)
    doc = json.loads(raw.decode("utf-8"))

    assert doc["manifest"]["unit_system"] == "SI (canonical)"
    assert doc["manifest"]["crs"] == "EPSG:4326 (WGS84)"
    assert "POWER_DAILY_20261220" in doc["manifest"]["domains"]["weather_daily"]["source_ids"]
    assert "sensor_readings_simulated" not in doc

    wb_row = doc["water_balance"][0]
    assert wb_row["status"] == "insufficient_inputs"
    assert wb_row["etc_mm"] is None
    assert wb_row["missing_inputs"] == ["season.crop_preset"]

    cloudy_sat = doc["satellite_scenes_and_indices"][1]
    assert cloudy_sat["scene_status"] == "unavailable_cloudy"
    assert cloudy_sat["mean_value"] is None
    assert cloudy_sat["epistemic_badge"] == "UNAVAILABLE"
