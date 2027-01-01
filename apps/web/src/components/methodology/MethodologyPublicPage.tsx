// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { BookOpen, RefreshCw, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { apiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/generated";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";

type MethodologyResponse = components["schemas"]["MethodologyResponse"];

export const METHODOLOGY_FETCH_TIMEOUT_MS = 3000;

export const FALLBACK_METHODOLOGY_DATA: MethodologyResponse = {
  version: "0.2.0",
  request_id: "bundled-snapshot",
  timestamp_utc: "2026-12-26T00:00:00Z",
  advisory_boundary:
    "LoamGrid provides transparent agronomic decision-support calculations. Remote-sensing indices, global soil baselines, and water-balance outputs are estimates and must not replace physical field inspection or certified local agronomic advice.",
  formulas: [
    {
      id: "ndvi",
      name: "Normalized Difference Vegetation Index (NDVI)",
      category: "remote_sensing",
      formula: "(B08 - B04) / (B08 + B04)",
      method_version: "ndvi-scl-v1.0.0",
      data_kind: "satellite_derived",
      native_resolution_m: 10,
      resampling_note:
        "Native 10 m NIR (B08) and Red (B04) Sentinel-2 L2A bands; no spatial upsampling required.",
      assumptions: [
        "SCL classes 0, 1, 3, 8, 9, 10, 11 excluded prior to parcel aggregation (scl-mask-v1.0).",
      ],
      limitations: [
        "Saturates in dense high-LAI canopies and reflects chlorophyll/structure, not direct soil fertility.",
      ],
    },
    {
      id: "ndmi",
      name: "Normalized Difference Moisture Index (NDMI)",
      category: "remote_sensing",
      formula: "(B08 - B11) / (B08 + B11)",
      method_version: "ndmi-scl-v1.0.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note: "SWIR B11 (20 m native) bilinearly resampled to 10 m B08 grid.",
      assumptions: ["Default canopy water index; never labeled as NDWI."],
      limitations: ["Indicates relative canopy water, not direct soil moisture."],
    },
    {
      id: "ndwi",
      name: "Normalized Difference Water Index (NDWI, Open Water)",
      category: "remote_sensing",
      formula: "(B03 - B08) / (B03 + B08)",
      method_version: "ndwi-scl-v1.0.0",
      data_kind: "satellite_derived",
      native_resolution_m: 10,
      resampling_note: "Native 10 m Green (B03) and NIR (B08) bands.",
      assumptions: ["Reserved strictly for open water body detection (ponds, flooded basins, canals)."],
      limitations: ["Must not be substituted for canopy moisture index NDMI."],
    },
    {
      id: "evi",
      name: "Enhanced Vegetation Index (EVI)",
      category: "remote_sensing",
      formula: "2.5 * (B08 - B04) / (B08 + 6 * B04 - 7.5 * B02 + 1)",
      method_version: "evi-scl-v1.0.0",
      data_kind: "satellite_derived",
      native_resolution_m: 10,
      resampling_note:
        "Computed on 10 m L2A surface reflectance bands (B02, B04, B08); red-edge companions remain 20 m native.",
      assumptions: [
        "Surface reflectance scaled via STAC raster:bands or PB 04.00+ (-1000 DN offset / 10000) and clipped to [0, 1].",
      ],
      limitations: ["Sensitive to surface reflectance scaling and residual cloud haze not flagged by SCL."],
    },
    {
      id: "ndre",
      name: "Normalized Difference Red-Edge Index (NDRE)",
      category: "remote_sensing",
      formula: "(B08 - B05) / (B08 + B05)",
      method_version: "ndre-scl-v1.0.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note:
        "Red-edge band B05 has 20 m native spatial resolution resampled bilinearly to 10 m B08; resampling does not create 10 m spatial detail.",
      assumptions: ["Discloses 20 m native red-edge resolution alongside every zonal summary and raster legend."],
      limitations: ["Small narrow parcels (< 20 m width) experience mixed-pixel boundary effects."],
    },
    {
      id: "scl_cloud_mask",
      name: "Sentinel-2 Scene Classification Layer (SCL) Cloud Mask",
      category: "remote_sensing",
      formula:
        "valid_pixel_fraction = count(SCL not in {0, 1, 3, 8, 9, 10, 11}) / total_parcel_pixels",
      method_version: "scl-mask-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note: "20 m SCL class codes resampled strictly with nearest-neighbor.",
      assumptions: ["Scenes below 0.50 valid_pixel_fraction gate to UNAVAILABLE."],
      limitations: ["Sub-pixel haze not flagged by L2A SCL may occasionally pass."],
    },
    {
      id: "spectral_change_screening",
      name: "Consecutive-Pass Spectral Change Screening",
      category: "remote_sensing",
      formula:
        "Delta = mean(t_curr) - mean(t_prev); NDMI <= -0.08, NDVI <= -0.10, NDRE <= -0.08",
      method_version: "spectral-change-screen-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note: "Evaluated strictly across consecutive SCL-ready passes.",
      assumptions: ["Tagged PROVISIONAL with both STAC IDs and valid_pixel_fraction."],
      limitations: ["Prioritizes field inspection; never diagnostic."],
    },
    {
      id: "fao56_pm",
      name: "FAO-56 Penman-Monteith Reference ET0",
      category: "agronomy_water",
      formula:
        "ET0 = (0.408*Delta*(Rn - G) + gamma*(900/(T+273))*u2*(es - ea)) / (Delta + gamma*(1 + 0.34*u2))",
      method_version: "fao56-pm-v1.0",
      data_kind: "reanalysis",
      native_resolution_m: null,
      resampling_note: "Meteorological inputs aligned to parcel centroid grid cell.",
      assumptions: [
        "Daily soil heat flux density G assumed 0 MJ/m2/day (FAO-56 Eq. 42).",
        "10 m wind speed adjusted to 2 m via FAO-56 Eq. 47.",
      ],
      limitations: [
        "Gridded weather cells (~11 km Open-Meteo / ~50 km NASA POWER) may differ from local field gauges.",
      ],
    },
    {
      id: "fao56_water_balance",
      name: "FAO-56 Penman-Monteith Water Balance",
      category: "agronomy_water",
      formula: "ETc = Kc * ET0; Dr,i = Dr,i-1 - (P_eff + I) + ETc",
      method_version: "fao56-water-balance-v1.0",
      data_kind: "reanalysis",
      native_resolution_m: null,
      resampling_note: "Meteorological inputs aligned to parcel centroid grid cell.",
      assumptions: [
        "Requires explicit sowing_date and crop_preset Kc stage curve; uncalibrated default TAW = 100 mm.",
        "Missing mandatory inputs trigger INSUFFICIENT_INPUTS without silent zero substitution.",
      ],
      limitations: [
        "Single crop coefficient balance is an agronomic model estimate, not a soil-probe measurement.",
      ],
    },
    {
      id: "parcel_calibration_override",
      name: "Local Parcel TAW & Kc Calibration Override",
      category: "agronomy_water",
      formula:
        "TAW_eff = season_cal.taw_mm ?? parcel_cal.taw_mm ?? 100.0 mm; Kc_eff = override ?? FAO56_T12",
      method_version: "calibration-override-v1.0",
      data_kind: "lab_measured",
      native_resolution_m: null,
      resampling_note: null,
      assumptions: [
        "Season-scoped active calibration takes precedence over parcel-wide calibration.",
        "Active calibration overrides persist automatically across scheduled and manual weather syncs.",
      ],
      limitations: [
        "Local TAW and Kc overrides refine model boundaries; outputs remain modeled estimates.",
      ],
    },
    {
      id: "gdd",
      name: "Growing Degree Days (GDD)",
      category: "agronomy_phenology",
      formula: "GDD_daily = max(0, ((min(Tmax, Tupper) + max(Tmin, Tbase)) / 2) - Tbase)",
      method_version: "gdd-capped-v1.0",
      data_kind: "reanalysis",
      native_resolution_m: null,
      resampling_note: null,
      assumptions: ["Requires crop-specific Tbase, Tupper cap, and sowing_date."],
      limitations: ["Thermal time alone does not capture photoperiod or drought stress."],
    },
    {
      id: "spray_windows",
      name: "Hourly Spray & Workability Classifier (Stull Wet-Bulb Delta-T)",
      category: "agronomy_operations",
      formula:
        "Delta-T = T - Tw(T, RH); Go: wind <= 15 km/h, gusts <= 22 km/h, 2 <= Delta-T <= 8 C",
      method_version: "spray-delta-t-v1.0",
      data_kind: "forecast",
      native_resolution_m: 11000,
      resampling_note: "Hourly Open-Meteo NWP forecast cell at parcel centroid.",
      assumptions: ["Wet-bulb temperature approximated via Stull (2011) empirical arctangent."],
      limitations: ["Verify microclimate gusts, inversions, and label restrictions on-site."],
    },
    {
      id: "disease_screening",
      name: "Regional Weather-Favorability Disease Screening (PROVISIONAL)",
      category: "agronomy_scouting",
      formula:
        "Foliar humidity hours (RH >= 85%, 15-28 C) & 48h rain-splash (>= 10 mm, 12-26 C)",
      method_version: "disease-screen-v1.0",
      data_kind: "forecast",
      native_resolution_m: 11000,
      resampling_note: "Hourly Open-Meteo 72h weather window at parcel centroid.",
      assumptions: ["Uncalibrated regional weather screening rule always tagged PROVISIONAL."],
      limitations: ["Never a validated disease forecast or clinical diagnosis."],
    },
    {
      id: "soilgrids_baseline",
      name: "ISRIC SoilGrids v2.0 250 m Modeled Soil Baseline",
      category: "soil_baseline",
      formula: "Conventional value = mapped_value / d_factor across 6 depths (0-5 to 100-200 cm)",
      method_version: "soilgrids-v2-parse-v1.0",
      data_kind: "global_model",
      native_resolution_m: 250,
      resampling_note: "250 m global prediction grid; stored strictly separate from lab_measured.",
      assumptions: ["Rate-limited <= 5 calls/min with 90-day spatial cell cache."],
      limitations: ["Static 250 m global baseline; never infers current soil moisture."],
    },
    {
      id: "soil_lab_csv_import",
      name: "Laboratory Soil Assay CSV Import & Proximity Verification",
      category: "soil_measured",
      formula:
        "ST_DWithin(parcel.boundary::geography, sample.location::geography, 50.0 m); strict SI analyte bounds",
      method_version: "soil-lab-csv-v1.0",
      data_kind: "lab_measured",
      native_resolution_m: null,
      resampling_note: "Point composite laboratory assays stored separately from SoilGrids.",
      assumptions: ["Supports dry_run validation and rejects spreadsheet formula triggers."],
      limitations: ["Represents sampled composite depth interval and collection date only."],
    },
    {
      id: "partial_nutrient_balance",
      name: "Partial Crop-Removal Macronutrient Balance (N, P2O5, K2O)",
      category: "soil_agronomy",
      formula: "Crop_Removal = target_yield_t_ha * coeff; Net_Balance = applied_kg_ha - Crop_Removal",
      method_version: "partial-nutrient-balance-v1.0",
      data_kind: "global_model",
      native_resolution_m: null,
      resampling_note: null,
      assumptions: ["IPNI Nutrient Removal Calculator & FAO Bulletin 16 baselines."],
      limitations: ["Does not model leaching, volatilization, or mineralization."],
    },
    {
      id: "telemetry_ingest",
      name: "IoT Telemetry Bounds, SI Unit & PostGIS Proximity Validation",
      category: "telemetry_iot",
      formula: "ST_DWithin(parcel.boundary::geography, device.location::geography, 50.0 m)",
      method_version: "telemetry-ingest-v1.0",
      data_kind: "observed",
      native_resolution_m: null,
      resampling_note: "Point sensor measurements stored in canonical SI units.",
      assumptions: ["Observed and simulated streams are strictly isolated."],
      limitations: ["Requires periodic field probe calibration."],
    },
    {
      id: "virtual_sensor_simulator",
      name: "Deterministic Virtual Sensor Scenario Simulator (SYNTHETIC)",
      category: "telemetry_simulator",
      formula: "Deterministic drought, storm rain, and irrigation moisture profiles",
      method_version: "virtual-sensor-sim-v1.0",
      data_kind: "simulated",
      native_resolution_m: null,
      resampling_note: "Tagged strictly data_kind='simulated' (SYNTHETIC).",
      assumptions: ["Excluded from operational advisories and default exports."],
      limitations: ["SYNTHETIC demonstration data only."],
    },
    {
      id: "research_export",
      name: "Provenance-Complete Research Export Bundle & CSV Safety",
      category: "research_exports",
      formula: "SHA-256(artifact); EPSG:4326 + SI; formula-prefix neutralization",
      method_version: "research-export-v1.0",
      data_kind: "observed",
      native_resolution_m: null,
      resampling_note: "Includes Release 1 and Release 2 domains with null preservation.",
      assumptions: ["Neutralizes leading =, +, @, tab, CR, and non-numeric '-' in CSVs."],
      limitations: ["Snapshots records at generation time until retention expiry."],
    },
    {
      id: "research_compare",
      name: "Multi-Parcel Side-by-Side Comparison & Saved Experiments",
      category: "research_exports",
      formula: "Compare(2..6 parcels): FAO-56 + S2 + Soil + Currency-isolated Economics",
      method_version: "research-compare-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note: "Preserves null gaps and strict modeled vs. measured separation.",
      assumptions: ["Never blends SoilGrids with lab samples or sums mixed currencies."],
      limitations: ["Observational comparison only; not a randomized field trial."],
    },
    {
      id: "field_scouting",
      name: "Offline-First Field Scouting & EXIF-Sanitized Media Pipeline",
      category: "field_operations",
      formula: "ST_DWithin(50.0 m); uq(farm_id, client_event_id); version = version + 1",
      method_version: "field-scouting-v1.0",
      data_kind: "observed",
      native_resolution_m: null,
      resampling_note: null,
      assumptions: ["Worker Pillow pipeline strips all EXIF and GPS tags from photos."],
      limitations: ["Browser GPS accuracy varies under canopy cover."],
    },
    {
      id: "farm_economics",
      name: "Currency-Isolated Farm Economics, Irrigation & Label Safety Ledger",
      category: "field_operations",
      formula: "Irrigation_mm = m3 / (10 * ha); Net_Margin = Revenue - Costs (per currency)",
      method_version: "farm-economics-v1.0",
      data_kind: "observed",
      native_resolution_m: null,
      resampling_note: null,
      assumptions: ["Exact Decimal arithmetic; currencies never blended."],
      limitations: ["PHI/REI values reflect user-entered catalog label inputs."],
    },
    {
      id: "advisory_rules",
      name: "Evidence-Linked Deterministic Inspection Advisory Rules",
      category: "decision_support",
      formula: "8 deterministic evidence rules across water, S2, weather, sensors, PHI, and stock",
      method_version: "advisory-rules-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note: "Excludes simulated telemetry and unavailable_cloudy scenes.",
      assumptions: ["Fingerprint deduplication preserves acknowledged/snoozed states."],
      limitations: ["Decision-support prioritization only; never automated orders."],
    },
    {
      id: "management_zones_kmeans",
      name: "Multi-Date Sentinel-2 Management Zones (Quantile-Seeded K-Means)",
      category: "remote_sensing",
      formula:
        "Composite = nanmedian(valid_scenes >= max(2, ceil(0.5*N))); KMeans(k=3..5, quantile-seeded) -> 3x3 majority despeckle -> PostGIS ST_Intersection",
      method_version: "management-zones-kmeans-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note:
        "Discloses 20 m native resolution (bilinear resampling) whenever NDMI or NDRE is included in the composite; NDVI/EVI composites retain 10 m native resolution.",
      assumptions: [
        "Requires >= 3 ready Sentinel-2 L2A passes meeting the valid_pixel_fraction threshold.",
        "Deterministic quantile-seeded Lloyd k-means followed by 3x3 morphological despeckling.",
        "Zone polygons are clipped strictly inside parcel.boundary and measured geodetically on WGS84.",
        "Contains modified Copernicus Sentinel data [2026].",
      ],
      limitations: [
        "Human-in-the-loop planning zones to guide soil sampling and field scouting; never automated fertilizer, chemical, or seeding prescriptions.",
      ],
    },
    {
      id: "vra_prescription_export",
      name: "Human-in-the-Loop VRA Prescriptions, Decimal Inventory Check & ISOXML/Shapefile Export",
      category: "field_operations",
      formula:
        "Zone_Qty = rate_per_ha * area_ha (Decimal ROUND_HALF_UP); ISO 11783-10 DDI 0006 (mg/m2 *1), 0001 (mm3/m2 *0.01), 000B (1/m2 *0.001); ESRI Shapefile CW outer / CCW holes",
      method_version: "vra-export-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note:
        "Snapshots source management zone polygons and preserves 20 m native Sentinel-2 resolution disclosures alongside every export manifest.",
      assumptions: [
        "Every zone target rate requires explicit operator input; zero rates are ever auto-filled.",
        "Requires explicit operator label-compliance acknowledgment before approval and export.",
        "ESRI Shapefile exterior rings follow clockwise winding and interior holes follow counter-clockwise winding.",
        "ISO 11783-10 v4.3 TASKDATA.XML emits TZN A='0' default safe out-of-zone rates and validates int32 PDV bounds.",
      ],
      limitations: [
        "Operator must verify all rates against physical product labels, equipment calibration, and local agricultural regulations before loading onto field machinery.",
      ],
    },
    {
      id: "mqtt_hardware_gateway",
      name: "Live Hardware MQTT Gateway (EMQX Serverless / Mosquitto Bridge)",
      category: "telemetry_iot",
      formula:
        "Auth(HMAC-SHA256 replay<=300s || X-LoamGrid-Webhook-Secret) + Device(SHA-256) + Cadence(60..86400s) -> observed(MEASURED)",
      method_version: "mqtt-webhook-v1.0",
      data_kind: "observed",
      native_resolution_m: null,
      resampling_note:
        "Point hardware sensor readings normalized to canonical SI units without spatial interpolation.",
      assumptions: [
        "Enforces constant-time broker webhook auth (HMAC-SHA256 or static secret) and per-device SHA-256 credential checks.",
        "Virtual simulator nodes (is_virtual=true) are strictly blocked from MQTT configuration and webhook ingestion.",
        "Throttles bursts below min_ingest_interval_seconds with HTTP 200 to protect Render Free sleep budgets.",
        "Retains sanitized mqtt_ingest_logs for 7 days and purges older rows automatically without storing secrets.",
      ],
      limitations: [
        "Point telemetry reflects local probe calibration; gateway diagnostics never replace physical probe checks.",
      ],
    },
    {
      id: "cooperative_benchmarks",
      name: "Privacy-Preserving Cooperative Benchmarking (k >= 5 Quartiles)",
      category: "research_exports",
      formula:
        "PERCENTILE_CONT(0.25, 0.50, 0.75) over distinct opted-in farms (k >= 5; IQR = P75 - P25; zero min/max)",
      method_version: "cooperative-benchmark-v1.0",
      data_kind: "observed",
      native_resolution_m: null,
      resampling_note:
        "Aggregates parcel metrics to one area-weighted observation per farm, crop, and season; exposes bucketed cohort_size_band and 0.1-coarsened calibrated_farm_fraction only.",
      assumptions: [
        "Requires >= 5 distinct opted-in farms per cohort; multi-parcel farms count once.",
        "Complementary Regional-vs-National suppression blocks National cohorts whenever 1..4 farms sit in suppressed regions.",
        "Crop-specific cost_per_ha uses direct parcel-linked costs (parcel_id IS NOT NULL) matching the crop's active parcels, excluding whole-farm overhead.",
        "Monetary metrics (cost/ha, revenue/ha, net margin/ha) are isolated strictly by ISO-4217 currency_code; net_margin_per_ha requires both direct costs and priced harvests in the same currency.",
        "Never stores or exposes min, max, individual farm IDs, SYNTHETIC telemetry, or archived records.",
        "Instant opt-in revocation and farm archival recompute affected cohorts synchronously and delete any falling below 5 farms; re-opt-in enforces configurable BENCHMARK_REOPTIN_COOLDOWN_HOURS (default 24h).",
      ],
      limitations: [
        "Peer quartiles contextualize agronomic and financial outcomes across opted-in farms and do not adjust for local microclimate, soil class, or market timing.",
      ],
    },
    {
      id: "multi_season_analytics",
      name: "Multi-Season Rollups, Crop Water Productivity & Rotation History",
      category: "research_exports",
      formula:
        "WUE = harvest_kg / ((P_eff + I) * 10 * area_ha); I_NDVI = sum(((v_i + v_{i+1}) / 2) * dt_days)",
      method_version: "multi-season-analytics-v1.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note:
        "Discloses 20 m native Sentinel-2 SWIR/red-edge resolution when NDMI or NDRE is summarized; NDVI integrates across SCL-ready scenes only.",
      assumptions: [
        "Materializes per-parcel, per-season rollups from MEASURED harvests, applications, and direct parcel costs plus ESTIMATED FAO-56 water balance and Sentinel-2 scenes.",
        "Explicitly marks calibrated (local TAW/Kc overrides) vs. default_uncalibrated (100 mm TAW) seasons without blurring baselines.",
        "Isolates multi-currency Decimal economics strictly by ISO-4217 currency_code and emits null gaps on fallow/missing years (connectNulls: false).",
        "Detects consecutive same-crop streaks (>= 2 seasons) as factual non-prescriptive rotation observations.",
      ],
      limitations: [
        "Multi-season trends and rotation streaks do not forecast future yields or replace certified local agronomic advice.",
      ],
    },
  ],
  attributions: [
    {
      provider: "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
      attribution: "Contains modified Copernicus Sentinel data [2026].",
      license: "Copernicus Sentinel Data Policy (open access)",
      terms_note: "EU, ESA, and Copernicus do not endorse LoamGrid or derivative outputs.",
    },
    {
      provider: "Open-Meteo",
      attribution: "Weather data by Open-Meteo.com (https://open-meteo.com/).",
      license: "CC BY 4.0",
      terms_note:
        "Hosted free API is strictly non-commercial; commercial deployments require a commercial plan or self-hosting.",
    },
    {
      provider: "NASA POWER",
      attribution: "NASA Langley Research Center (LaRC) POWER Project (https://power.larc.nasa.gov/).",
      license: "Public domain / U.S. Government work",
      terms_note: "Acknowledgment required in scientific outputs.",
    },
    {
      provider: "ISRIC SoilGrids v2.0",
      attribution:
        "SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021, https://soilgrids.org/).",
      license: "CC BY 4.0",
      terms_note: "250 m modeled global soil baseline; not a field laboratory assay.",
    },
    {
      provider: "OpenStreetMap",
      attribution: "(c) OpenStreetMap contributors (https://www.openstreetmap.org/copyright).",
      license: "ODbL v1.0",
      terms_note: "Visible attribution required in every map viewport.",
    },
    {
      provider: "FAO Irrigation and Drainage Paper No. 56",
      attribution:
        "Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). Crop Evapotranspiration (FAO-56).",
      license: "Scientific methodological reference",
      terms_note: "Reference Penman-Monteith ET0 and single crop coefficient methodology.",
    },
    {
      provider: "Stull (2011) Wet-Bulb Approximation",
      attribution:
        "Stull, R. (2011). Wet-Bulb Temperature from Relative Humidity and Air Temperature. J. Appl. Meteor. Climatol.",
      license: "Scientific methodological reference",
      terms_note: "Empirical wet-bulb Delta-T calculation for hourly spray workability screening.",
    },
  ],
};

