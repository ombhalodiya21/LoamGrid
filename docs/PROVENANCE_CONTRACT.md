# LoamGrid Canonical Provenance Contract

Every scientific, agronomic, telemetry, and economic API payload and export bundle produced by LoamGrid MUST include a standardized `provenance` envelope matching this specification. UI components MUST render the `epistemic_badge`, source attribution, observation timestamp, method identifier, and uncertainty metadata directly alongside the numeric values.

---

## 1. Canonical Enumerations

### `DataKind` (7 Mutually Exclusive Values)
| Enum Value | Meaning | Typical Sources |
|---|---|---|
| `observed` | Direct physical measurement recorded by a gauge or instrument | On-farm weather station, physical soil/flow sensor, rain gauge |
| `forecast` | Forward-looking numerical weather prediction | Open-Meteo weather forecast API |
| `reanalysis` | Gridded historical meteorological model assimilation | NASA POWER, Open-Meteo archive/ERA5 |
| `satellite_derived` | Spectral index or mask computed from orbital remote sensing | Copernicus Sentinel-2 L2A via Planetary Computer STAC |
| `global_model` | Gridded spatial machine-learning baseline prediction | ISRIC SoilGrids v2.0 (250 m), SRTM DEM |
| `lab_measured` | Physical sample analyzed in a laboratory assay | Soil lab CSV/PDF import (Mehlich-3, Dumas N, Walkley-Black) |
| `simulated` | Synthetic stream generated for testing, demos, or virtual sensors | LoamGrid deterministic virtual telemetry simulator |

### `EpistemicBadge` (6 Display States)
| Enum Value | UI Badge Label | Semantics |
|---|---|---|
| `ESTIMATED` | `ESTIMATED` | Modeled, predicted, or remotely sensed calculation (`satellite_derived`, `global_model`, `forecast`, `reanalysis`) |
| `MEASURED` | `MEASURED` | Direct physical or laboratory observation (`observed`, `lab_measured`) |
| `SYNTHETIC` | `SYNTHETIC` | Non-physical generated telemetry (`simulated`) |
| `PROVISIONAL` | `PROVISIONAL` | Uncalibrated screening rule or preliminary unvalidated model output |
| `INSUFFICIENT_INPUTS` | `INSUFFICIENT INPUTS` | Required inputs are absent; calculation withheld (`payload` metrics remain `null`) |
| `UNAVAILABLE` | `UNAVAILABLE` | Upstream quality threshold failed (e.g., SCL cloud mask below `valid_pixel_fraction` cutoff) |

---

## 2. Envelope Schema

### Field Specification
- `data_kind` (`DataKind`, required): Origin classification from the 7-value enum.
- `epistemic_badge` (`EpistemicBadge`, required): UI epistemic state label.
- `source_name` (`string`, required): Human-readable dataset or instrument name.
- `source_identifier` (`string`, required): Canonical upstream ID (e.g., Sentinel-2 STAC Item ID, SoilGrids property/depth key, lab batch ID, or device serial).
- `source_citation` (`string`, required): Required legal or scientific attribution text (matching `NOTICE`).
- `retrieved_at` (`string`, required): ISO-8601 UTC timestamp when LoamGrid ingested or fetched the upstream record (`Z` suffix).
- `observed_at` (`string | { start: string, end: string }`, required): ISO-8601 UTC instant or inclusive `[start, end]` range of the physical/modeled observation.
- `method_name` (`string`, required): Algorithm, formula, or laboratory protocol name.
- `method_version` (`string`, required): Versioned identifier enabling reproducible audits (e.g., `ndmi-scl-v1.0.0`, `fao56-pm-v1.0.0`).
- `spatial_resolution_m` (`number | null`, required): Native spatial resolution in meters (`10.0`, `20.0`, `250.0`, or `null` for point/parcel lab assays).
- `resampling_method` (`string | null`, required): Resampling kernel applied when harmonizing grids (e.g., `"bilinear"`, `"nearest_neighbor"`, or `null` when native or point-based).
- `uncertainty` (`UncertaintySpec`, required): Structured quality & confidence payload:
  - `metric` (`string | null`): e.g., `"iqr"`, `"q05_q95_interval"`, `"rmse"`, `"std_dev"`, `"sensor_accuracy"`
  - `value` (`number | { lower: number, upper: number } | null`): Numeric uncertainty magnitude or bounds
  - `unit` (`string | null`): Unit of uncertainty metric (e.g., `"index_units"`, `"g/kg"`, `"mm/day"`, `"%"`)
  - `valid_pixel_fraction` (`number | null`): Fraction `[0.0, 1.0]` of unmasked pixels inside parcel polygon (satellite indices)
  - `missing_days` (`integer | null`): Count of missing days in a multi-day weather/water-balance window
  - `notes` (`string | null`): Concise scientific caveat on precision or coverage
