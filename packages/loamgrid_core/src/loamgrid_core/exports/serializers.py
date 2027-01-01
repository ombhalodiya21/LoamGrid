# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import csv
import io
import json
import zipfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from loamgrid_core.exports.csv_safety import sanitize_csv_cell


@dataclass(frozen=True, slots=True)
class ExportParcelRecord:
    """Parcel record for provenance-complete export serialization."""

    id: str
    parcel_code: str
    name: str
    boundary_geojson: dict[str, Any]
    centroid_lon: float
    centroid_lat: float
    bbox: list[float]
    label_point: dict[str, float]
    area_ha: float
    perimeter_m: float
    perimeter_crs_epsg: int
    area_method: str
    status: str
    notes: str | None
    active_season_summary: dict[str, Any] | None
    latest_ready_satellite_summary: dict[str, Any] | None
    soil_baseline_summary: dict[str, Any] | None
    lab_sample_count: int
    created_at_utc: str
    updated_at_utc: str
    active_calibration: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ExportFarmFeatureRecord:
    """Permanent farm feature record."""

    id: str
    name: str
    category: str
    geometry_type: str
    geometry_geojson: dict[str, Any]
    notes: str | None
    created_at_utc: str


@dataclass(frozen=True, slots=True)
class ExportSeasonRecord:
    """Crop rotation season record."""

    id: str
    parcel_id: str
    parcel_code: str
    season_year: int
    crop_name: str
    variety: str | None
    crop_preset_slug: str | None
    sowing_date: str | None
    expected_harvest_date: str | None
    irrigation_method: str
    status: str
    notes: str | None
    source_citation: str
    created_at_utc: str


@dataclass(frozen=True, slots=True)
class ExportWeatherDailyRecord:
    """Canonical daily weather observation/forecast/reanalysis row."""

    parcel_id: str
    parcel_code: str
    local_date: str
    timezone_name: str
    provider: str
    data_kind: str
    epistemic_badge: str
    elevation_m: float | None
    temp_c: float | None
    tmin_c: float | None
    tmax_c: float | None
    rh_pct: float | None
    rh_min_pct: float | None
    rh_max_pct: float | None
    precip_mm: float | None
    precip_prob_pct: float | None
    wind_10m_ms: float | None
    wind_2m_ms: float | None
    solar_rad_mj_m2: float | None
    source_identifier: str
    observed_at_utc: str
    retrieved_at_utc: str
    is_stale_cache: bool


@dataclass(frozen=True, slots=True)
class ExportWaterBalanceRecord:
    """Daily FAO-56 water balance and capped GDD output."""

    parcel_id: str
    parcel_code: str
    season_id: str
    balance_date: str
    weather_data_kind: str
    weather_provider: str
    et0_mm: float | None
    kc: float | None
    etc_mm: float | None
    crop_stage: str | None
    precip_mm: float | None
    effective_precip_mm: float | None
    irrigation_mm: float
    daily_balance_mm: float | None
    cumulative_deficit_mm: float | None
    gdd_daily: float | None
    gdd_cumulative: float | None
    status: str
    missing_inputs: list[str]
    method_version: str
    assumptions: list[str]
    computed_at_utc: str


@dataclass(frozen=True, slots=True)
class ExportSoilEstimateRecord:
    """ISRIC SoilGrids v2.0 250 m modeled soil baseline row (ESTIMATED)."""

    parcel_id: str
    parcel_code: str
    provider: str
    provider_version: str
    spatial_cell_key: str
    query_lon: float
    query_lat: float
    spatial_resolution_m: int
    property_code: str
    depth_label: str
    depth_top_cm: int
    depth_bottom_cm: int
    mean_value: float | None
    q05_value: float | None
    q50_value: float | None
    q95_value: float | None
    uncertainty_value: float | None
    unit: str
    mapped_unit: str
    conversion_factor: float
    status: str
    source_identifier: str
    retrieved_at_utc: str
    is_stale_cache: bool


@dataclass(frozen=True, slots=True)
class ExportSoilLabRecord:
    """Physical laboratory soil assay analyte row (MEASURED)."""

    sample_id: str
    parcel_id: str
    parcel_code: str
    sample_code: str
    sampled_at: str
    longitude: float
    latitude: float
    depth_top_cm: int
    depth_bottom_cm: int
    within_parcel_boundary: bool
    lab_name: str | None
    lab_report_id: str | None
    lab_method: str | None
    analyte_code: str
    measured_value: float
    unit: str
    analytical_method: str | None
    created_at_utc: str


@dataclass(frozen=True, slots=True)
class ExportSatelliteIndexRecord:
    """Sentinel-2 scene & zonal index summary (null/blank means on unavailable_cloudy)."""

    scene_id: str
    parcel_id: str
    parcel_code: str
    stac_item_id: str
    collection: str
    acquired_at_utc: str
    retrieved_at_utc: str
    scene_status: str
    epistemic_badge: str
    scl_mask_version: str
    valid_pixel_fraction: float
    cloud_shadow_fraction: float
    nodata_fraction: float
    unavailable_reason: str | None
    is_stale_cache: bool
    index_code: str | None
    native_resolution_m: int | None
    resampling_method: str | None
    method_version: str | None
    mean_value: float | None
    median_value: float | None
    std_value: float | None
    min_value: float | None
    max_value: float | None
    p10_value: float | None
    p90_value: float | None


@dataclass(frozen=True, slots=True)
class ExportSensorReadingRecord:
    """Observed (MEASURED) or simulated (SYNTHETIC) sensor telemetry reading."""

    reading_id: str
    device_id: str
    device_code: str
    device_name: str
    device_type: str
    is_virtual: bool
    parcel_id: str | None
    parcel_code: str | None
    longitude: float
    latitude: float
    data_kind: str
    epistemic_badge: str
    metric_code: str
    value: float
    unit: str
    observed_at_utc: str
    ingested_at_utc: str
    source_tag: str
    scenario_name: str | None
    quality_flag: str


@dataclass(frozen=True, slots=True)
class ExportDeviceGeoRecord:
    """Telemetry device point feature for GeoJSON export."""

    device_id: str
    device_code: str
    name: str
    device_type: str
    is_virtual: bool
    parcel_id: str | None
    parcel_code: str | None
    longitude: float
    latitude: float
    within_parcel_boundary: bool
    status: str
    last_seen_at_utc: str | None


@dataclass(frozen=True, slots=True)
class ExportFieldEventRecord:
    """Field scouting observation record (ready attachment SHA-256s only; zero staging keys)."""

    event_id: str
    parcel_id: str
    client_event_id: str
    version: int
    category: str
    severity: str
    title: str
    notes: str | None
    longitude: float
    latitude: float
    within_parcel_boundary: bool
    gps_accuracy_m: float | None
    location_source: str
    observed_at_utc: str
    ready_attachment_count: int
    ready_attachment_sha256s: list[str]


@dataclass(frozen=True, slots=True)
class ExportApplicationLogRecord:
    """Parcel application, fertilization, spray, or irrigation log record."""

    application_id: str
    parcel_id: str
    season_id: str | None
    operation_type: str
    input_name: str | None
    batch_code: str | None
    applied_at_utc: str
    applied_local_date: str
    quantity_total: str | None
    unit: str | None
    area_treated_ha: str
    rate_per_ha: str | None
    irrigation_mm: str | None
    earliest_safe_harvest_date: str | None
    earliest_reentry_at_utc: str | None
    notes: str | None


@dataclass(frozen=True, slots=True)
class ExportCostEntryRecord:
    """Exact Decimal cost ledger entry isolated by currency_code."""

    cost_id: str
    parcel_id: str | None
    season_id: str | None
    application_log_id: str | None
    category: str
    description: str
    incurred_on: str
    amount: str
    currency_code: str
    auto_generated: bool
    notes: str | None