const SOILGRIDS_DFACTOR_ROWS = [
  { prop: "soc", label: "Soil Organic Carbon", mapped: "dg/kg", dfactor: "10", canonical: "g/kg" },
  { prop: "phh2o", label: "Soil pH (H2O)", mapped: "pH * 10", dfactor: "10", canonical: "pH" },
  { prop: "clay / sand / silt", label: "Particle Size Fractions", mapped: "g/kg", dfactor: "10", canonical: "%" },
  { prop: "bdod", label: "Bulk Density", mapped: "cg/cm3", dfactor: "100", canonical: "g/cm3" },
  { prop: "cec", label: "Cation Exchange Capacity", mapped: "mmol(c)/kg", dfactor: "10", canonical: "cmol(c)/kg" },
  { prop: "nitrogen", label: "Total Nitrogen", mapped: "cg/kg", dfactor: "100", canonical: "g/kg" },
] as const;

const SCL_CLASSES = [
  { code: "0", label: "No Data", action: "Excluded" },
  { code: "1", label: "Saturated / Defective", action: "Excluded" },
  { code: "3", label: "Cloud Shadows", action: "Excluded" },
  { code: "8", label: "Cloud Medium Probability", action: "Excluded" },
  { code: "9", label: "Cloud High Probability", action: "Excluded" },
  { code: "10", label: "Thin Cirrus", action: "Excluded" },
  { code: "11", label: "Snow / Ice", action: "Excluded" },
  { code: "2, 4, 5, 6, 7", label: "Dark / Vegetation / Bare Soil / Water / Unclassified", action: "Retained" },
] as const;