- `assumptions` (`string[]`, required): Explicit modeling assumptions (empty array `[]` if none).
- `missing_inputs` (`string[]`, required): Exact field names absent when `epistemic_badge` is `INSUFFICIENT_INPUTS` or degraded (empty array `[]` when complete).
- `advisory_boundary_note` (`string`, required): Explicit non-diagnostic / decision-support boundary statement.

---

## 3. Canonical Pydantic v2 & TypeScript Definitions

### Pydantic v2 (`packages/schemas` / `apps/api`)
```python
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Generic, TypeVar
from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class DataKind(str, Enum):
    OBSERVED = "observed"
    FORECAST = "forecast"
    REANALYSIS = "reanalysis"
    SATELLITE_DERIVED = "satellite_derived"
    GLOBAL_MODEL = "global_model"
    LAB_MEASURED = "lab_measured"
    SIMULATED = "simulated"


class EpistemicBadge(str, Enum):
    ESTIMATED = "ESTIMATED"
    MEASURED = "MEASURED"
    SYNTHETIC = "SYNTHETIC"
    PROVISIONAL = "PROVISIONAL"
    INSUFFICIENT_INPUTS = "INSUFFICIENT_INPUTS"
    UNAVAILABLE = "UNAVAILABLE"


class ObservedTimeRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime


class UncertaintyBounds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lower: float
    upper: float


class UncertaintySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str | None = None
    value: float | UncertaintyBounds | None = None
    unit: str | None = None
    valid_pixel_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    missing_days: int | None = Field(default=None, ge=0)
    notes: str | None = None


class ProvenanceEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_kind: DataKind
    epistemic_badge: EpistemicBadge
    source_name: str
    source_identifier: str
    source_citation: str
    retrieved_at: datetime
    observed_at: datetime | ObservedTimeRange
    method_name: str
    method_version: str
    spatial_resolution_m: float | None = None
    resampling_method: str | None = None
    uncertainty: UncertaintySpec
    assumptions: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    advisory_boundary_note: str


class ProvenancedResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid")

    data: T
    provenance: ProvenanceEnvelope
```

### TypeScript (`apps/web`)
```typescript
export type DataKind =
  | "observed"
  | "forecast"
  | "reanalysis"
  | "satellite_derived"
  | "global_model"
  | "lab_measured"
  | "simulated";

export type EpistemicBadge =
  | "ESTIMATED"
  | "MEASURED"
  | "SYNTHETIC"
  | "PROVISIONAL"
  | "INSUFFICIENT_INPUTS"
  | "UNAVAILABLE";

export interface ObservedTimeRange {
  start: string;
  end: string;
}

export interface UncertaintyBounds {
  lower: number;
  upper: number;
}

export interface UncertaintySpec {
  metric: string | null;
  value: number | UncertaintyBounds | null;
  unit: string | null;
  valid_pixel_fraction: number | null;
  missing_days: number | null;
  notes: string | null;
}

export interface ProvenanceEnvelope {
  data_kind: DataKind;
  epistemic_badge: EpistemicBadge;
  source_name: string;
  source_identifier: string;
  source_citation: string;
  retrieved_at: string;
  observed_at: string | ObservedTimeRange;
  method_name: string;
  method_version: string;
  spatial_resolution_m: number | null;
  resampling_method: string | null;
  uncertainty: UncertaintySpec;
  assumptions: string[];
  missing_inputs: string[];
  advisory_boundary_note: string;
}

export interface ProvenancedResponse<T> {
  data: T;
  provenance: ProvenanceEnvelope;
}
```