@dataclass(frozen=True, slots=True)
class ExportHarvestRecord:
    """Parcel harvest mass, moisture adjustment, and optional revenue record."""

    harvest_id: str
    parcel_id: str
    season_id: str | None
    harvested_at: str
    crop_name: str
    harvested_area_ha: str
    gross_quantity_kg: str
    moisture_pct: str | None
    standard_moisture_pct: str | None
    dry_quantity_kg: str | None
    yield_t_ha: str
    sale_price_per_kg: str | None
    gross_revenue: str | None
    currency_code: str | None
    phi_warning_flag: bool
    notes: str | None


@dataclass(frozen=True, slots=True)
class ExportAdvisoryRecord:
    """Deterministic rule-based inspection advisory record."""

    advisory_id: str
    parcel_id: str | None
    rule_code: str
    severity: str
    status: str
    epistemic_badge: str
    data_kind: str
    title: str
    method_version: str
    first_detected_at_utc: str
    last_evaluated_at_utc: str
    resolved_at_utc: str | None
    thresholds_json: dict[str, Any]
    evidence_json: dict[str, Any]
    advisory_boundary_note: str


@dataclass(frozen=True, slots=True)
class ExportParcelCalibrationRecord:
    """Parcel or season FAO-56 calibration override record."""

    calibration_id: str
    parcel_id: str
    season_id: str | None
    calibration_source: str
    taw_mm: float | None
    root_depth_m: float | None
    kc_ini_override: float | None
    kc_mid_override: float | None
    kc_end_override: float | None
    soil_sample_id: str | None
    is_active: bool
    rationale: str
    created_at_utc: str


@dataclass(frozen=True, slots=True)
class ExportSeasonRollupRecord:
    """Materialized multi-season parcel summary with WUE, spectral, and currency-isolated economics."""

    rollup_id: str
    parcel_id: str
    parcel_code: str
    season_id: str
    season_year: int
    crop_name: str
    crop_slug: str
    crop_family: str
    sowing_date: str | None
    harvest_date: str | None
    parcel_area_ha: str
    harvest_count: int
    total_harvest_kg: str | None
    yield_t_ha: str | None
    water_balance_status: str
    water_balance_days_computed: int
    total_precip_mm: str | None
    effective_precip_mm: str | None
    irrigation_mm: str | None
    total_et0_mm: str | None
    total_etc_mm: str | None
    peak_deficit_mm: str | None
    total_gdd: str | None
    water_use_efficiency_kg_m3: str | None
    calibration_status: str
    calibration_source: str | None
    taw_mm_used: float
    ready_scene_count: int
    cloudy_scene_count: int
    peak_ndvi: float | None
    peak_ndvi_date: str | None
    mean_ndvi: float | None
    integrated_ndvi: float | None
    peak_ndmi: float | None
    mean_ndmi: float | None
    spectral_20m_disclosed: bool
    applied_n_kg_ha: str
    applied_p2o5_kg_ha: str
    applied_k2o_kg_ha: str
    application_count: int
    scouting_event_count: int
    economics_by_currency: list[dict[str, Any]]
    method_version: str
    computed_at_utc: str
    parcel_name: str = ""
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExportDatasetBundle:
    """Typed, strictly epistemically separated dataset passed to export serializers."""

    parcels: tuple[ExportParcelRecord, ...] = ()
    farm_features: tuple[ExportFarmFeatureRecord, ...] = ()
    seasons: tuple[ExportSeasonRecord, ...] = ()
    weather_daily: tuple[ExportWeatherDailyRecord, ...] = ()
    water_balance: tuple[ExportWaterBalanceRecord, ...] = ()
    soil_estimates_modeled: tuple[ExportSoilEstimateRecord, ...] = ()
    soil_lab_measured: tuple[ExportSoilLabRecord, ...] = ()
    satellite_scenes_and_indices: tuple[ExportSatelliteIndexRecord, ...] = ()
    sensor_readings_observed: tuple[ExportSensorReadingRecord, ...] = ()
    sensor_readings_simulated: tuple[ExportSensorReadingRecord, ...] = ()
    devices: tuple[ExportDeviceGeoRecord, ...] = ()
    field_events: tuple[ExportFieldEventRecord, ...] = ()
    application_logs: tuple[ExportApplicationLogRecord, ...] = ()
    cost_entries: tuple[ExportCostEntryRecord, ...] = ()
    harvest_records: tuple[ExportHarvestRecord, ...] = ()
    advisories: tuple[ExportAdvisoryRecord, ...] = ()
    parcel_calibrations: tuple[ExportParcelCalibrationRecord, ...] = ()
    season_rollups: tuple[ExportSeasonRollupRecord, ...] = ()
    requested_domains: tuple[str, ...] = ()
    include_farm_features: bool = True
    include_simulated_telemetry: bool = False


def _resolved_domains(bundle: ExportDatasetBundle, manifest: Mapping[str, Any]) -> list[str]:
    if bundle.requested_domains:
        return list(bundle.requested_domains)
    raw = manifest.get("requested_domains", [])
    return [str(item) for item in raw] if isinstance(raw, Sequence) else []


