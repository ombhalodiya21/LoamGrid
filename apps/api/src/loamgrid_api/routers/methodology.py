# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request

from loamgrid_api.deps import get_app_settings
from loamgrid_api.schemas.methodology import (
    DatasetAttribution,
    MethodologyFormula,
    MethodologyResponse,
)
from loamgrid_core.config import Settings
from loamgrid_core.provenance import DataKind, ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["methodology"])

STARTER_FORMULAS: tuple[MethodologyFormula, ...] = (
    MethodologyFormula(
        id="ndvi",
        name="Normalized Difference Vegetation Index (NDVI)",
        category="remote_sensing",
        formula="(B08 - B04) / (B08 + B04)",
        method_version="ndvi-scl-v1.0.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=10.0,
        resampling_note="Native 10 m NIR (B08) and Red (B04) Sentinel-2 L2A bands; no spatial upsampling required.",
        assumptions=[
            "SCL classes 0, 1, 3, 8, 9, 10, 11 excluded prior to parcel aggregation (scl-mask-v1.0).",
            "Scenes below valid_pixel_fraction threshold (0.50) are marked UNAVAILABLE without interpolation.",
        ],
        limitations=[
            "Saturates in dense high-LAI canopies and reflects chlorophyll/structure, not direct soil fertility.",
        ],
    ),
    MethodologyFormula(
        id="ndmi",
        name="Normalized Difference Moisture Index (NDMI)",
        category="remote_sensing",
        formula="(B08 - B11) / (B08 + B11)",
        method_version="ndmi-scl-v1.0.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "SWIR band B11 has 20 m native spatial resolution resampled bilinearly to the 10 m B08 grid; "
            "resampling does not create 10 m spatial detail."
        ),
        assumptions=[
            "Default Sentinel-2 canopy water index; never labeled as NDWI.",
            "SCL cloud, cirrus, shadow, and snow masking applied before zonal statistics.",
        ],
        limitations=[
            "Indicates relative canopy water content, not direct soil moisture or leaf water potential.",
        ],
    ),
    MethodologyFormula(
        id="ndwi",
        name="Normalized Difference Water Index (NDWI, Open Water)",
        category="remote_sensing",
        formula="(B03 - B08) / (B03 + B08)",
        method_version="ndwi-scl-v1.0.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=10.0,
        resampling_note="Native 10 m Green (B03) and NIR (B08) bands.",
        assumptions=[
            "Reserved strictly for open water body detection (ponds, flooded basins, canals).",
        ],
        limitations=[
            "Must not be substituted for canopy moisture index NDMI.",
        ],
    ),
    MethodologyFormula(
        id="evi",
        name="Enhanced Vegetation Index (EVI)",
        category="remote_sensing",
        formula="2.5 * (B08 - B04) / (B08 + 6 * B04 - 7.5 * B02 + 1)",
        method_version="evi-scl-v1.0.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=10.0,
        resampling_note=(
            "Computed on 10 m L2A surface reflectance bands (B02, B04, B08); "
            "red-edge companions remain 20 m native."
        ),
        assumptions=[
            (
                "Surface reflectance scaled via STAC raster:bands or PB 04.00+ "
                "(-1000 DN offset / 10000) and clipped to [0, 1]."
            ),
        ],
        limitations=[
            "Sensitive to surface reflectance scaling and residual cloud haze not flagged by SCL.",
        ],
    ),
    MethodologyFormula(
        id="ndre",
        name="Normalized Difference Red-Edge Index (NDRE)",
        category="remote_sensing",
        formula="(B08 - B05) / (B08 + B05)",
        method_version="ndre-scl-v1.0.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "Red-edge band B05 has 20 m native spatial resolution resampled bilinearly to 10 m B08; "
            "resampling does not create 10 m spatial detail."
        ),
        assumptions=[
            "Discloses 20 m native red-edge resolution alongside every zonal summary and raster legend.",
        ],
        limitations=[
            "Small narrow parcels (< 20 m width) experience mixed-pixel boundary effects.",
        ],
    ),
    MethodologyFormula(
        id="scl_cloud_mask",
        name="Sentinel-2 Scene Classification Layer (SCL) Cloud Mask",
        category="remote_sensing",
        formula="valid_pixel_fraction = count(SCL not in {0, 1, 3, 8, 9, 10, 11}) / total_parcel_pixels",
        method_version="scl-mask-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note="20 m SCL class codes resampled strictly with nearest-neighbor (never bilinear).",
        assumptions=[
            (
                "Excludes No Data (0), Saturated/Defective (1), Cloud Shadows (3), "
                "Cloud Medium/High (8, 9), Thin Cirrus (10), and Snow/Ice (11)."
            ),
            "Scenes below 0.50 valid_pixel_fraction gate to UNAVAILABLE with zero raster uploads.",
        ],
        limitations=[
            "Sub-pixel haze or unflagged thin cloud edges in L2A SCL may occasionally pass.",
        ],
    ),
    MethodologyFormula(
        id="spectral_change_screening",
        name="Consecutive-Pass Spectral Change Screening",
        category="remote_sensing",
        formula="Delta = mean(t_curr) - mean(t_prev); NDMI <= -0.08, NDVI <= -0.10, NDRE <= -0.08 within 45 days",
        method_version="spectral-change-screen-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note="Evaluated strictly across consecutive SCL-ready passes; cloud-blocked scenes are skipped.",
        assumptions=[
            "Uncalibrated screening rules tagged PROVISIONAL with both pass STAC IDs and valid_pixel_fraction.",
        ],
        limitations=[
            (
                "Signals a field worth inspecting (irrigation, harvest, pests); "
                "never a diagnostic or treatment prescription."
            ),
        ],
    ),
    MethodologyFormula(
        id="fao56_pm",
        name="FAO-56 Penman-Monteith Reference ET0",
        category="agronomy_water",
        formula="ET0 = (0.408*Delta*(Rn - G) + gamma*(900/(T+273))*u2*(es - ea)) / (Delta + gamma*(1 + 0.34*u2))",
        method_version="fao56-pm-v1.0",
        data_kind=DataKind.REANALYSIS,
        native_resolution_m=None,
        resampling_note="Meteorological inputs aligned to parcel centroid grid cell.",
        assumptions=[
            "Daily soil heat flux density G assumed 0 MJ/m2/day (FAO-56 Eq. 42).",
            "10 m wind speed adjusted to 2 m via FAO-56 Eq. 47.",
        ],
        limitations=[
            "Gridded weather cells (~11 km Open-Meteo / ~50 km NASA POWER) may differ from local field gauges.",
        ],
    ),
    MethodologyFormula(
        id="fao56_water_balance",
        name="FAO-56 Penman-Monteith Water Balance",
        category="agronomy_water",
        formula="ETc = Kc * ET0; Dr,i = Dr,i-1 - (P_eff + I) + ETc",
        method_version="fao56-water-balance-v1.0",
        data_kind=DataKind.REANALYSIS,
        native_resolution_m=None,
        resampling_note="Meteorological inputs aligned to parcel centroid grid cell.",
        assumptions=[
            "Requires explicit sowing_date and crop_preset Kc stage curve; uncalibrated default TAW = 100 mm.",
            "Missing mandatory inputs trigger INSUFFICIENT_INPUTS without silent zero substitution.",
        ],
        limitations=[
            "Single crop coefficient balance is an agronomic model estimate, not a soil-probe measurement.",
        ],
    ),
    MethodologyFormula(
        id="parcel_calibration_override",
        name="Local Parcel TAW & Kc Calibration Override",
        category="agronomy_water",
        formula="TAW_eff = season_cal.taw_mm ?? parcel_cal.taw_mm ?? 100.0 mm; Kc_eff = override ?? FAO56_T12",
        method_version="calibration-override-v1.0",
        data_kind=DataKind.LAB_MEASURED,
        native_resolution_m=None,
        resampling_note=None,
        assumptions=[
            (
                "Season-scoped active calibration takes precedence over parcel-wide calibration "
                "(taw_mm in [20, 350] mm; Kc in [0.15, 1.60])."
            ),
            (
                "Active calibration overrides persist automatically across scheduled and manual "
                "Open-Meteo / NASA POWER weather syncs."
            ),
            "Archiving an active calibration immediately reverts water balance to fallback or 100 mm default.",
        ],
        limitations=[
            "Local TAW and Kc overrides refine model boundaries; outputs remain modeled water-balance estimates.",
        ],
    ),
    MethodologyFormula(
        id="gdd",
        name="Growing Degree Days (GDD)",
        category="agronomy_phenology",
        formula="GDD_daily = max(0, ((min(Tmax, Tupper) + max(Tmin, Tbase)) / 2) - Tbase)",
        method_version="gdd-capped-v1.0",
        data_kind=DataKind.REANALYSIS,
        native_resolution_m=None,
        resampling_note=None,
        assumptions=[
            "Requires crop-specific Tbase, Tupper cap, and sowing_date.",
            "Missing daily temperature records are counted in missing_days without zero-fill.",
        ],
        limitations=[
            "Thermal time alone does not capture photoperiod, drought stress, or cultivar microclimate effects.",
        ],
    ),
    MethodologyFormula(
        id="spray_windows",
        name="Hourly Spray & Workability Classifier (Stull Wet-Bulb Delta-T)",
        category="agronomy_operations",
        formula="Delta-T = T - Tw(T, RH); Go: wind <= 15 km/h, gusts <= 22 km/h, 2 <= Delta-T <= 8 C",
        method_version="spray-delta-t-v1.0",
        data_kind=DataKind.FORECAST,
        native_resolution_m=11000.0,
        resampling_note="Hourly Open-Meteo NWP forecast cell at parcel centroid.",
        assumptions=[
            "Wet-bulb temperature approximated via Stull (2011) empirical arctangent equation.",
            (
                "Avoid thresholds: wind > 22 km/h, gusts > 28 km/h, precip >= 0.2 mm or "
                "prob > 35%, Delta-T < 1 C or > 10 C."
            ),
        ],
        limitations=[
            "Verify microclimate wind gusts, thermal inversions, and chemical label constraints on-site.",
        ],
    ),
    MethodologyFormula(
        id="disease_screening",
        name="Regional Weather-Favorability Disease Screening (PROVISIONAL)",
        category="agronomy_scouting",
        formula="Foliar humidity hours (RH >= 85%, 15-28 C) & 48h rain-splash (>= 10 mm, 12-26 C)",
        method_version="disease-screen-v1.0",
        data_kind=DataKind.FORECAST,
        native_resolution_m=11000.0,
        resampling_note="Hourly Open-Meteo 72h weather window at parcel centroid.",
        assumptions=[
            "Uncalibrated regional weather screening rule always tagged PROVISIONAL.",
        ],
        limitations=[
            "Indicates weather conditions worth scouting only; never a validated disease forecast or diagnosis.",
        ],
    ),
    MethodologyFormula(
        id="soilgrids_baseline",
        name="ISRIC SoilGrids v2.0 250 m Modeled Soil Baseline",
        category="soil_baseline",
        formula="Conventional value = mapped_value / d_factor across 6 depths (0-5 to 100-200 cm)",
        method_version="soilgrids-v2-parse-v1.0",
        data_kind=DataKind.GLOBAL_MODEL,
        native_resolution_m=250.0,
        resampling_note="250 m global prediction grid; stored strictly separate from physical lab_measured assays.",
        assumptions=[
            "Includes Q0.05, Q0.50, and Q0.95 uncertainty quantiles across 8 properties.",
            "Outbound ISRIC SoilGrids requests rate-limited to <= 5 calls/min with 90-day spatial cell cache.",
            "Never averaged or blended with soil_samples / soil_lab_results.",
            "Does not measure or infer live soil moisture.",
        ],
        limitations=[
            "Static 250 m global model; does not reflect recent management, compost, or current soil moisture.",
        ],
    ),
    MethodologyFormula(
        id="soil_lab_csv_import",
        name="Laboratory Soil Assay CSV Import & Proximity Verification",
        category="soil_measured",
        formula="ST_DWithin(parcel.boundary::geography, sample.location::geography, 50.0 m); strict SI analyte bounds",
        method_version="soil-lab-csv-v1.0",
        data_kind=DataKind.LAB_MEASURED,
        native_resolution_m=None,
        resampling_note="Point composite laboratory assays stored strictly separate from SoilGrids 250 m predictions.",
        assumptions=[
            "Rejects spreadsheet formula triggers (=, +, -, @, tab, CR) and supports dry_run validation before commit.",
            "Supports atomic all-or-nothing or partial row-level error reporting.",
        ],
        limitations=[
            "Composite core assays represent the sampled depth interval and collection date only.",
        ],
    ),
    MethodologyFormula(
        id="partial_nutrient_balance",
        name="Partial Crop-Removal Macronutrient Balance (N, P2O5, K2O)",
        category="soil_agronomy",
        formula="Crop_Removal = target_yield_t_ha * coeff; Net_Balance = applied_kg_ha - Crop_Removal",
        method_version="partial-nutrient-balance-v1.0",
        data_kind=DataKind.GLOBAL_MODEL,
        native_resolution_m=None,
        resampling_note=None,
        assumptions=[
            "Uses IPNI Nutrient Removal Calculator & FAO Fertilizer and Plant Nutrition Bulletin 16 baselines.",
            "Missing yield, crop preset, or applied rates emit INSUFFICIENT_INPUTS or null without zeros.",
            "Legumes (soybean, groundnut) include biological N2 fixation disclosure.",
        ],
        limitations=[
            "Does not model leaching, volatilization, biological N fixation, or mineralization.",
        ],
    ),
    MethodologyFormula(
        id="telemetry_ingest",
        name="IoT Telemetry Bounds, SI Unit & PostGIS Proximity Validation",
        category="telemetry_iot",
        formula="ST_DWithin(parcel.boundary::geography, device.location::geography, 50.0 m); bounds + UTC skew <= 5m",
        method_version="telemetry-ingest-v1.0",
        data_kind=DataKind.OBSERVED,
        native_resolution_m=None,
        resampling_note="Point sensor measurements stored in canonical SI units without spatial interpolation.",
        assumptions=[
            "Enforces physical scalar bounds across 7 metric channels and canonical SI units.",
            "Device credentials stored strictly as SHA-256 hashes; observed and simulated streams never mix.",
            "Idempotent ingestion keyed by (device_id, data_kind, metric_code, observed_at).",
        ],
        limitations=[
            "Point sensor measurements reflect local probe installation and require periodic field calibration.",
        ],
    ),
    MethodologyFormula(
        id="virtual_sensor_simulator",
        name="Deterministic Virtual Sensor Scenario Simulator (SYNTHETIC)",
        category="telemetry_simulator",
        formula="Deterministic physical profiles (drought decay, Gaussian rain infiltration, controlled irrigation)",
        method_version="virtual-sensor-sim-v1.0",
        data_kind=DataKind.SIMULATED,
        native_resolution_m=None,
        resampling_note="Pure stdlib math synthetic series tagged strictly data_kind='simulated' (SYNTHETIC).",
        assumptions=[
            "Generated deterministically on virtual_node (is_virtual=true) devices for testing and demonstration.",
            "Never blended with observed hardware telemetry or presented as physical field measurements.",
        ],
        limitations=[
            "SYNTHETIC demonstration data only; never use simulated profiles for irrigation or operational decisions.",
        ],
    ),
    MethodologyFormula(
        id="research_export",
        name="Provenance-Complete Research Export Bundle & CSV Safety",
        category="research_exports",
        formula=(
            "SHA-256(artifact); EPSG:4326 + SI units; "
            "formula-prefix neutralization ('=, '+, '@, '\\t, '\\r, non-numeric '-)"
        ),
        method_version="research-export-v1.0",
        data_kind=DataKind.OBSERVED,
        native_resolution_m=None,
        resampling_note=(
            "Preserves per-domain native spatial resolution (10 m NDVI/EVI, 20 m NDMI/NDRE, 250 m SoilGrids) "
            "and resampling disclosures inside provenance_manifest.json."
        ),
        assumptions=[
            "Strictly separates SoilGrids global_model (ESTIMATED) from physical soil_lab assays (MEASURED).",
            (
                "Strictly isolates virtual simulator telemetry (SYNTHETIC) "
                "behind explicit include_simulated_telemetry=true opt-in."
            ),
            (
                "Preserves null/blank values for unavailable_cloudy satellite passes "
                "and insufficient_inputs water balance rows."
            ),
        ],
        limitations=[
            "Export bundles snapshot persisted records at generation time and expire after EXPORT_RETENTION_DAYS.",
        ],
    ),
    MethodologyFormula(
        id="research_compare",
        name="Multi-Parcel Side-by-Side Comparison & Saved Experiments",
        category="research_exports",
        formula=(
            "Compare(2..6 parcels): FAO-56 deficit + S2(10m/20m null-preserved) + "
            "Soil(ESTIMATED vs MEASURED) + Economics(per currency)"
        ),
        method_version="research-compare-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "Aligns dates across 2 to 6 farm parcels without interpolating cloud-masked gaps "
            "or blending soil/currency domains."
        ),
        assumptions=[
            "Strictly preserves SoilGrids (ESTIMATED) and lab assays (MEASURED) in separate columns.",
            "Groups operational costs and net margins strictly by currency_code.",
            "Virtual simulator telemetry (SYNTHETIC) remains excluded unless explicitly requested.",
        ],
        limitations=[
            (
                "Cross-parcel comparisons highlight differences to investigate in-field and "
                "do not establish causal treatment efficacy."
            ),
        ],
    ),
    MethodologyFormula(
        id="field_scouting",
        name="Offline-First Field Scouting & EXIF-Sanitized Media Pipeline",
        category="field_operations",
        formula=(
            "ST_DWithin(parcel.boundary::geography, pt::geography, 50.0 m); "
            "uq(farm_id, client_event_id); version = version + 1"
        ),
        method_version="field-scouting-v1.0",
        data_kind=DataKind.OBSERVED,
        native_resolution_m=None,
        resampling_note=(
            "Field observations record explicit point coordinates, GPS horizontal accuracy (m), "
            "and location_source (gps_live, map_pin, or parcel_label_point)."
        ),
        assumptions=[
            "Client-generated UUIDv4 client_event_id guarantees idempotent offline queue replay without duplicates.",
            "Optimistic expected_version checks detect concurrent edits cleanly with HTTP 409 sync_conflict.",
            (
                "Photo attachments are verified by magic-byte sniffing and stripped of all "
                "EXIF/GPS tags in the worker before download."
            ),
        ],
        limitations=[
            (
                "Mobile browser GPS accuracy varies under canopy or cloud cover; "
                "verify pin placement before field decisions."
            ),
        ],
    ),
    MethodologyFormula(
        id="farm_economics",
        name="Currency-Isolated Farm Economics, Irrigation & Label Safety Ledger",
        category="field_operations",
        formula=(
            "Irrigation_mm = m3 / (10 * ha) = L / (10000 * ha); "
            "Net_Margin = Revenue - Costs (per currency_code); "
            "Dry_Weight = Gross * (100 - M_actual) / (100 - M_std)"
        ),
        method_version="farm-economics-v1.0",
        data_kind=DataKind.OBSERVED,
        native_resolution_m=None,
        resampling_note=None,
        assumptions=[
            "All monetary amounts and lot balances use exact Decimal arithmetic (ROUND_HALF_UP).",
            "Different currency codes are strictly isolated and never summed or auto-converted.",
            "Missing harvest sale prices or records trigger INSUFFICIENT_INPUTS without zero substitution.",
            "Logged irrigations flow directly into FAO-56 water balance irrigation_mm on farm local dates.",
        ],
        limitations=[
            (
                "PHI and REI intervals are informational values computed from user-entered label inputs; "
                "always verify physical product labels and local agricultural regulations."
            ),
        ],
    ),
    MethodologyFormula(
        id="advisory_rules",
        name="Evidence-Linked Deterministic Inspection Advisory Rules",
        category="decision_support",
        formula=(
            "water_deficit >= 50/75 mm; NDMI <= -0.08/-0.15 (20 m); NDVI <= -0.10/-0.18 (10 m); "
            "disease_screen == elevated (PROVISIONAL); spray go_hours < 4 (valid >= 12h); "
            "observed_moisture < 18/12%; active PHI >= today; lot remaining <= 15% or exp <= 14d"
        ),
        method_version="advisory-rules-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "Preserves per-rule native spatial resolution (10 m NDVI, 20 m SWIR NDMI) and "
            "attaches full source IDs and thresholds inside evidence_json."
        ),
        assumptions=[
            (
                "Simulated sensor readings (data_kind='simulated' / SYNTHETIC) are strictly "
                "excluded from all operational rules."
            ),
            (
                "Cloud-masked Sentinel-2 scenes (status='unavailable_cloudy') are strictly "
                "excluded before spectral change screening."
            ),
            (
                "Deterministic fingerprint deduplication preserves acknowledged/snoozed states "
                "and auto-resolves cleared conditions."
            ),
        ],
        limitations=[
            (
                "Advisories prioritize what to inspect or calculate next; they are never clinical "
                "diagnoses, autonomous spray orders, or irrigation prescriptions."
            ),
        ],
    ),
    MethodologyFormula(
        id="management_zones_kmeans",
        name="Multi-Date Sentinel-2 Management Zones (Quantile-Seeded K-Means)",
        category="remote_sensing",
        formula=(
            "Composite = nanmedian(valid_scenes >= max(2, ceil(0.5*N))); "
            "KMeans(k=3..5, quantile-seeded) -> 3x3 majority despeckle -> PostGIS ST_Intersection"
        ),
        method_version="management-zones-kmeans-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "Discloses 20 m native resolution (bilinear resampling) whenever NDMI or NDRE is "
            "included in the composite; NDVI/EVI composites retain 10 m native resolution."
        ),
        assumptions=[
            "Requires >= 3 ready Sentinel-2 L2A passes meeting the valid_pixel_fraction threshold.",
            "Deterministic quantile-seeded Lloyd k-means followed by 3x3 morphological despeckling.",
            "Zone polygons are clipped strictly inside parcel.boundary and measured geodetically on WGS84.",
            "Contains modified Copernicus Sentinel data [2026].",
        ],
        limitations=[
            (
                "Human-in-the-loop planning zones to guide soil sampling and field scouting; "
                "never automated fertilizer, chemical, or seeding prescriptions."
            ),
        ],
    ),
    MethodologyFormula(
        id="vra_prescription_export",
        name="Human-in-the-Loop VRA Prescriptions, Decimal Inventory Check & ISOXML/Shapefile Export",
        category="field_operations",
        formula=(
            "Zone_Qty = rate_per_ha * area_ha (Decimal ROUND_HALF_UP); "
            "ISO 11783-10 DDI 0006 (mg/m2 *1), 0001 (mm3/m2 *0.01), 000B (1/m2 *0.001); "
            "ESRI Shapefile CW outer / CCW holes"
        ),
        method_version="vra-export-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "Snapshots source management zone polygons and preserves 20 m native Sentinel-2 "
            "resolution disclosures alongside every export manifest."
        ),
        assumptions=[
            "Every zone target rate requires explicit operator input; zero rates are ever auto-filled.",
            "Requires explicit operator label-compliance acknowledgment before approval and export.",
            (
                "ESRI Shapefile exterior rings follow clockwise winding and interior holes "
                "follow counter-clockwise winding."
            ),
            (
                "ISO 11783-10 v4.3 TASKDATA.XML emits TZN A='0' default safe out-of-zone rates "
                "and validates int32 PDV bounds."
            ),
        ],
        limitations=[
            (
                "Operator must verify all rates against physical product labels, equipment calibration, "
                "and local agricultural regulations before loading onto field machinery."
            ),
        ],
    ),
    MethodologyFormula(
        id="mqtt_hardware_gateway",
        name="Live Hardware MQTT Gateway (EMQX Serverless / Mosquitto Bridge)",
        category="telemetry_iot",
        formula=(
            "Auth(HMAC-SHA256 replay<=300s || X-LoamGrid-Webhook-Secret) + "
            "Device(SHA-256) + Cadence(60..86400s) -> observed(MEASURED)"
        ),
        method_version="mqtt-webhook-v1.0",
        data_kind=DataKind.OBSERVED,
        native_resolution_m=None,
        resampling_note=(
            "Point hardware sensor readings normalized to canonical SI units without spatial interpolation."
        ),
        assumptions=[
            (
                "Enforces constant-time broker webhook auth (HMAC-SHA256 or static secret) and "
                "per-device SHA-256 credential checks."
            ),
            (
                "Virtual simulator nodes (is_virtual=true) are strictly blocked from MQTT "
                "configuration and webhook ingestion."
            ),
            "Throttles bursts below min_ingest_interval_seconds with HTTP 200 to protect Render Free sleep budgets.",
            (
                "Retains sanitized mqtt_ingest_logs for 7 days and purges older rows "
                "automatically without storing secrets."
            ),
        ],
        limitations=[
            (
                "Point telemetry reflects local probe calibration; gateway diagnostics never "
                "replace physical probe checks."
            ),
        ],
    ),
    MethodologyFormula(
        id="cooperative_benchmarks",
        name="Privacy-Preserving Cooperative Benchmarking (k >= 5 Quartiles)",
        category="research_exports",
        formula=(
            "PERCENTILE_CONT(0.25, 0.50, 0.75) over distinct opted-in farms "
            "(k >= 5; IQR = P75 - P25; zero min/max)"
        ),
        method_version="cooperative-benchmark-v1.0",
        data_kind=DataKind.OBSERVED,
        native_resolution_m=None,
        resampling_note=(
            "Aggregates parcel metrics to one area-weighted observation per farm, crop, and season; "
            "exposes bucketed cohort_size_band and 0.1-coarsened calibrated_farm_fraction only."
        ),
        assumptions=[
            "Requires >= 5 distinct opted-in farms per cohort; multi-parcel farms count once.",
            (
                "Complementary Regional-vs-National suppression blocks National cohorts whenever "
                "1..4 farms sit in suppressed regions."
            ),
            (
                "Crop-specific cost_per_ha uses direct parcel-linked costs (parcel_id IS NOT NULL) "
                "matching the crop's active parcels, excluding whole-farm overhead."
            ),
            (
                "Monetary metrics (cost/ha, revenue/ha, net margin/ha) are isolated strictly by "
                "ISO-4217 currency_code; net_margin_per_ha requires both direct costs and priced "
                "harvests in the same currency."
            ),
            "Never stores or exposes min, max, individual farm IDs, SYNTHETIC telemetry, or archived records.",
            (
                "Instant opt-in revocation and farm archival recompute affected cohorts synchronously and "
                "delete any falling below 5 farms; re-opt-in enforces configurable "
                "BENCHMARK_REOPTIN_COOLDOWN_HOURS (default 24h)."
            ),
        ],
        limitations=[
            (
                "Peer quartiles contextualize agronomic and financial outcomes across opted-in farms "
                "and do not adjust for local microclimate, soil class, or market timing."
            ),
        ],
    ),
    MethodologyFormula(
        id="multi_season_analytics",
        name="Multi-Season Rollups, Crop Water Productivity & Rotation History",
        category="research_exports",
        formula=(
            "WUE = harvest_kg / ((P_eff + I) * 10 * area_ha); "
            "I_NDVI = sum(((v_i + v_{i+1}) / 2) * dt_days)"
        ),
        method_version="multi-season-analytics-v1.0",
        data_kind=DataKind.SATELLITE_DERIVED,
        native_resolution_m=20.0,
        resampling_note=(
            "Discloses 20 m native Sentinel-2 SWIR/red-edge resolution when NDMI or NDRE is "
            "summarized; NDVI integrates across SCL-ready scenes only."
        ),
        assumptions=[
            (
                "Materializes per-parcel, per-season rollups from MEASURED harvests, applications, "
                "and direct parcel costs plus ESTIMATED FAO-56 water balance and Sentinel-2 scenes."
            ),
            (
                "Explicitly marks calibrated (local TAW/Kc overrides) vs. default_uncalibrated "
                "(100 mm TAW) seasons without blurring baselines."
            ),
            (
                "Isolates multi-currency Decimal economics strictly by ISO-4217 currency_code and "
                "emits null gaps on fallow/missing years (connectNulls: false)."
            ),
            (
                "Detects consecutive same-crop streaks (>= 2 seasons) as factual non-prescriptive "
                "rotation observations."
            ),
        ],
        limitations=[
            (
                "Multi-season trends and rotation streaks do not forecast future yields or replace "
                "certified local agronomic advice."
            ),
        ],
    ),
)