---

## 4. Concrete JSON Examples

### Example 1: Ready Sentinel-2 NDMI Canopy Water Summary (`satellite_derived` / `ESTIMATED`)
```json
{
  "data": {
    "parcel_id": "9f3d9a1e-4b2c-4e1f-9a10-7c8123456789",
    "index_code": "NDMI",
    "formula": "(B08 - B11) / (B08 + B11)",
    "status": "ready",
    "mean": 0.284,
    "median": 0.291,
    "p10": 0.172,
    "p90": 0.368,
    "std_dev": 0.064,
    "pixel_count_total": 412,
    "pixel_count_valid": 395,
    "overlay_webp_url": "https://storage.example.invalid/rasters/9f3d9a1e/2026-07-14/ndmi.webp?X-Amz-Signature=..."
  },
  "provenance": {
    "data_kind": "satellite_derived",
    "epistemic_badge": "ESTIMATED",
    "source_name": "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
    "source_identifier": "S2A_MSIL2A_20260714T052651_R105_T43QDF_20260714T091204",
    "source_citation": "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
    "retrieved_at": "2026-07-14T11:04:22Z",
    "observed_at": "2026-07-14T05:26:51Z",
    "method_name": "Sentinel-2 L2A NDMI with SCL cloud/shadow masking",
    "method_version": "ndmi-scl-v1.0.0",
    "spatial_resolution_m": 20.0,
    "resampling_method": "bilinear",
    "uncertainty": {
      "metric": "iqr",
      "value": 0.118,
      "unit": "index_units",
      "valid_pixel_fraction": 0.9587,
      "missing_days": null,
      "notes": "B11 SWIR band has 20 m native resolution resampled bilinearly to 10 m B08 grid; resampling does not add 10 m spatial detail."
    },
    "assumptions": [
      "Excluded SCL classes: 0 (no data), 1 (saturated/defective), 3 (cloud shadow), 8 (cloud medium prob), 9 (cloud high prob), 10 (thin cirrus), 11 (snow/ice).",
      "Minimum valid_pixel_fraction threshold of 0.60 satisfied."
    ],
    "missing_inputs": [],
    "advisory_boundary_note": "Spectral canopy moisture index is a remote-sensing indicator, not a direct soil or leaf water potential measurement. Verify anomalies in-field."
  }
}
```

### Example 2: Cloud-Masked `Unavailable` Sentinel-2 Scene (`satellite_derived` / `UNAVAILABLE`)
```json
{
  "data": {
    "parcel_id": "9f3d9a1e-4b2c-4e1f-9a10-7c8123456789",
    "index_code": "NDVI",
    "formula": "(B08 - B04) / (B08 + B04)",
    "status": "unavailable",
    "mean": null,
    "median": null,
    "p10": null,
    "p90": null,
    "std_dev": null,
    "pixel_count_total": 412,
    "pixel_count_valid": 49,
    "overlay_webp_url": null
  },
  "provenance": {
    "data_kind": "satellite_derived",
    "epistemic_badge": "UNAVAILABLE",
    "source_name": "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
    "source_identifier": "S2B_MSIL2A_20260719T052649_R105_T43QDF_20260719T084811",
    "source_citation": "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
    "retrieved_at": "2026-07-19T10:15:08Z",
    "observed_at": "2026-07-19T05:26:49Z",
    "method_name": "Sentinel-2 L2A NDVI with SCL cloud/shadow masking",
    "method_version": "ndvi-scl-v1.0.0",
    "spatial_resolution_m": 10.0,
    "resampling_method": null,
    "uncertainty": {
      "metric": null,
      "value": null,
      "unit": null,
      "valid_pixel_fraction": 0.1189,
      "missing_days": null,
      "notes": "Scene rejected: valid_pixel_fraction (0.1189) is below required minimum threshold (0.60) due to cloud cover (SCL classes 8, 9) and cloud shadow (SCL class 3)."
    },
    "assumptions": [
      "Scenes with valid_pixel_fraction < 0.60 are never interpolated or summarized."
    ],
    "missing_inputs": [],
    "advisory_boundary_note": "No optical summary produced for this overpass due to cloud contamination. Inspect earlier clear acquisitions or field scouting logs."
  }
}
```