def serialize_geojson_bundle(
    bundle: ExportDatasetBundle,
    manifest: Mapping[str, Any],
) -> bytes:
    """Serialize parcels, features, lab soil samples, and devices into RFC 7946 GeoJSON."""
    requested = set(_resolved_domains(bundle, manifest))
    features: list[dict[str, Any]] = []

    if "parcels" in requested or not requested:
        for parcel in bundle.parcels:
            soil_summary = (
                dict(parcel.soil_baseline_summary)
                if parcel.soil_baseline_summary is not None
                else None
            )
            if soil_summary is not None:
                soil_summary.setdefault("data_kind", "global_model")
                soil_summary.setdefault("epistemic_badge", "ESTIMATED")
            features.append(
                {
                    "type": "Feature",
                    "id": f"parcel:{parcel.id}",
                    "geometry": parcel.boundary_geojson,
                    "properties": {
                        "feature_kind": "parcel",
                        "parcel_id": parcel.id,
                        "parcel_code": parcel.parcel_code,
                        "name": parcel.name,
                        "area_ha": parcel.area_ha,
                        "perimeter_m": parcel.perimeter_m,
                        "perimeter_crs_epsg": parcel.perimeter_crs_epsg,
                        "area_method": parcel.area_method,
                        "bbox": parcel.bbox,
                        "label_point": parcel.label_point,
                        "status": parcel.status,
                        "notes": parcel.notes,
                        "active_season": parcel.active_season_summary,
                        "latest_ready_satellite_summary": parcel.latest_ready_satellite_summary,
                        "soil_baseline_summary": soil_summary,
                        "lab_sample_count": {
                            "count": parcel.lab_sample_count,
                            "data_kind": "lab_measured",
                            "epistemic_badge": "MEASURED",
                        },
                        **(
                            {"active_calibration": parcel.active_calibration}
                            if parcel.active_calibration is not None
                            else {}
                        ),
                        "created_at_utc": parcel.created_at_utc,
                        "updated_at_utc": parcel.updated_at_utc,
                    },
                }
            )

    if bundle.include_farm_features:
        for feat in bundle.farm_features:
            features.append(
                {
                    "type": "Feature",
                    "id": f"farm_feature:{feat.id}",
                    "geometry": feat.geometry_geojson,
                    "properties": {
                        "feature_kind": "farm_feature",
                        "feature_id": feat.id,
                        "name": feat.name,
                        "category": feat.category,
                        "geometry_type": feat.geometry_type,
                        "notes": feat.notes,
                        "created_at_utc": feat.created_at_utc,
                    },
                }
            )

    if "soil_lab" in requested:
        grouped_samples: dict[str, list[ExportSoilLabRecord]] = defaultdict(list)
        for row in bundle.soil_lab_measured:
            grouped_samples[row.sample_id].append(row)
        for sample_id in sorted(grouped_samples.keys()):
            rows = grouped_samples[sample_id]
            first = rows[0]
            features.append(
                {
                    "type": "Feature",
                    "id": f"soil_sample:{sample_id}",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [first.longitude, first.latitude],
                    },
                    "properties": {
                        "feature_kind": "soil_sample",
                        "sample_id": sample_id,
                        "parcel_id": first.parcel_id,
                        "parcel_code": first.parcel_code,
                        "sample_code": first.sample_code,
                        "sampled_at": first.sampled_at,
                        "depth_top_cm": first.depth_top_cm,
                        "depth_bottom_cm": first.depth_bottom_cm,
                        "within_parcel_boundary": first.within_parcel_boundary,
                        "lab_name": first.lab_name,
                        "lab_report_id": first.lab_report_id,
                        "lab_method": first.lab_method,
                        "data_kind": "lab_measured",
                        "epistemic_badge": "MEASURED",
                        "results": [
                            {
                                "analyte_code": item.analyte_code,
                                "measured_value": item.measured_value,
                                "unit": item.unit,
                                "analytical_method": item.analytical_method,
                            }
                            for item in rows
                        ],
                    },
                }
            )

    include_obs_dev = "telemetry_observed" in requested
    include_sim_dev = "telemetry_simulated" in requested and bundle.include_simulated_telemetry
    if include_obs_dev or include_sim_dev:
        for dev in bundle.devices:
            if dev.is_virtual and not include_sim_dev:
                continue
            if not dev.is_virtual and not include_obs_dev:
                continue
            features.append(
                {
                    "type": "Feature",
                    "id": f"device:{dev.device_id}",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [dev.longitude, dev.latitude],
                    },
                    "properties": {
                        "feature_kind": "device",
                        "device_id": dev.device_id,
                        "device_code": dev.device_code,
                        "name": dev.name,
                        "device_type": dev.device_type,
                        "parcel_id": dev.parcel_id,
                        "parcel_code": dev.parcel_code,
                        "within_parcel_boundary": dev.within_parcel_boundary,
                        "is_virtual": dev.is_virtual,
                        "data_kind": "simulated" if dev.is_virtual else "observed",
                        "epistemic_badge": "SYNTHETIC" if dev.is_virtual else "MEASURED",
                        "status": dev.status,
                        "last_seen_at_utc": dev.last_seen_at_utc,
                    },
                }
            )

    if "field_events" in requested:
        for ev in bundle.field_events:
            features.append(
                {
                    "type": "Feature",
                    "id": f"field_event:{ev.event_id}",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [ev.longitude, ev.latitude],
                    },
                    "properties": {
                        "feature_kind": "field_event",
                        "event_id": ev.event_id,
                        "parcel_id": ev.parcel_id,
                        "client_event_id": ev.client_event_id,
                        "version": ev.version,
                        "category": ev.category,
                        "severity": ev.severity,
                        "title": ev.title,
                        "notes": ev.notes,
                        "within_parcel_boundary": ev.within_parcel_boundary,
                        "gps_accuracy_m": ev.gps_accuracy_m,
                        "location_source": ev.location_source,
                        "observed_at_utc": ev.observed_at_utc,
                        "ready_attachment_count": ev.ready_attachment_count,
                        "ready_attachment_sha256s": ev.ready_attachment_sha256s,
                        "data_kind": "field_observation",
                        "epistemic_badge": "MEASURED",
                    },
                }
            )

    payload = {
        "type": "FeatureCollection",
        "loamgrid_provenance": dict(manifest),
        "features": features,
    }
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def serialize_json_bundle(
    bundle: ExportDatasetBundle,
    manifest: Mapping[str, Any],
) -> bytes:
    """Serialize requested domains into deterministic UTF-8 JSON with strict epistemic keys."""
    requested = set(_resolved_domains(bundle, manifest))
    payload: dict[str, Any] = {
        "manifest": json.loads(json.dumps(manifest, sort_keys=True, ensure_ascii=False)),
    }

    if "parcels" in requested:
        payload["parcels"] = [
            {
                "parcel_id": p.id,
                "parcel_code": p.parcel_code,
                "name": p.name,
                "boundary": p.boundary_geojson,
                "centroid": {"lon": p.centroid_lon, "lat": p.centroid_lat},
                "bbox": p.bbox,
                "label_point": p.label_point,
                "area_ha": p.area_ha,
                "perimeter_m": p.perimeter_m,
                "perimeter_crs_epsg": p.perimeter_crs_epsg,
                "area_method": p.area_method,
                "status": p.status,
                "notes": p.notes,
                "active_season": p.active_season_summary,
                "data_kind": "observed",
                "epistemic_badge": "MEASURED",
                "created_at_utc": p.created_at_utc,
                "updated_at_utc": p.updated_at_utc,
            }
            for p in bundle.parcels
        ]
        if bundle.include_farm_features:
            payload["farm_features"] = [
                {
                    "feature_id": f.id,
                    "name": f.name,
                    "category": f.category,
                    "geometry_type": f.geometry_type,
                    "geometry": f.geometry_geojson,
                    "notes": f.notes,
                    "created_at_utc": f.created_at_utc,
                }
                for f in bundle.farm_features
            ]

    if "seasons" in requested:
        payload["seasons"] = [
            {
                "season_id": s.id,
                "parcel_id": s.parcel_id,
                "parcel_code": s.parcel_code,
                "season_year": s.season_year,
                "crop_name": s.crop_name,
                "variety": s.variety,
                "crop_preset_slug": s.crop_preset_slug,
                "sowing_date": s.sowing_date,
                "expected_harvest_date": s.expected_harvest_date,
                "irrigation_method": s.irrigation_method,
                "status": s.status,
                "notes": s.notes,
                "source_citation": s.source_citation,
                "created_at_utc": s.created_at_utc,
            }
            for s in bundle.seasons
        ]

    if "weather_daily" in requested:
        payload["weather_daily"] = [
            {
                "parcel_id": w.parcel_id,
                "parcel_code": w.parcel_code,
                "local_date": w.local_date,
                "timezone_name": w.timezone_name,
                "provider": w.provider,
                "data_kind": w.data_kind,
                "epistemic_badge": w.epistemic_badge,
                "elevation_m": w.elevation_m,
                "temp_c": w.temp_c,
                "tmin_c": w.tmin_c,
                "tmax_c": w.tmax_c,
                "rh_pct": w.rh_pct,
                "rh_min_pct": w.rh_min_pct,
                "rh_max_pct": w.rh_max_pct,
                "precip_mm": w.precip_mm,
                "precip_prob_pct": w.precip_prob_pct,
                "wind_10m_ms": w.wind_10m_ms,
                "wind_2m_ms": w.wind_2m_ms,
                "solar_rad_mj_m2": w.solar_rad_mj_m2,
                "source_identifier": w.source_identifier,
                "observed_at_utc": w.observed_at_utc,
                "retrieved_at_utc": w.retrieved_at_utc,
                "is_stale_cache": w.is_stale_cache,
            }
            for w in bundle.weather_daily
        ]

    if "water_balance" in requested:
        payload["water_balance"] = [
            {
                "parcel_id": wb.parcel_id,
                "parcel_code": wb.parcel_code,
                "season_id": wb.season_id,
                "balance_date": wb.balance_date,
                "weather_data_kind": wb.weather_data_kind,
                "weather_provider": wb.weather_provider,
                "data_kind": wb.weather_data_kind,
                "epistemic_badge": (
                    "INSUFFICIENT_INPUTS" if wb.status == "insufficient_inputs" else "ESTIMATED"
                ),
                "et0_mm": wb.et0_mm,
                "kc": wb.kc,
                "etc_mm": wb.etc_mm,
                "crop_stage": wb.crop_stage,
                "precip_mm": wb.precip_mm,
                "effective_precip_mm": wb.effective_precip_mm,
                "irrigation_mm": wb.irrigation_mm,
                "daily_balance_mm": wb.daily_balance_mm,
                "cumulative_deficit_mm": wb.cumulative_deficit_mm,
                "gdd_daily": wb.gdd_daily,
                "gdd_cumulative": wb.gdd_cumulative,
                "status": wb.status,
                "missing_inputs": wb.missing_inputs,
                "method_version": wb.method_version,
                "assumptions": wb.assumptions,
                "computed_at_utc": wb.computed_at_utc,
            }
            for wb in bundle.water_balance
        ]

    if "soil_estimates" in requested:
        payload["soil_estimates_modeled"] = [
            {
                "parcel_id": se.parcel_id,
                "parcel_code": se.parcel_code,
                "provider": se.provider,
                "provider_version": se.provider_version,
                "data_kind": "global_model",
                "epistemic_badge": "ESTIMATED",
                "spatial_cell_key": se.spatial_cell_key,
                "query_lon": se.query_lon,
                "query_lat": se.query_lat,
                "spatial_resolution_m": se.spatial_resolution_m,
                "property_code": se.property_code,
                "depth_label": se.depth_label,
                "depth_top_cm": se.depth_top_cm,
                "depth_bottom_cm": se.depth_bottom_cm,
                "mean_value": se.mean_value,
                "q05_value": se.q05_value,
                "q50_value": se.q50_value,
                "q95_value": se.q95_value,
                "uncertainty_value": se.uncertainty_value,
                "unit": se.unit,
                "mapped_unit": se.mapped_unit,
                "conversion_factor": se.conversion_factor,
                "status": se.status,
                "source_identifier": se.source_identifier,
                "retrieved_at_utc": se.retrieved_at_utc,
                "is_stale_cache": se.is_stale_cache,
            }
            for se in bundle.soil_estimates_modeled
        ]

    if "soil_lab" in requested:
        payload["soil_lab_measured"] = [
            {
                "sample_id": sl.sample_id,
                "parcel_id": sl.parcel_id,
                "parcel_code": sl.parcel_code,
                "sample_code": sl.sample_code,
                "data_kind": "lab_measured",
                "epistemic_badge": "MEASURED",
                "sampled_at": sl.sampled_at,
                "longitude": sl.longitude,
                "latitude": sl.latitude,
                "depth_top_cm": sl.depth_top_cm,
                "depth_bottom_cm": sl.depth_bottom_cm,
                "within_parcel_boundary": sl.within_parcel_boundary,
                "lab_name": sl.lab_name,
                "lab_report_id": sl.lab_report_id,
                "lab_method": sl.lab_method,
                "analyte_code": sl.analyte_code,
                "measured_value": sl.measured_value,
                "unit": sl.unit,
                "analytical_method": sl.analytical_method,
                "created_at_utc": sl.created_at_utc,
            }
            for sl in bundle.soil_lab_measured
        ]

    if "satellite_indices" in requested:
        payload["satellite_scenes_and_indices"] = [
            {
                "scene_id": sat.scene_id,
                "parcel_id": sat.parcel_id,
                "parcel_code": sat.parcel_code,
                "stac_item_id": sat.stac_item_id,
                "collection": sat.collection,
                "data_kind": "satellite_derived",
                "epistemic_badge": sat.epistemic_badge,
                "acquired_at_utc": sat.acquired_at_utc,
                "retrieved_at_utc": sat.retrieved_at_utc,
                "scene_status": sat.scene_status,
                "scl_mask_version": sat.scl_mask_version,
                "valid_pixel_fraction": sat.valid_pixel_fraction,
                "cloud_shadow_fraction": sat.cloud_shadow_fraction,
                "nodata_fraction": sat.nodata_fraction,
                "unavailable_reason": sat.unavailable_reason,
                "is_stale_cache": sat.is_stale_cache,
                "index_code": sat.index_code,
                "native_resolution_m": sat.native_resolution_m,
                "resampling_method": sat.resampling_method,
                "method_version": sat.method_version,
                "mean_value": sat.mean_value,
                "median_value": sat.median_value,
                "std_value": sat.std_value,
                "min_value": sat.min_value,
                "max_value": sat.max_value,
                "p10_value": sat.p10_value,
                "p90_value": sat.p90_value,
            }
            for sat in bundle.satellite_scenes_and_indices
        ]

    if "telemetry_observed" in requested:
        payload["sensor_readings_observed"] = [
            {
                "reading_id": r.reading_id,
                "device_id": r.device_id,
                "device_code": r.device_code,
                "device_name": r.device_name,
                "device_type": r.device_type,
                "is_virtual": False,
                "parcel_id": r.parcel_id,
                "parcel_code": r.parcel_code,
                "longitude": r.longitude,
                "latitude": r.latitude,
                "data_kind": "observed",
                "epistemic_badge": "MEASURED",
                "metric_code": r.metric_code,
                "value": r.value,
                "unit": r.unit,
                "observed_at_utc": r.observed_at_utc,
                "ingested_at_utc": r.ingested_at_utc,
                "source_tag": r.source_tag,
                "quality_flag": r.quality_flag,
            }
            for r in bundle.sensor_readings_observed
        ]

    if "telemetry_simulated" in requested and bundle.include_simulated_telemetry:
        payload["sensor_readings_simulated"] = [
            {
                "reading_id": r.reading_id,
                "device_id": r.device_id,
                "device_code": r.device_code,
                "device_name": r.device_name,
                "device_type": r.device_type,
                "is_virtual": True,
                "parcel_id": r.parcel_id,
                "parcel_code": r.parcel_code,
                "longitude": r.longitude,
                "latitude": r.latitude,
                "data_kind": "simulated",
                "epistemic_badge": "SYNTHETIC",
                "metric_code": r.metric_code,
                "value": r.value,
                "unit": r.unit,
                "observed_at_utc": r.observed_at_utc,
                "ingested_at_utc": r.ingested_at_utc,
                "source_tag": r.source_tag,
                "scenario_name": r.scenario_name,
                "quality_flag": r.quality_flag,
            }
            for r in bundle.sensor_readings_simulated
        ]

    if "field_events" in requested:
        payload["field_events"] = [
            {
                "event_id": ev.event_id,
                "parcel_id": ev.parcel_id,
                "client_event_id": ev.client_event_id,
                "version": ev.version,
                "category": ev.category,
                "severity": ev.severity,
                "title": ev.title,
                "notes": ev.notes,
                "longitude": ev.longitude,
                "latitude": ev.latitude,
                "within_parcel_boundary": ev.within_parcel_boundary,
                "gps_accuracy_m": ev.gps_accuracy_m,
                "location_source": ev.location_source,
                "observed_at_utc": ev.observed_at_utc,
                "ready_attachment_count": ev.ready_attachment_count,
                "ready_attachment_sha256s": ev.ready_attachment_sha256s,
                "data_kind": "observed",
                "epistemic_badge": "MEASURED",
            }
            for ev in bundle.field_events
        ]

    if "application_logs" in requested:
        payload["application_logs"] = [
            {
                "application_id": a.application_id,
                "parcel_id": a.parcel_id,
                "season_id": a.season_id,
                "operation_type": a.operation_type,
                "input_name": a.input_name,
                "batch_code": a.batch_code,
                "applied_at_utc": a.applied_at_utc,
                "applied_local_date": a.applied_local_date,
                "quantity_total": a.quantity_total,
                "unit": a.unit,
                "area_treated_ha": a.area_treated_ha,
                "rate_per_ha": a.rate_per_ha,
                "irrigation_mm": a.irrigation_mm,
                "earliest_safe_harvest_date": a.earliest_safe_harvest_date,
                "earliest_reentry_at_utc": a.earliest_reentry_at_utc,
                "notes": a.notes,
                "data_kind": "observed",
                "epistemic_badge": "MEASURED",
            }
            for a in bundle.application_logs
        ]

    if "cost_entries" in requested:
        payload["cost_entries"] = [
            {
                "cost_id": c.cost_id,
                "parcel_id": c.parcel_id,
                "season_id": c.season_id,
                "application_log_id": c.application_log_id,
                "category": c.category,
                "description": c.description,
                "incurred_on": c.incurred_on,
                "amount": c.amount,
                "currency_code": c.currency_code,
                "auto_generated": c.auto_generated,
                "notes": c.notes,
                "data_kind": "observed",
                "epistemic_badge": "MEASURED",
            }
            for c in bundle.cost_entries
        ]

    if "harvest_records" in requested:
        payload["harvest_records"] = [
            {
                "harvest_id": h.harvest_id,
                "parcel_id": h.parcel_id,
                "season_id": h.season_id,
                "harvested_at": h.harvested_at,
                "crop_name": h.crop_name,
                "harvested_area_ha": h.harvested_area_ha,
                "gross_quantity_kg": h.gross_quantity_kg,
                "moisture_pct": h.moisture_pct,
                "standard_moisture_pct": h.standard_moisture_pct,
                "dry_quantity_kg": h.dry_quantity_kg,
                "yield_t_ha": h.yield_t_ha,
                "sale_price_per_kg": h.sale_price_per_kg,
                "gross_revenue": h.gross_revenue,
                "currency_code": h.currency_code,
                "phi_warning_flag": h.phi_warning_flag,
                "notes": h.notes,
                "data_kind": "observed",
                "epistemic_badge": "MEASURED",
            }
            for h in bundle.harvest_records
        ]

    if "advisories" in requested:
        payload["advisories"] = [
            {
                "advisory_id": adv.advisory_id,
                "parcel_id": adv.parcel_id,
                "rule_code": adv.rule_code,
                "severity": adv.severity,
                "status": adv.status,
                "epistemic_badge": adv.epistemic_badge,
                "data_kind": adv.data_kind,
                "title": adv.title,
                "method_version": adv.method_version,
                "first_detected_at_utc": adv.first_detected_at_utc,
                "last_evaluated_at_utc": adv.last_evaluated_at_utc,
                "resolved_at_utc": adv.resolved_at_utc,
                "thresholds_json": adv.thresholds_json,
                "evidence_json": adv.evidence_json,
                "advisory_boundary_note": adv.advisory_boundary_note,
            }
            for adv in bundle.advisories
        ]

    if "parcel_calibrations" in requested:
        payload["parcel_calibrations"] = [
            {
                "calibration_id": cal.calibration_id,
                "parcel_id": cal.parcel_id,
                "season_id": cal.season_id,
                "calibration_source": cal.calibration_source,
                "taw_mm": cal.taw_mm,
                "root_depth_m": cal.root_depth_m,
                "kc_ini_override": cal.kc_ini_override,
                "kc_mid_override": cal.kc_mid_override,
                "kc_end_override": cal.kc_end_override,
                "soil_sample_id": cal.soil_sample_id,
                "is_active": cal.is_active,
                "rationale": cal.rationale,
                "created_at_utc": cal.created_at_utc,
                "data_kind": "lab_measured",
                "epistemic_badge": "MEASURED",
            }
            for cal in bundle.parcel_calibrations
        ]

    if "season_rollups" in requested:
        payload["season_rollups"] = [
            {
                "rollup_id": r.rollup_id,
                "parcel_id": r.parcel_id,
                "parcel_code": r.parcel_code,
                "parcel_name": r.parcel_name,
                "season_id": r.season_id,
                "season_year": r.season_year,
                "crop_name": r.crop_name,
                "crop_slug": r.crop_slug,
                "crop_family": r.crop_family,
                "sowing_date": r.sowing_date,
                "harvest_date": r.harvest_date,
                "parcel_area_ha": r.parcel_area_ha,
                "harvest_count": r.harvest_count,
                "total_harvest_kg": r.total_harvest_kg,
                "yield_t_ha": r.yield_t_ha,
                "water_balance_status": r.water_balance_status,
                "water_balance_days_computed": r.water_balance_days_computed,
                "total_precip_mm": r.total_precip_mm,
                "effective_precip_mm": r.effective_precip_mm,
                "irrigation_mm": r.irrigation_mm,
                "total_et0_mm": r.total_et0_mm,
                "total_etc_mm": r.total_etc_mm,
                "peak_deficit_mm": r.peak_deficit_mm,
                "total_gdd": r.total_gdd,
                "water_use_efficiency_kg_m3": r.water_use_efficiency_kg_m3,
                "calibration_status": r.calibration_status,
                "calibration_source": r.calibration_source,
                "taw_mm_used": r.taw_mm_used,
                "ready_scene_count": r.ready_scene_count,
                "cloudy_scene_count": r.cloudy_scene_count,
                "peak_ndvi": r.peak_ndvi,
                "peak_ndvi_date": r.peak_ndvi_date,
                "mean_ndvi": r.mean_ndvi,
                "integrated_ndvi": r.integrated_ndvi,
                "peak_ndmi": r.peak_ndmi,
                "mean_ndmi": r.mean_ndmi,
                "spectral_20m_disclosed": r.spectral_20m_disclosed,
                "applied_n_kg_ha": r.applied_n_kg_ha,
                "applied_p2o5_kg_ha": r.applied_p2o5_kg_ha,
                "applied_k2o_kg_ha": r.applied_k2o_kg_ha,
                "application_count": r.application_count,
                "scouting_event_count": r.scouting_event_count,
                "economics_by_currency": r.economics_by_currency,
                "assumptions": list(r.assumptions),
                "method_version": r.method_version,
                "computed_at_utc": r.computed_at_utc,
                "data_kind": "satellite_derived",
                "epistemic_badge": "ESTIMATED",
            }
            for r in bundle.season_rollups
        ]

    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _write_csv_bytes(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([sanitize_csv_cell(col) for col in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(val) for val in row])
    return buf.getvalue().encode("utf-8")


def _zip_datetime_tuple(manifest: Mapping[str, Any]) -> tuple[int, int, int, int, int, int]:
    raw = str(manifest.get("generated_at_utc") or "")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC)
        if 1980 <= dt.year <= 2107:
            return (dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)
    except ValueError:
        pass
    return (2026, 1, 1, 0, 0, 0)