export function MethodologyPublicPage() {
  const t = useTranslations("methodologyPage");

  const [data, setData] = React.useState<MethodologyResponse>(FALLBACK_METHODOLOGY_DATA);
  const [isLive, setIsLive] = React.useState<boolean>(false);
  const [isRefreshing, setIsRefreshing] = React.useState<boolean>(false);

  const fetchLiveMethodology = React.useCallback(async (signal?: AbortSignal) => {
    const timeoutController = new AbortController();
    const onOuterAbort = () => timeoutController.abort();
    if (signal) {
      if (signal.aborted) return null;
      signal.addEventListener("abort", onOuterAbort, { once: true });
    }
    const timer = setTimeout(() => {
      timeoutController.abort();
    }, METHODOLOGY_FETCH_TIMEOUT_MS);
    const timeoutPromise = new Promise<null>((resolve) => {
      timeoutController.signal.addEventListener("abort", () => resolve(null), { once: true });
    });

    try {
      const res = await Promise.race([
        apiClient.GET("/api/v1/methodology", { signal: timeoutController.signal }),
        timeoutPromise,
      ]);
      return res && "data" in res ? (res.data ?? null) : null;
    } catch {
      return null;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onOuterAbort);
    }
  }, []);

  React.useEffect(() => {
    const controller = new AbortController();
    void fetchLiveMethodology(controller.signal).then((live) => {
      if (controller.signal.aborted) return;
      if (live) {
        setData(live);
        setIsLive(true);
      } else {
        setIsLive(false);
      }
      setIsRefreshing(false);
    });
    return () => {
      controller.abort();
    };
  }, [fetchLiveMethodology]);

  const sections = [
    { id: "epistemic-contract", label: t("navSecEpistemic") },
    { id: "geodesic-geometry", label: t("navSecGeometry") },
    { id: "agromet-calibrations", label: t("navSecAgromet") },
    { id: "soil-nutrients", label: t("navSecSoil") },
    { id: "sentinel-scl", label: t("navSecSatellite") },
    { id: "operations-exports", label: t("navSecOperations") },
    { id: "attributions", label: t("navSecAttributions") },
    { id: "method-registry", label: t("navSecRegistry") },
  ];

  return (
    <div className="min-h-screen bg-(--lg-canvas) text-(--lg-ink-primary)">
      {/* Sticky Daylight Header */}
      <header className="sticky top-0 z-(--lg-z-sticky) border-b border-(--lg-border) bg-(--lg-overlay-surface)">
        <div className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
          <div className="flex min-w-0 items-center gap-4">
            <Link
              href="/"
              className="rounded-[8px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
            >
              <LoamGridWordmark markSize={28} />
            </Link>
            <Badge variant={isLive ? "pine" : "neutral"}>
              <span className="tabular-data">
                {isLive
                  ? t("liveVersionBadge", {
                      version: data.version,
                      count: data.formulas.length,
                    })
                  : t("fallbackVersionBadge", { count: data.formulas.length })}
              </span>
            </Badge>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/"
              className="inline-flex h-8 items-center rounded-[8px] px-3 text-xs font-medium text-(--lg-ink-secondary) transition-colors duration-150 hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
            >
              {t("backHome")}
            </Link>
            <Link
              href="/demo"
              className="inline-flex h-8 items-center rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
            >
              {t("openDemo")}
            </Link>
            <Link
              href="/status"
              className="inline-flex h-8 items-center rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
            >
              {t("openStatus")}
            </Link>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => {
                setIsRefreshing(true);
                void fetchLiveMethodology().then((live) => {
                  if (live) {
                    setData(live);
                    setIsLive(true);
                  } else {
                    setIsLive(false);
                  }
                  setIsRefreshing(false);
                });
              }}
              disabled={isRefreshing}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`}
                strokeWidth={1.75}
                aria-hidden="true"
              />
              {t("refreshLive")}
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto min-w-0 max-w-6xl px-4 py-8 sm:px-6">
        <div className="mb-8 space-y-2 border-b border-(--lg-border) pb-6">
          <Badge variant="pine">{t("eyebrow")}</Badge>
          <h1 className="font-display text-3xl font-semibold tracking-[-0.025em] text-(--lg-ink-primary)">
            {t("title")}
          </h1>
          <p className="max-w-3xl text-sm leading-relaxed text-(--lg-ink-secondary)">
            {t("subtitle")}
          </p>
        </div>

        {!isLive ? (
          <InlineAlert variant="info" className="mb-6">
            {t("fallbackNotice")}
          </InlineAlert>
        ) : null}

        {/* Mobile Section Index */}
        <nav
          aria-label={t("jumpIndexLabel")}
          className="mb-6 flex max-w-full gap-2 overflow-x-auto pb-2 lg:hidden"
        >
          {sections.map((sec) => (
            <a
              key={sec.id}
              href={`#${sec.id}`}
              className="shrink-0 rounded-full border border-(--lg-border) bg-(--lg-surface) px-3 py-1.5 text-xs font-medium text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
            >
              {sec.label}
            </a>
          ))}
        </nav>

        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Sticky Desktop Jump Nav */}
          <aside className="hidden lg:col-span-3 lg:block">
            <nav
              aria-label={t("jumpIndexLabel")}
              className="sticky top-20 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4"
            >
              <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.04em] text-(--lg-ink-muted)">
                <BookOpen className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("jumpIndexLabel")}</span>
              </div>
              <ul className="space-y-1 text-xs">
                {sections.map((sec) => (
                  <li key={sec.id}>
                    <a
                      href={`#${sec.id}`}
                      className="block rounded-[8px] px-2.5 py-1.5 font-medium text-(--lg-ink-secondary) transition-colors duration-150 hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
                    >
                      {sec.label}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>
          </aside>

          {/* Editorial Documentation Sections */}
          <div className="min-w-0 space-y-6 lg:col-span-9">
            {/* 1. Epistemic Contract & Provenance Guarantees */}
            <section id="epistemic-contract" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                    <CardTitle>{t("navSecEpistemic")}</CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  <p>{data.advisory_boundary}</p>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                      <EpistemicBadge badge="MEASURED" />
                      <p className="mt-1.5">
                        Direct physical gauge observations (<code>observed</code>) and physical field
                        laboratory assays (<code>lab_measured</code>).
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                      <EpistemicBadge badge="ESTIMATED" />
                      <p className="mt-1.5">
                        Modeled or remotely sensed derivations: <code>satellite_derived</code>,{" "}
                        <code>global_model</code>, <code>forecast</code>, and <code>reanalysis</code>.
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                      <EpistemicBadge badge="PROVISIONAL" />
                      <p className="mt-1.5">
                        Uncalibrated regional screening rules (e.g., disease weather-favorability and
                        consecutive-pass spectral shifts). Never diagnostic.
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                      <EpistemicBadge badge="SYNTHETIC" />
                      <p className="mt-1.5">
                        Deterministic virtual simulator readings (<code>simulated</code>). Excluded
                        from operational advisories and default exports.
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                      <EpistemicBadge badge="UNAVAILABLE" />
                      <p className="mt-1.5">
                        Upstream scene or provider failed quality thresholds (e.g., Sentinel-2 SCL
                        cloud/shadow masking below cutoff). Never returns silent 0.0.
                      </p>
                    </div>
                    <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                      <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
                      <p className="mt-1.5">
                        Mandatory parameters (e.g., sowing date, crop preset, or harvest price) are
                        missing; exact absent fields are listed in <code>missing_inputs</code>.
                      </p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </section>

            {/* 2. Geodesic Geometry & Spatial Validation */}
            <section id="geodesic-geometry" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <CardTitle>{t("navSecGeometry")}</CardTitle>
                  <EpistemicBadge badge="MEASURED" />
                </CardHeader>
                <CardContent className="space-y-2.5 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  <p>
                    All parcel boundaries, farm features, soil core coordinates, sensor nodes, and
                    scouting pins are persisted in <strong>EPSG:4326 (WGS84)</strong> inside PostGIS.
                  </p>
                  <ul className="list-disc space-y-1 pl-4">
                    <li>
                      <strong>Geodesic Area:</strong> Calculated on the WGS84 spheroid via{" "}
                      <code>ST_Area(boundary::geography) / 10000.0</code> with a 0.01 ha minimum
                      polygon threshold and PostGIS <code>ST_IsValid</code> topology verification.
                    </li>
                    <li>
                      <strong>UTM Perimeter:</strong> Projected dynamically into the centroid-derived
                      local UTM zone SRID (with direct WGS84 geodesic fallback outside [-80, 84] deg).
                    </li>
                    <li>
                      <strong>50 m Spatial Buffer Gate:</strong> Physical soil lab samples, telemetry
                      devices, and field scouting points enforce{" "}
                      <code>ST_DWithin(parcel.boundary::geography, pt::geography, 50.0)</code>.
                    </li>
                  </ul>
                </CardContent>
              </Card>
            </section>

            {/* 3. Agrometeorology, FAO-56 & Parcel Calibrations */}
            <section id="agromet-calibrations" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <CardTitle>{t("navSecAgromet")}</CardTitle>
                  <EpistemicBadge badge="ESTIMATED" />
                </CardHeader>
                <CardContent className="space-y-3 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  <p>
                    Daily reference evapotranspiration uses <strong>FAO-56 Penman-Monteith</strong>{" "}
                    (Allen et al. 1998, Eq. 6) with 10 m wind adjusted to 2 m via Eq. 47 and
                    soil heat flux <code>G = 0 MJ/m2/day</code>. Missing meteorological inputs or
                    NASA POWER <code>-999</code> sentinels trigger <code>INSUFFICIENT_INPUTS</code>{" "}
                    without silent zero-fill.
                  </p>
                  <pre className="tabular-data max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-[11px] text-(--lg-ink-primary)">
                    {`ET0 = (0.408 * Delta * (Rn - G) + gamma * (900 / (T + 273)) * u2 * (es - ea)) / (Delta + gamma * (1 + 0.34 * u2))\nETc = Kc * ET0;   Dr,i = clamp(0, TAW_eff, Dr,i-1 - (0.8*P + I) + ETc)`}
                  </pre>
                  <ul className="list-disc space-y-1 pl-4">
                    <li>
                      <strong>Calibration Precedence (<code>calibration-override-v1.0</code>):</strong>{" "}
                      Active season-scoped calibration overrides take precedence over active
                      parcel-wide calibration, falling back to uncalibrated 100 mm TAW and FAO-56
                      Table 12 Kc curves. Calibrations persist across every weather sync.
                    </li>
                    <li>
                      <strong>GDD Capped Accumulation (<code>gdd-capped-v1.0</code>):</strong> Counts
                      absent temperature days explicitly in <code>missing_days</code>.
                    </li>
                    <li>
                      <strong>Spray Workability &amp; Disease Screening:</strong> Stull (2011) wet-bulb
                      Delta-T classifies Go/Caution/Avoid hours; 72h humidity/rain-splash rules are
                      always labeled <code>PROVISIONAL</code>.
                    </li>
                  </ul>
                </CardContent>
              </Card>
            </section>

            {/* 4. Soil Intelligence & Nutrient Balance */}
            <section id="soil-nutrients" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <CardTitle>{t("navSecSoil")}</CardTitle>
                  <EpistemicBadge badge="ESTIMATED" />
                </CardHeader>
                <CardContent className="space-y-3 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  <p>
                    ISRIC SoilGrids v2.0 (250 m, <code>global_model</code>) baselines are rate-limited
                    to <code>&lt;= 5 calls/min</code>, cached for 90 days per spatial cell, and stored
                    strictly separate from laboratory soil assays (<code>lab_measured</code>).
                    SoilGrids never indicates live soil moisture.
                  </p>
                  <div className="overflow-x-auto rounded-[8px] border border-(--lg-border)">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-(--lg-border) bg-(--lg-canvas)">
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">Property</th>
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">Mapped Unit</th>
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">d_factor</th>
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">Canonical Unit</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-(--lg-border)">
                        {SOILGRIDS_DFACTOR_ROWS.map((row) => (
                          <tr key={row.prop}>
                            <td className="tabular-data px-3 py-1.5 font-medium text-(--lg-ink-primary)">
                              {row.prop} ({row.label})
                            </td>
                            <td className="tabular-data px-3 py-1.5">{row.mapped}</td>
                            <td className="tabular-data px-3 py-1.5">{row.dfactor}</td>
                            <td className="tabular-data px-3 py-1.5">{row.canonical}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p>
                    Lab CSV imports enforce formula-injection checks and dry-run validation. Partial
                    N-P2O5-K2O nutrient balance follows IPNI Nutrient Removal Calculator and FAO
                    Fertilizer Bulletin 16 coefficients.
                  </p>
                </CardContent>
              </Card>
            </section>

            {/* 5. Sentinel-2 Remote Sensing & SCL Masking */}
            <section id="sentinel-scl" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <CardTitle>{t("navSecSatellite")}</CardTitle>
                  <EpistemicBadge badge="ESTIMATED" />
                </CardHeader>
                <CardContent className="space-y-3 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  <p>
                    Copernicus Sentinel-2 L2A bands (PB 04.00+ <code>-1000</code> radiometric DN
                    offset normalized via <code>(DN - 1000) / 10000</code> or STAC{" "}
                    <code>raster:bands</code>) are masked by <code>scl-mask-v1.0</code> in the
                    geospatial worker only.
                  </p>
                  <ul className="list-disc space-y-1 pl-4">
                    <li>
                      <strong>NDMI vs. NDWI Terminology:</strong> Canopy water uses{" "}
                      <strong>NDMI</strong> <code>(B08 - B11) / (B08 + B11)</code> at 20 m native
                      SWIR resolution; <strong>NDWI</strong> <code>(B03 - B08) / (B03 + B08)</code>{" "}
                      is reserved strictly for open water bodies.
                    </li>
                    <li>
                      <strong>20 m Native Disclosure:</strong> Red-edge (<code>B05</code> for NDRE)
                      and SWIR (<code>B11</code> for NDMI) have 20 m native resolution; bilinear
                      resampling to 10 m does not create 10 m spatial detail.
                    </li>
                    <li>
                      <strong>Valid Pixel Gate:</strong> Scenes with{" "}
                      <code>valid_pixel_fraction &lt; 0.50</code> are rejected as{" "}
                      <code>UNAVAILABLE</code> without interpolation or zero-fill.
                    </li>
                  </ul>
                  <div className="overflow-x-auto rounded-[8px] border border-(--lg-border)">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-(--lg-border) bg-(--lg-canvas)">
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">SCL Class</th>
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">Description</th>
                          <th className="px-3 py-2 font-semibold text-(--lg-ink-primary)">scl-mask-v1.0</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-(--lg-border)">
                        {SCL_CLASSES.map((row) => (
                          <tr key={row.code}>
                            <td className="tabular-data px-3 py-1.5 font-semibold text-(--lg-ink-primary)">
                              {row.code}
                            </td>
                            <td className="px-3 py-1.5">{row.label}</td>
                            <td className="px-3 py-1.5 font-medium">{row.action}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </CardContent>
              </Card>
            </section>

            {/* 6. Operations, Economics, Advisories & Research Exports */}
            <section id="operations-exports" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <CardTitle>{t("navSecOperations")}</CardTitle>
                  <EpistemicBadge badge="PROVISIONAL" />
                </CardHeader>
                <CardContent className="space-y-2.5 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  <ul className="list-disc space-y-1 pl-4">
                    <li>
                      <strong>EXIF &amp; Privacy Stripping (<code>field-scouting-v1.0</code>):</strong>{" "}
                      All scouting photos are magic-byte verified and stripped of camera EXIF/GPS tags
                      in the worker before becoming downloadable; raw <code>staging/</code> keys
                      never leak into research exports.
                    </li>
                    <li>
                      <strong>Decimal Multi-Currency Ledger (<code>farm-economics-v1.0</code>):</strong>{" "}
                      Monetary amounts and inventory drawdowns use exact <code>Decimal</code>{" "}
                      arithmetic, isolating different currencies without blending. PHI/REI windows
                      are informational reminders derived from user-entered catalog label inputs.
                    </li>
                    <li>
                      <strong>8 Evidence-Linked Advisory Rules (<code>advisory-rules-v1.0</code>):</strong>{" "}
                      Evaluate water deficit, NDMI/NDVI shifts, PROVISIONAL disease risk, spray
                      windows, observed moisture, active PHI guards, and low/expiring lots while
                      strictly excluding <code>simulated</code> telemetry and cloudy scenes.
                    </li>
                    <li>
                      <strong>Formula-Safe Exports (<code>research-export-v1.0</code>):</strong>{" "}
                      CSV cells prefix dangerous leading <code>=</code>, <code>+</code>,{" "}
                      <code>@</code>, tab, CR, and non-numeric <code>-</code> strings while
                      preserving negative numeric measurements intact.
                    </li>
                  </ul>
                </CardContent>
              </Card>
            </section>

            {/* 7. Open-Data Attributions & Licenses */}
            <section id="attributions" className="scroll-mt-20">
              <Card>
                <CardHeader>
                  <CardTitle>{t("navSecAttributions")}</CardTitle>
                </CardHeader>
                <CardContent className="divide-y divide-(--lg-border) p-0">
                  {data.attributions.map((attr) => (
                    <div key={attr.provider} className="space-y-1 px-5 py-3.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-(--lg-ink-primary)">
                          {attr.provider}
                        </span>
                        <Badge variant="neutral">{attr.license}</Badge>
                      </div>
                      <p className="text-(--lg-ink-secondary)">{attr.attribution}</p>
                      <p className="text-[11px] text-(--lg-ink-muted)">{attr.terms_note}</p>
                    </div>
                  ))}
                </CardContent>
              </Card>
            </section>

            {/* 8. Full Method Version Registry */}
            <section id="method-registry" className="scroll-mt-20 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-lg font-semibold text-(--lg-ink-primary)">
                  {t("navSecRegistry")}
                </h2>
                <span className="tabular-data text-xs text-(--lg-ink-muted)">
                  {data.formulas.length} methods
                </span>
              </div>

              <div className="space-y-3">
                {data.formulas.map((formula) => (
                  <article
                    key={formula.id}
                    className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                        {formula.name}
                      </h3>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="neutral">
                          <span className="tabular-data">{formula.method_version}</span>
                        </Badge>
                        <Badge variant="neutral">
                          <span className="tabular-data">{formula.data_kind}</span>
                        </Badge>
                        {formula.native_resolution_m !== null &&
                        formula.native_resolution_m !== undefined ? (
                          <Badge variant="pine">
                            <span className="tabular-data">{formula.native_resolution_m} m</span>
                          </Badge>
                        ) : null}
                      </div>
                    </div>
                    <pre className="tabular-data mt-2.5 max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-[11px] text-(--lg-ink-primary)">
                      {formula.formula}
                    </pre>
                    {formula.resampling_note ? (
                      <p className="mt-2 text-(--lg-ink-secondary)">{formula.resampling_note}</p>
                    ) : null}
                  </article>
                ))}
              </div>
            </section>
          </div>
        </div>
      </main>
    </div>
  );
}
