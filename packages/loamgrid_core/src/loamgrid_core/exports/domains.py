# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass

from loamgrid_core.provenance import DataKind, EpistemicBadge


@dataclass(frozen=True, slots=True)
class ExportDomainDescriptor:
    """Declarative metadata for an exportable Release 1+ research domain."""

    key: str
    label: str
    data_kind: DataKind
    epistemic_badge: EpistemicBadge
    method_versions: tuple[str, ...]
    units: dict[str, str]
    csv_filename: str
    json_key: str
    requires_opt_in: bool = False
    default_included: bool = True
    uncertainty_notes: str = ""
    resampling_notes: str | None = None


EXPORT_DOMAIN_REGISTRY: dict[str, ExportDomainDescriptor] = {
    "parcels": ExportDomainDescriptor(
        key="parcels",
        label="Parcels & Geometry",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("postgis-geodesic-v1.0",),
        units={"area_ha": "ha", "perimeter_m": "m", "crs": "EPSG:4326"},
        csv_filename="parcels.csv",
        json_key="parcels",
        uncertainty_notes="Geodesic area computed on WGS84 spheroid; perimeter projected to centroid UTM zone.",
        resampling_notes=None,
    ),
    "seasons": ExportDomainDescriptor(
        key="seasons",
        label="Crop Seasons & Presets",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("fao56-t12-v1.0.0",),
        units={"base_temp_c": "degC", "upper_temp_c": "degC"},
        csv_filename="seasons.csv",
        json_key="seasons",
        uncertainty_notes=(
            "Crop stage Kc and thermal bounds follow FAO-56 Table 12 "
            "uncalibrated baselines unless customized."
        ),
        resampling_notes=None,
    ),
    "weather_daily": ExportDomainDescriptor(
        key="weather_daily",
        label="Daily Agro-Weather",
        data_kind=DataKind.REANALYSIS,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        method_versions=("open-meteo-daily-v1.0", "nasa-power-daily-v1.0"),
        units={
            "temp_c": "degC",
            "tmin_c": "degC",
            "tmax_c": "degC",
            "rh_pct": "%",
            "precip_mm": "mm/day",
            "wind_10m_ms": "m/s",
            "wind_2m_ms": "m/s",
            "solar_rad_mj_m2": "MJ/m2/day",
            "elevation_m": "m",
        },
        csv_filename="weather_daily.csv",
        json_key="weather_daily",
        uncertainty_notes=(
            "Canonical daily series selects observed > reanalysis > forecast "
            "per local_date without blending."
        ),
        resampling_notes="Gridded NWP/reanalysis cell (~11 km Open-Meteo / ~50 km NASA POWER) at parcel centroid.",
    ),
    "water_balance": ExportDomainDescriptor(
        key="water_balance",
        label="FAO-56 Water Balance & GDD",
        data_kind=DataKind.REANALYSIS,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        method_versions=("fao56-pm-v1.0", "fao56-water-balance-v1.0", "gdd-capped-v1.0"),
        units={
            "et0_mm": "mm/day",
            "etc_mm": "mm/day",
            "precip_mm": "mm/day",
            "effective_precip_mm": "mm/day",
            "irrigation_mm": "mm/day",
            "cumulative_deficit_mm": "mm",
            "gdd_daily": "degC-day",
            "gdd_cumulative": "degC-day",
        },
        csv_filename="water_balance.csv",
        json_key="water_balance",
        uncertainty_notes=(
            "Missing sowing_date, crop_preset, or weather inputs emit "
            "insufficient_inputs with null values (never 0.0)."
        ),
        resampling_notes="Derived at parcel scale from centroid daily meteorological inputs.",
    ),
    "soil_estimates": ExportDomainDescriptor(
        key="soil_estimates",
        label="ISRIC SoilGrids 250m Baseline",
        data_kind=DataKind.GLOBAL_MODEL,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        method_versions=("soilgrids-v2-parse-v1.0",),
        units={"depth_cm": "cm", "spatial_resolution_m": "m"},
        csv_filename="soil_estimates_modeled.csv",
        json_key="soil_estimates_modeled",
        uncertainty_notes=(
            "250 m static global model with Q0.05/Q0.50/Q0.95 quantiles; "
            "never blended with physical lab assays."
        ),
        resampling_notes="250 m native global prediction grid queried at parcel centroid.",
    ),
    "soil_lab": ExportDomainDescriptor(
        key="soil_lab",
        label="Verified Laboratory Soil Assays",
        data_kind=DataKind.LAB_MEASURED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("lab-import-v1.0",),
        units={"depth_cm": "cm"},
        csv_filename="soil_lab_measured.csv",
        json_key="soil_lab_measured",
        uncertainty_notes=(
            "Physical field core samples and laboratory certificates; "
            "strictly separated from global_model baselines."
        ),
        resampling_notes=None,
    ),
    "satellite_indices": ExportDomainDescriptor(
        key="satellite_indices",
        label="Sentinel-2 Spectral Index Summaries",
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        method_versions=(
            "scl-mask-v1.0",
            "ndvi-scl-v1.0.0",
            "ndmi-scl-v1.0.0",
            "evi-scl-v1.0.0",
            "ndre-scl-v1.0.0",
        ),
        units={"native_resolution_m": "m", "valid_pixel_fraction": "fraction"},
        csv_filename="satellite_index_summaries.csv",
        json_key="satellite_scenes_and_indices",
        uncertainty_notes=(
            "SCL cloud-masked scenes below valid_pixel_fraction cutoff "
            "remain UNAVAILABLE with blank/null statistics."
        ),
        resampling_notes=(
            "NDVI/EVI use 10 m native bands; NDMI (B11 SWIR) and NDRE (B05 red-edge) "
            "are 20 m native bilinearly resampled to 10 m."
        ),
    ),
    "telemetry_observed": ExportDomainDescriptor(
        key="telemetry_observed",
        label="Observed Hardware Telemetry",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("telemetry-ingest-v1.0",),
        units={
            "soil_moisture_pct": "%",
            "soil_temp_c": "degC",
            "soil_ec_ds_m": "dS/m",
            "rainfall_mm": "mm",
            "air_temp_c": "degC",
            "air_rh_pct": "%",
            "battery_pct": "%",
        },
        csv_filename="sensor_readings_observed.csv",
        json_key="sensor_readings_observed",
        uncertainty_notes="Physical hardware and manual sensor observations only (is_virtual=false).",
        resampling_notes=None,
    ),
    "telemetry_simulated": ExportDomainDescriptor(
        key="telemetry_simulated",
        label="Virtual Simulator Telemetry (SYNTHETIC)",
        data_kind=DataKind.SIMULATED,
        epistemic_badge=EpistemicBadge.SYNTHETIC,
        method_versions=("virtual-sensor-sim-v1.0",),
        units={
            "soil_moisture_pct": "%",
            "soil_temp_c": "degC",
            "soil_ec_ds_m": "dS/m",
            "rainfall_mm": "mm",
            "air_temp_c": "degC",
            "air_rh_pct": "%",
            "battery_pct": "%",
        },
        csv_filename="sensor_readings_simulated.csv",
        json_key="sensor_readings_simulated",
        requires_opt_in=True,
        default_included=False,
        uncertainty_notes=(
            "SYNTHETIC deterministic virtual node stream; "
            "strictly opt-in and isolated from observed telemetry."
        ),
        resampling_notes=None,
    ),
    "field_events": ExportDomainDescriptor(
        key="field_events",
        label="Field Scouting Observations",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("field-scouting-v1.0",),
        units={"gps_accuracy_m": "m", "crs": "EPSG:4326"},
        csv_filename="field_events.csv",
        json_key="field_events",
        uncertainty_notes=(
            "Operator-logged field scouting entries with GPS horizontal accuracy and EXIF-verified "
            "ready attachment SHA-256 digests (staging keys and private URLs excluded)."
        ),
        resampling_notes=None,
    ),
    "application_logs": ExportDomainDescriptor(
        key="application_logs",
        label="Application & Irrigation Logs",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("farm-operations-v1.0",),
        units={"area_treated_ha": "ha", "irrigation_mm": "mm"},
        csv_filename="application_logs.csv",
        json_key="application_logs",
        uncertainty_notes=(
            "Operator-recorded fertilization, spraying, irrigation, and tillage applications "
            "with informational PHI/REI label safety snapshots."
        ),
        resampling_notes=None,
    ),
    "cost_entries": ExportDomainDescriptor(
        key="cost_entries",
        label="Direct Operational Costs",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("farm-economics-v1.0",),
        units={"amount": "currency_code"},
        csv_filename="cost_entries.csv",
        json_key="cost_entries",
        uncertainty_notes=(
            "Exact Decimal cost ledger entries isolated by currency_code without cross-currency blending."
        ),
        resampling_notes=None,
    ),
    "harvest_records": ExportDomainDescriptor(
        key="harvest_records",
        label="Harvest & Yield Records",
        data_kind=DataKind.OBSERVED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("farm-economics-v1.0",),
        units={"harvested_area_ha": "ha", "gross_quantity_kg": "kg", "yield_t_ha": "t/ha"},
        csv_filename="harvest_records.csv",
        json_key="harvest_records",
        uncertainty_notes=(
            "Harvested mass, optional moisture-adjusted dry weight, and optional revenue per currency_code."
        ),
        resampling_notes=None,
    ),
    "advisories": ExportDomainDescriptor(
        key="advisories",
        label="Inspection Advisories (Rule-Based)",
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.PROVISIONAL,
        method_versions=("advisory-rules-v1.0",),
        units={"native_resolution_m": "m"},
        csv_filename="advisories.csv",
        json_key="advisories",
        uncertainty_notes=(
            "Deterministic rule-based inspection alerts excluding simulated telemetry and cloudy scenes."
        ),
        resampling_notes="Preserves underlying rule spatial resolution (10 m NDVI / 20 m SWIR NDMI).",
    ),
    "parcel_calibrations": ExportDomainDescriptor(
        key="parcel_calibrations",
        label="Parcel FAO-56 Calibrations",
        data_kind=DataKind.LAB_MEASURED,
        epistemic_badge=EpistemicBadge.MEASURED,
        method_versions=("calibration-override-v1.0",),
        units={"taw_mm": "mm", "root_depth_m": "m"},
        csv_filename="parcel_calibrations.csv",
        json_key="parcel_calibrations",
        uncertainty_notes=(
            "Local parcel or season TAW and Kc calibration overrides with evidence rationale."
        ),
        resampling_notes=None,
    ),
    "season_rollups": ExportDomainDescriptor(
        key="season_rollups",
        label="Multi-Season Rollups & WUE",
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        method_versions=("multi-season-analytics-v1.0",),
        units={
            "yield_t_ha": "t/ha",
            "water_use_efficiency_kg_m3": "kg/m3",
            "irrigation_mm": "mm",
            "effective_precip_mm": "mm",
            "taw_mm_used": "mm",
            "applied_n_kg_ha": "kg/ha",
        },
        csv_filename="season_rollups.csv",
        json_key="season_rollups",
        uncertainty_notes=(
            "Materialized multi-season yield, FAO crop water productivity, trapezoidal integrated NDVI, "
            "calibration markers, and currency-isolated economics; missing inputs remain null/blank."
        ),
        resampling_notes="Discloses 20 m native Sentinel-2 SWIR/red-edge resolution when NDMI/NDRE are summarized.",
    ),
}

ALL_EXPORT_DOMAINS: tuple[str, ...] = tuple(EXPORT_DOMAIN_REGISTRY.keys())
DEFAULT_EXPORT_DOMAINS: tuple[str, ...] = tuple(
    key for key, desc in EXPORT_DOMAIN_REGISTRY.items() if desc.default_included
)