def _add_zip_entry(
    zf: zipfile.ZipFile,
    *,
    arcname: str,
    data: bytes,
    date_time: tuple[int, int, int, int, int, int],
) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=date_time)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)


def serialize_csv_zip_bundle(
    bundle: ExportDatasetBundle,
    manifest: Mapping[str, Any],
    *,
    attributions_txt: str | None = None,
) -> bytes:
    """Serialize requested domains into a deterministic, formula-safe CSV ZIP research bundle."""
    from loamgrid_core.exports.manifest import render_attributions_txt

    requested = set(_resolved_domains(bundle, manifest))
    dt_tuple = _zip_datetime_tuple(manifest)
    out = io.BytesIO()

    with zipfile.ZipFile(out, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        manifest_bytes = (
            json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        ).encode("utf-8")
        _add_zip_entry(zf, arcname="provenance_manifest.json", data=manifest_bytes, date_time=dt_tuple)

        attr_text = attributions_txt if attributions_txt is not None else render_attributions_txt(manifest)
        _add_zip_entry(
            zf,
            arcname="ATTRIBUTIONS.txt",
            data=attr_text.encode("utf-8"),
            date_time=dt_tuple,
        )

        if "parcels" in requested:
            _add_zip_entry(
                zf,
                arcname="parcels.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "parcel_id",
                        "parcel_code",
                        "name",
                        "area_ha",
                        "perimeter_m",
                        "perimeter_crs_epsg",
                        "centroid_lon",
                        "centroid_lat",
                        "area_method",
                        "status",
                        "notes",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            p.id,
                            p.parcel_code,
                            p.name,
                            p.area_ha,
                            p.perimeter_m,
                            p.perimeter_crs_epsg,
                            p.centroid_lon,
                            p.centroid_lat,
                            p.area_method,
                            p.status,
                            p.notes,
                            "LoamGrid PostGIS Parcel Registry",
                            p.id,
                            "observed",
                            "MEASURED",
                            "postgis-geodesic-v1.0",
                            p.updated_at_utc,
                            p.created_at_utc,
                            f"UTM perimeter EPSG:{p.perimeter_crs_epsg}",
                        ]
                        for p in bundle.parcels
                    ],
                ),
            )
            if bundle.include_farm_features:
                _add_zip_entry(
                    zf,
                    arcname="farm_features.csv",
                    date_time=dt_tuple,
                    data=_write_csv_bytes(
                        [
                            "feature_id",
                            "name",
                            "category",
                            "geometry_type",
                            "geometry_geojson",
                            "notes",
                            "source_name",
                            "source_identifier",
                            "data_kind",
                            "epistemic_badge",
                            "method_version",
                            "observed_at_utc",
                            "retrieved_at_utc",
                            "uncertainty_or_notes",
                        ],
                        [
                            [
                                f.id,
                                f.name,
                                f.category,
                                f.geometry_type,
                                f.geometry_geojson,
                                f.notes,
                                "LoamGrid Farm Features",
                                f.id,
                                "observed",
                                "MEASURED",
                                "postgis-geodesic-v1.0",
                                f.created_at_utc,
                                f.created_at_utc,
                                "Permanent farm infrastructure geometry (EPSG:4326)",
                            ]
                            for f in bundle.farm_features
                        ],
                    ),
                )

        if "seasons" in requested:
            _add_zip_entry(
                zf,
                arcname="seasons.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "season_id",
                        "parcel_id",
                        "parcel_code",
                        "season_year",
                        "crop_name",
                        "variety",
                        "crop_preset_slug",
                        "sowing_date",
                        "expected_harvest_date",
                        "irrigation_method",
                        "status",
                        "notes",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            s.id,
                            s.parcel_id,
                            s.parcel_code,
                            s.season_year,
                            s.crop_name,
                            s.variety,
                            s.crop_preset_slug,
                            s.sowing_date,
                            s.expected_harvest_date,
                            s.irrigation_method,
                            s.status,
                            s.notes,
                            "LoamGrid Crop Season Registry",
                            s.id,
                            "observed",
                            "MEASURED",
                            "fao56-t12-v1.0.0",
                            s.created_at_utc,
                            s.created_at_utc,
                            s.source_citation,
                        ]
                        for s in bundle.seasons
                    ],
                ),
            )

        if "weather_daily" in requested:
            _add_zip_entry(
                zf,
                arcname="weather_daily.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "parcel_id",
                        "parcel_code",
                        "local_date",
                        "timezone_name",
                        "provider",
                        "elevation_m",
                        "temp_c",
                        "tmin_c",
                        "tmax_c",
                        "rh_pct",
                        "rh_min_pct",
                        "rh_max_pct",
                        "precip_mm",
                        "precip_prob_pct",
                        "wind_10m_ms",
                        "wind_2m_ms",
                        "solar_rad_mj_m2",
                        "is_stale_cache",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            w.parcel_id,
                            w.parcel_code,
                            w.local_date,
                            w.timezone_name,
                            w.provider,
                            w.elevation_m,
                            w.temp_c,
                            w.tmin_c,
                            w.tmax_c,
                            w.rh_pct,
                            w.rh_min_pct,
                            w.rh_max_pct,
                            w.precip_mm,
                            w.precip_prob_pct,
                            w.wind_10m_ms,
                            w.wind_2m_ms,
                            w.solar_rad_mj_m2,
                            w.is_stale_cache,
                            w.provider,
                            w.source_identifier,
                            w.data_kind,
                            w.epistemic_badge,
                            "agromet-daily-v1.0",
                            w.observed_at_utc,
                            w.retrieved_at_utc,
                            "Stale cache fallback" if w.is_stale_cache else "Gridded cell at parcel centroid",
                        ]
                        for w in bundle.weather_daily
                    ],
                ),
            )

        if "water_balance" in requested:
            _add_zip_entry(
                zf,
                arcname="water_balance.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "parcel_id",
                        "parcel_code",
                        "season_id",
                        "balance_date",
                        "weather_data_kind",
                        "weather_provider",
                        "et0_mm",
                        "kc",
                        "etc_mm",
                        "crop_stage",
                        "precip_mm",
                        "effective_precip_mm",
                        "irrigation_mm",
                        "daily_balance_mm",
                        "cumulative_deficit_mm",
                        "gdd_daily",
                        "gdd_cumulative",
                        "status",
                        "missing_inputs",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            wb.parcel_id,
                            wb.parcel_code,
                            wb.season_id,
                            wb.balance_date,
                            wb.weather_data_kind,
                            wb.weather_provider,
                            wb.et0_mm,
                            wb.kc,
                            wb.etc_mm,
                            wb.crop_stage,
                            wb.precip_mm,
                            wb.effective_precip_mm,
                            wb.irrigation_mm,
                            wb.daily_balance_mm,
                            wb.cumulative_deficit_mm,
                            wb.gdd_daily,
                            wb.gdd_cumulative,
                            wb.status,
                            wb.missing_inputs,
                            f"FAO-56 Water Balance ({wb.weather_provider})",
                            f"{wb.parcel_id}:{wb.season_id}:{wb.balance_date}",
                            wb.weather_data_kind,
                            (
                                "INSUFFICIENT_INPUTS"
                                if wb.status == "insufficient_inputs"
                                else "ESTIMATED"
                            ),
                            wb.method_version,
                            wb.computed_at_utc,
                            wb.computed_at_utc,
                            "; ".join(wb.assumptions) if wb.assumptions else "FAO-56 single crop coefficient",
                        ]
                        for wb in bundle.water_balance
                    ],
                ),
            )

        if "soil_estimates" in requested:
            _add_zip_entry(
                zf,
                arcname="soil_estimates_modeled.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "parcel_id",
                        "parcel_code",
                        "provider",
                        "provider_version",
                        "spatial_cell_key",
                        "query_lon",
                        "query_lat",
                        "spatial_resolution_m",
                        "property_code",
                        "depth_label",
                        "depth_top_cm",
                        "depth_bottom_cm",
                        "mean_value",
                        "q05_value",
                        "q50_value",
                        "q95_value",
                        "uncertainty_value",
                        "unit",
                        "mapped_unit",
                        "conversion_factor",
                        "status",
                        "is_stale_cache",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            se.parcel_id,
                            se.parcel_code,
                            se.provider,
                            se.provider_version,
                            se.spatial_cell_key,
                            se.query_lon,
                            se.query_lat,
                            se.spatial_resolution_m,
                            se.property_code,
                            se.depth_label,
                            se.depth_top_cm,
                            se.depth_bottom_cm,
                            se.mean_value,
                            se.q05_value,
                            se.q50_value,
                            se.q95_value,
                            se.uncertainty_value,
                            se.unit,
                            se.mapped_unit,
                            se.conversion_factor,
                            se.status,
                            se.is_stale_cache,
                            "ISRIC SoilGrids v2.0",
                            se.source_identifier,
                            "global_model",
                            "ESTIMATED",
                            "soilgrids-v2-parse-v1.0",
                            "2021-01-01T00:00:00Z",
                            se.retrieved_at_utc,
                            "250 m global modeled baseline (Q0.05-Q0.95); not a field lab assay",
                        ]
                        for se in bundle.soil_estimates_modeled
                    ],
                ),
            )

        if "soil_lab" in requested:
            _add_zip_entry(
                zf,
                arcname="soil_lab_measured.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "sample_id",
                        "parcel_id",
                        "parcel_code",
                        "sample_code",
                        "sampled_at",
                        "longitude",
                        "latitude",
                        "depth_top_cm",
                        "depth_bottom_cm",
                        "within_parcel_boundary",
                        "lab_name",
                        "lab_report_id",
                        "analyte_code",
                        "measured_value",
                        "unit",
                        "analytical_method",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            sl.sample_id,
                            sl.parcel_id,
                            sl.parcel_code,
                            sl.sample_code,
                            sl.sampled_at,
                            sl.longitude,
                            sl.latitude,
                            sl.depth_top_cm,
                            sl.depth_bottom_cm,
                            sl.within_parcel_boundary,
                            sl.lab_name,
                            sl.lab_report_id,
                            sl.analyte_code,
                            sl.measured_value,
                            sl.unit,
                            sl.analytical_method or sl.lab_method,
                            sl.lab_name or "Field Soil Laboratory Assay",
                            sl.lab_report_id or sl.sample_code,
                            "lab_measured",
                            "MEASURED",
                            "lab-import-v1.0",
                            f"{sl.sampled_at}T00:00:00Z",
                            sl.created_at_utc,
                            "Physical laboratory assay; never blended with SoilGrids 250 m baseline",
                        ]
                        for sl in bundle.soil_lab_measured
                    ],
                ),
            )

        if "satellite_indices" in requested:
            _add_zip_entry(
                zf,
                arcname="satellite_index_summaries.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "scene_id",
                        "parcel_id",
                        "parcel_code",
                        "stac_item_id",
                        "acquired_at_utc",
                        "scene_status",
                        "scl_mask_version",
                        "valid_pixel_fraction",
                        "cloud_shadow_fraction",
                        "nodata_fraction",
                        "index_code",
                        "native_resolution_m",
                        "resampling_method",
                        "mean_value",
                        "median_value",
                        "std_value",
                        "p10_value",
                        "p90_value",
                        "unavailable_reason",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            sat.scene_id,
                            sat.parcel_id,
                            sat.parcel_code,
                            sat.stac_item_id,
                            sat.acquired_at_utc,
                            sat.scene_status,
                            sat.scl_mask_version,
                            sat.valid_pixel_fraction,
                            sat.cloud_shadow_fraction,
                            sat.nodata_fraction,
                            sat.index_code,
                            sat.native_resolution_m,
                            sat.resampling_method,
                            sat.mean_value,
                            sat.median_value,
                            sat.std_value,
                            sat.p10_value,
                            sat.p90_value,
                            sat.unavailable_reason,
                            "Copernicus Sentinel-2 L2A (Planetary Computer STAC)",
                            sat.stac_item_id,
                            "satellite_derived",
                            sat.epistemic_badge,
                            sat.method_version or sat.scl_mask_version,
                            sat.acquired_at_utc,
                            sat.retrieved_at_utc,
                            (
                                sat.unavailable_reason
                                if sat.scene_status != "ready"
                                else (
                                    f"{sat.native_resolution_m}m native ({sat.resampling_method}); "
                                    f"valid_px={sat.valid_pixel_fraction:.4f}"
                                )
                            ),
                        ]
                        for sat in bundle.satellite_scenes_and_indices
                    ],
                ),
            )

        if "telemetry_observed" in requested:
            _add_zip_entry(
                zf,
                arcname="sensor_readings_observed.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "reading_id",
                        "device_id",
                        "device_code",
                        "device_name",
                        "device_type",
                        "parcel_id",
                        "parcel_code",
                        "metric_code",
                        "value",
                        "unit",
                        "quality_flag",
                        "source_tag",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            r.reading_id,
                            r.device_id,
                            r.device_code,
                            r.device_name,
                            r.device_type,
                            r.parcel_id,
                            r.parcel_code,
                            r.metric_code,
                            r.value,
                            r.unit,
                            r.quality_flag,
                            r.source_tag,
                            f"{r.device_name} ({r.device_code})",
                            r.device_code,
                            "observed",
                            "MEASURED",
                            "telemetry-ingest-v1.0",
                            r.observed_at_utc,
                            r.ingested_at_utc,
                            f"Physical hardware measurement ({r.source_tag})",
                        ]
                        for r in bundle.sensor_readings_observed
                    ],
                ),
            )

        if "telemetry_simulated" in requested and bundle.include_simulated_telemetry:
            _add_zip_entry(
                zf,
                arcname="sensor_readings_simulated.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "reading_id",
                        "device_id",
                        "device_code",
                        "device_name",
                        "device_type",
                        "parcel_id",
                        "parcel_code",
                        "metric_code",
                        "value",
                        "unit",
                        "scenario_name",
                        "quality_flag",
                        "source_tag",
                        "source_name",
                        "source_identifier",
                        "data_kind",
                        "epistemic_badge",
                        "method_version",
                        "observed_at_utc",
                        "retrieved_at_utc",
                        "uncertainty_or_notes",
                    ],
                    [
                        [
                            r.reading_id,
                            r.device_id,
                            r.device_code,
                            r.device_name,
                            r.device_type,
                            r.parcel_id,
                            r.parcel_code,
                            r.metric_code,
                            r.value,
                            r.unit,
                            r.scenario_name,
                            r.quality_flag,
                            r.source_tag,
                            f"LoamGrid Virtual Simulator ({r.device_code})",
                            r.device_code,
                            "simulated",
                            "SYNTHETIC",
                            "virtual-sensor-sim-v1.0",
                            r.observed_at_utc,
                            r.ingested_at_utc,
                            "SYNTHETIC virtual sensor stream; do not use for operational decisions",
                        ]
                        for r in bundle.sensor_readings_simulated
                    ],
                ),
            )

        if "field_events" in requested:
            _add_zip_entry(
                zf,
                arcname="field_events.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "event_id",
                        "parcel_id",
                        "client_event_id",
                        "version",
                        "category",
                        "severity",
                        "title",
                        "notes",
                        "longitude",
                        "latitude",
                        "within_parcel_boundary",
                        "gps_accuracy_m",
                        "location_source",
                        "observed_at_utc",
                        "ready_attachment_count",
                        "ready_attachment_sha256s",
                    ],
                    [
                        [
                            ev.event_id,
                            ev.parcel_id,
                            ev.client_event_id,
                            ev.version,
                            ev.category,
                            ev.severity,
                            ev.title,
                            ev.notes,
                            ev.longitude,
                            ev.latitude,
                            ev.within_parcel_boundary,
                            ev.gps_accuracy_m,
                            ev.location_source,
                            ev.observed_at_utc,
                            ev.ready_attachment_count,
                            ev.ready_attachment_sha256s,
                        ]
                        for ev in bundle.field_events
                    ],
                ),
            )

        if "application_logs" in requested:
            _add_zip_entry(
                zf,
                arcname="application_logs.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "application_id",
                        "parcel_id",
                        "season_id",
                        "operation_type",
                        "input_name",
                        "batch_code",
                        "applied_at_utc",
                        "applied_local_date",
                        "quantity_total",
                        "unit",
                        "area_treated_ha",
                        "rate_per_ha",
                        "irrigation_mm",
                        "earliest_safe_harvest_date",
                        "earliest_reentry_at_utc",
                        "notes",
                    ],
                    [
                        [
                            a.application_id,
                            a.parcel_id,
                            a.season_id,
                            a.operation_type,
                            a.input_name,
                            a.batch_code,
                            a.applied_at_utc,
                            a.applied_local_date,
                            a.quantity_total,
                            a.unit,
                            a.area_treated_ha,
                            a.rate_per_ha,
                            a.irrigation_mm,
                            a.earliest_safe_harvest_date,
                            a.earliest_reentry_at_utc,
                            a.notes,
                        ]
                        for a in bundle.application_logs
                    ],
                ),
            )

        if "cost_entries" in requested:
            _add_zip_entry(
                zf,
                arcname="cost_entries.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "cost_id",
                        "parcel_id",
                        "season_id",
                        "application_log_id",
                        "category",
                        "description",
                        "incurred_on",
                        "amount",
                        "currency_code",
                        "auto_generated",
                        "notes",
                    ],
                    [
                        [
                            c.cost_id,
                            c.parcel_id,
                            c.season_id,
                            c.application_log_id,
                            c.category,
                            c.description,
                            c.incurred_on,
                            c.amount,
                            c.currency_code,
                            c.auto_generated,
                            c.notes,
                        ]
                        for c in bundle.cost_entries
                    ],
                ),
            )

        if "harvest_records" in requested:
            _add_zip_entry(
                zf,
                arcname="harvest_records.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "harvest_id",
                        "parcel_id",
                        "season_id",
                        "harvested_at",
                        "crop_name",
                        "harvested_area_ha",
                        "gross_quantity_kg",
                        "moisture_pct",
                        "standard_moisture_pct",
                        "dry_quantity_kg",
                        "yield_t_ha",
                        "sale_price_per_kg",
                        "gross_revenue",
                        "currency_code",
                        "phi_warning_flag",
                        "notes",
                    ],
                    [
                        [
                            h.harvest_id,
                            h.parcel_id,
                            h.season_id,
                            h.harvested_at,
                            h.crop_name,
                            h.harvested_area_ha,
                            h.gross_quantity_kg,
                            h.moisture_pct,
                            h.standard_moisture_pct,
                            h.dry_quantity_kg,
                            h.yield_t_ha,
                            h.sale_price_per_kg,
                            h.gross_revenue,
                            h.currency_code,
                            h.phi_warning_flag,
                            h.notes,
                        ]
                        for h in bundle.harvest_records
                    ],
                ),
            )

        if "advisories" in requested:
            _add_zip_entry(
                zf,
                arcname="advisories.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "advisory_id",
                        "parcel_id",
                        "rule_code",
                        "severity",
                        "status",
                        "epistemic_badge",
                        "data_kind",
                        "title",
                        "method_version",
                        "first_detected_at_utc",
                        "last_evaluated_at_utc",
                        "resolved_at_utc",
                        "thresholds_json",
                        "evidence_json",
                        "advisory_boundary_note",
                    ],
                    [
                        [
                            adv.advisory_id,
                            adv.parcel_id,
                            adv.rule_code,
                            adv.severity,
                            adv.status,
                            adv.epistemic_badge,
                            adv.data_kind,
                            adv.title,
                            adv.method_version,
                            adv.first_detected_at_utc,
                            adv.last_evaluated_at_utc,
                            adv.resolved_at_utc,
                            adv.thresholds_json,
                            adv.evidence_json,
                            adv.advisory_boundary_note,
                        ]
                        for adv in bundle.advisories
                    ],
                ),
            )

        if "parcel_calibrations" in requested:
            _add_zip_entry(
                zf,
                arcname="parcel_calibrations.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "calibration_id",
                        "parcel_id",
                        "season_id",
                        "calibration_source",
                        "taw_mm",
                        "root_depth_m",
                        "kc_ini_override",
                        "kc_mid_override",
                        "kc_end_override",
                        "soil_sample_id",
                        "is_active",
                        "rationale",
                        "created_at_utc",
                    ],
                    [
                        [
                            cal.calibration_id,
                            cal.parcel_id,
                            cal.season_id,
                            cal.calibration_source,
                            cal.taw_mm,
                            cal.root_depth_m,
                            cal.kc_ini_override,
                            cal.kc_mid_override,
                            cal.kc_end_override,
                            cal.soil_sample_id,
                            cal.is_active,
                            cal.rationale,
                            cal.created_at_utc,
                        ]
                        for cal in bundle.parcel_calibrations
                    ],
                ),
            )

        if "season_rollups" in requested:
            _add_zip_entry(
                zf,
                arcname="season_rollups.csv",
                date_time=dt_tuple,
                data=_write_csv_bytes(
                    [
                        "rollup_id",
                        "parcel_id",
                        "parcel_code",
                        "parcel_name",
                        "season_id",
                        "season_year",
                        "crop_name",
                        "crop_slug",
                        "crop_family",
                        "sowing_date",
                        "harvest_date",
                        "parcel_area_ha",
                        "harvest_count",
                        "total_harvest_kg",
                        "yield_t_ha",
                        "water_balance_status",
                        "water_balance_days_computed",
                        "total_precip_mm",
                        "effective_precip_mm",
                        "irrigation_mm",
                        "total_et0_mm",
                        "total_etc_mm",
                        "peak_deficit_mm",
                        "total_gdd",
                        "water_use_efficiency_kg_m3",
                        "calibration_status",
                        "calibration_source",
                        "taw_mm_used",
                        "ready_scene_count",
                        "cloudy_scene_count",
                        "peak_ndvi",
                        "peak_ndvi_date",
                        "mean_ndvi",
                        "integrated_ndvi",
                        "peak_ndmi",
                        "mean_ndmi",
                        "spectral_20m_disclosed",
                        "applied_n_kg_ha",
                        "applied_p2o5_kg_ha",
                        "applied_k2o_kg_ha",
                        "application_count",
                        "scouting_event_count",
                        "economics_by_currency_json",
                        "assumptions",
                        "method_version",
                        "computed_at_utc",
                    ],
                    [
                        [
                            r.rollup_id,
                            r.parcel_id,
                            r.parcel_code,
                            r.parcel_name,
                            r.season_id,
                            r.season_year,
                            r.crop_name,
                            r.crop_slug,
                            r.crop_family,
                            r.sowing_date,
                            r.harvest_date,
                            r.parcel_area_ha,
                            r.harvest_count,
                            r.total_harvest_kg,
                            r.yield_t_ha,
                            r.water_balance_status,
                            r.water_balance_days_computed,
                            r.total_precip_mm,
                            r.effective_precip_mm,
                            r.irrigation_mm,
                            r.total_et0_mm,
                            r.total_etc_mm,
                            r.peak_deficit_mm,
                            r.total_gdd,
                            r.water_use_efficiency_kg_m3,
                            r.calibration_status,
                            r.calibration_source,
                            r.taw_mm_used,
                            r.ready_scene_count,
                            r.cloudy_scene_count,
                            r.peak_ndvi,
                            r.peak_ndvi_date,
                            r.mean_ndvi,
                            r.integrated_ndvi,
                            r.peak_ndmi,
                            r.mean_ndmi,
                            r.spectral_20m_disclosed,
                            r.applied_n_kg_ha,
                            r.applied_p2o5_kg_ha,
                            r.applied_k2o_kg_ha,
                            r.application_count,
                            r.scouting_event_count,
                            json.dumps(r.economics_by_currency, sort_keys=True, ensure_ascii=False),
                            list(r.assumptions),
                            r.method_version,
                            r.computed_at_utc,
                        ]
                        for r in bundle.season_rollups
                    ],
                ),
            )

    return out.getvalue()