### Example 3: FAO-56 `"Insufficient inputs"` Water Balance Response (`reanalysis` / `INSUFFICIENT_INPUTS`)
```json
{
  "data": {
    "parcel_id": "9f3d9a1e-4b2c-4e1f-9a10-7c8123456789",
    "season_id": "3c7b2011-08e4-43c1-b2f5-5123456789ab",
    "window_start": "2026-07-01",
    "window_end": "2026-07-14",
    "et0_mm": 64.2,
    "etc_mm": null,
    "effective_rain_mm": null,
    "irrigation_applied_mm": null,
    "root_zone_depletion_mm": null,
    "status": "insufficient_inputs"
  },
  "provenance": {
    "data_kind": "reanalysis",
    "epistemic_badge": "INSUFFICIENT_INPUTS",
    "source_name": "NASA POWER Daily Agroclimatology + Parcel Season Agronomy",
    "source_identifier": "POWER_REGIONAL_20260701_20260714_LAT22.30_LON70.80",
    "source_citation": "NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program.",
    "retrieved_at": "2026-07-15T06:00:12Z",
    "observed_at": {
      "start": "2026-07-01T00:00:00Z",
      "end": "2026-07-14T23:59:59Z"
    },
    "method_name": "FAO-56 Penman-Monteith Dual/Single Crop Coefficient Water Balance",
    "method_version": "fao56-wb-v1.0.0",
    "spatial_resolution_m": 50000.0,
    "resampling_method": "nearest_grid_cell",
    "uncertainty": {
      "metric": null,
      "value": null,
      "unit": "mm",
      "valid_pixel_fraction": null,
      "missing_days": 0,
      "notes": "Reference ET0 computed from meteorological reanalysis, but crop ETc and root-zone depletion cannot be computed without mandatory parcel crop and soil water parameters."
    },
    "assumptions": [
      "Zero silent substitution rule: missing crop or soil AWC values block depletion computation rather than defaulting to zero."
    ],
    "missing_inputs": [
      "season.sowing_date",
      "crop_preset.kc_curve",
      "soil.available_water_capacity_mm_per_m"
    ],
    "advisory_boundary_note": "Provide sowing date, crop coefficient preset, and soil available water capacity (lab measurement or reviewed baseline) to calculate estimated root-zone depletion."
  }
}
```

### Example 4: SoilGrids `global_model` Estimate vs. `lab_measured` Sample (Strictly Separated)

#### 4A. ISRIC SoilGrids v2.0 Modeled Baseline (`global_model` / `ESTIMATED`)
```json
{
  "data": {
    "parcel_id": "9f3d9a1e-4b2c-4e1f-9a10-7c8123456789",
    "depth_interval_cm": "0-5",
    "property_code": "soc",
    "unit": "g/kg",
    "q05": 5.4,
    "q50_median": 8.9,
    "mean": 9.1,
    "q95": 14.2
  },
  "provenance": {
    "data_kind": "global_model",
    "epistemic_badge": "ESTIMATED",
    "source_name": "ISRIC SoilGrids v2.0",
    "source_identifier": "soilgrids_v2:soc:0-5cm:cell_22.302_70.801",
    "source_citation": "SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021), CC BY 4.0.",
    "retrieved_at": "2026-07-10T09:12:44Z",
    "observed_at": "2021-01-01T00:00:00Z",
    "method_name": "Quantile Random Forest 250 m spatial soil prediction",
    "method_version": "soilgrids-v2.0",
    "spatial_resolution_m": 250.0,
    "resampling_method": "bilinear",
    "uncertainty": {
      "metric": "q05_q95_interval",
      "value": {
        "lower": 5.4,
        "upper": 14.2
      },
      "unit": "g/kg",
      "valid_pixel_fraction": null,
      "missing_days": null,
      "notes": "90% prediction interval from ISRIC SoilGrids quantile models; local management history is not captured at 250 m."
    },
    "assumptions": [
      "Static 250 m global baseline; does not reflect recent compost/tillage changes or current soil moisture."
    ],
    "missing_inputs": [],
    "advisory_boundary_note": "Global modeled soil baseline for initial planning only. Not a laboratory measurement; collect physical soil cores before variable-rate input prescriptions."
  }
}
```