NOTICE_ATTRIBUTIONS: tuple[DatasetAttribution, ...] = (
    DatasetAttribution(
        provider="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
        attribution="Contains modified Copernicus Sentinel data [2026].",
        license="Copernicus Sentinel Data Policy (open access)",
        terms_note="EU, ESA, and Copernicus do not endorse LoamGrid or derivative outputs.",
    ),
    DatasetAttribution(
        provider="Open-Meteo",
        attribution="Weather data by Open-Meteo.com (https://open-meteo.com/).",
        license="CC BY 4.0",
        terms_note=(
            "Hosted free API is strictly non-commercial; "
            "commercial deployments require a commercial plan or self-hosting."
        ),
    ),
    DatasetAttribution(
        provider="NASA POWER",
        attribution="NASA Langley Research Center (LaRC) POWER Project (https://power.larc.nasa.gov/).",
        license="Public domain / U.S. Government work",
        terms_note="Acknowledgment required in scientific outputs.",
    ),
    DatasetAttribution(
        provider="ISRIC SoilGrids v2.0",
        attribution="SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021, https://soilgrids.org/).",
        license="CC BY 4.0",
        terms_note="250 m modeled global soil baseline; not a field laboratory assay.",
    ),
    DatasetAttribution(
        provider="OpenStreetMap",
        attribution="© OpenStreetMap contributors (https://www.openstreetmap.org/copyright).",
        license="ODbL v1.0",
        terms_note="Visible attribution required in every map viewport.",
    ),
    DatasetAttribution(
        provider="FAO Irrigation and Drainage Paper No. 56",
        attribution="Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). Crop Evapotranspiration (FAO-56).",
        license="Scientific methodological reference",
        terms_note="Reference Penman-Monteith ET0 and single crop coefficient methodology.",
    ),
    DatasetAttribution(
        provider="Stull (2011) Wet-Bulb Approximation",
        attribution=(
            "Stull, R. (2011). Wet-Bulb Temperature from Relative Humidity and Air Temperature. "
            "J. Appl. Meteor. Climatol."
        ),
        license="Scientific methodological reference",
        terms_note="Empirical wet-bulb Delta-T calculation for hourly spray workability screening.",
    ),
)


@router.get(
    "/methodology",
    response_model=MethodologyResponse,
    responses={
        422: {"model": ErrorEnvelope},
        500: {"model": ErrorEnvelope},
    },
    summary="Return LoamGrid starter scientific formula registry and dataset attributions",
)
def get_methodology(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> MethodologyResponse:
    return MethodologyResponse(
        version=settings.APP_VERSION,
        request_id=str(getattr(request.state, "request_id", "unknown")),
        timestamp_utc=datetime.now(UTC),
        formulas=list(STARTER_FORMULAS),
        attributions=list(NOTICE_ATTRIBUTIONS),
        advisory_boundary=(
            "LoamGrid provides transparent agronomic decision-support calculations. "
            "Remote-sensing indices, global soil baselines, and water-balance outputs are estimates "
            "and must not replace physical field inspection or certified local agronomic advice."
        ),
    )