#### 4B. Field Laboratory Soil Assay (`lab_measured` / `MEASURED`)
```json
{
  "data": {
    "parcel_id": "9f3d9a1e-4b2c-4e1f-9a10-7c8123456789",
    "sample_id": "b4e119a0-62d1-4a7b-91f2-119988776655",
    "sample_code": "LG-P04-2026-01",
    "depth_interval_cm": "0-15",
    "property_code": "soc",
    "value": 11.6,
    "unit": "g/kg",
    "lab_name": "Saurashtra Regional Soil Testing Lab",
    "lab_report_ref": "SRSTL-2026-04819"
  },
  "provenance": {
    "data_kind": "lab_measured",
    "epistemic_badge": "MEASURED",
    "source_name": "Field Soil Laboratory Assay (CSV Import)",
    "source_identifier": "SRSTL-2026-04819",
    "source_citation": "Farm-uploaded laboratory assay report SRSTL-2026-04819.",
    "retrieved_at": "2026-07-12T14:20:05Z",
    "observed_at": "2026-07-08T08:30:00Z",
    "method_name": "Walkley-Black Wet Oxidation (composite 8-core sample)",
    "method_version": "lab-import-v1.0.0",
    "spatial_resolution_m": null,
    "resampling_method": null,
    "uncertainty": {
      "metric": "std_dev",
      "value": 0.4,
      "unit": "g/kg",
      "valid_pixel_fraction": null,
      "missing_days": null,
      "notes": "Laboratory analytical repeatability reported on certificate SRSTL-2026-04819; point-composite represents 0-15 cm topsoil."
    },
    "assumptions": [
      "Stored separately from SoilGrids 250 m predictions; never averaged with global_model records."
    ],
    "missing_inputs": [],
    "advisory_boundary_note": "Measured laboratory sample valid for the sampled composite zone and collection date. Consult a certified local agronomist for site-specific fertilizer rates."
  }
}
```

### Example 5: Virtual Sensor Telemetry Stream (`simulated` / `SYNTHETIC`)
```json
{
  "data": {
    "device_id": "d8c221f0-991a-4c3e-8d11-223344556677",
    "parcel_id": "9f3d9a1e-4b2c-4e1f-9a10-7c8123456789",
    "metric": "volumetric_water_content_pct",
    "value": 24.8,
    "unit": "%",
    "sensor_depth_cm": 15,
    "battery_mv": 3620,
    "rssi_dbm": -78
  },
  "provenance": {
    "data_kind": "simulated",
    "epistemic_badge": "SYNTHETIC",
    "source_name": "LoamGrid Deterministic Virtual Telemetry Simulator",
    "source_identifier": "sim-probe-04-seed42",
    "source_citation": "LoamGrid Internal Telemetry Simulator (synthetic demonstration stream).",
    "retrieved_at": "2026-07-15T12:00:01Z",
    "observed_at": "2026-07-15T12:00:00Z",
    "method_name": "Diurnal soil-moisture decay + synthetic irrigation pulse generator",
    "method_version": "sim-telemetry-v1.0.0",
    "spatial_resolution_m": null,
    "resampling_method": null,
    "uncertainty": {
      "metric": "std_dev",
      "value": 0.5,
      "unit": "%",
      "valid_pixel_fraction": null,
      "missing_days": null,
      "notes": "Synthetic Gaussian measurement noise injected for UI and alert testing."
    },
    "assumptions": [
      "Device flagged is_simulated=true; excluded from production agronomic calibration."
    ],
    "missing_inputs": [],
    "advisory_boundary_note": "SYNTHETIC DATA FOR DEMONSTRATION AND TESTING ONLY. Do not use simulated sensor readings for irrigation or operational decisions."
  }
}
```
