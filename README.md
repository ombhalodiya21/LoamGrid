<div align="center">
  <a href="docs/brand/loamgrid-wordmark.svg">
    <img src="docs/brand/loamgrid-wordmark.svg" alt="LoamGrid wordmark" width="240" />
  </a>

  <p>
    <strong>Open-source, map-first agricultural intelligence built on epistemic honesty, provenance transparency, and a $0 cloud architecture.</strong>
  </p>

  <p>
    <a href="#system-architecture--0-cloud-stack">Architecture</a> ·
    <a href="docs/PROVENANCE_CONTRACT.md">Provenance Contract</a> ·
    <a href="#local-development-quickstart-docker-compose">Local Quickstart</a> ·
    <a href="docs/DEPLOYMENT.md">Deployment Guide</a> ·
    <a href="#scientific-engines--methodology-reference">Methodology</a> ·
    <a href="https://github.com/ombhalodiya21/LoamGrid/issues">Report Issue</a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Release-v1.0.0-155734?style=flat-square" alt="Release v1.0.0" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-155734?style=flat-square" alt="License: Apache-2.0" /></a>
    <a href="https://github.com/ombhalodiya21/LoamGrid/actions/workflows/ci.yml"><img src="https://github.com/ombhalodiya21/LoamGrid/actions/workflows/ci.yml/badge.svg?style=flat-square" alt="CI Status" /></a>
    <img src="https://img.shields.io/badge/Python-3.12-334155?style=flat-square" alt="Python 3.12" />
    <img src="https://img.shields.io/badge/Next.js-16-334155?style=flat-square" alt="Next.js 16" />
    <img src="https://img.shields.io/badge/PostGIS-18-334155?style=flat-square" alt="PostGIS 18" />
    <img src="https://img.shields.io/badge/UI-Light%20Mode%20Daylight-F0F2EC?style=flat-square&labelColor=F7F8F5&color=155734" alt="Light Mode Daylight UI" />
  </p>
</div>

---

LoamGrid unites parcel GIS boundaries, permanent farm infrastructure, cloud-masked Sentinel-2 L2A imagery, agro-weather and FAO-56 water balance, laboratory soil assays vs. SoilGrids baselines, live sensor telemetry, and provenance-complete research exports in a daylight-calibrated workspace. Every derived figure is paired with its exact source, UTC timestamp, formula version, spatial resolution, and uncertainty disclosure so farmers, agronomists, and researchers can decide **what to inspect or measure next**.

> [!IMPORTANT]
> **Decision-Support Boundary:** LoamGrid does not present satellite indices, global soil models, water-balance outputs, or weather screening rules as physical field measurements or clinical diagnoses. It is a transparent decision-support and research workspace.

---

## Visual Showcase

Captured directly at `1440×900` (plus `390×844` mobile) from the live daylight application stack:

<div align="center">
  <img src="docs/assets/screenshots/03-living-map-satellite.png" alt="LoamGrid Living Map Workspace with Sentinel-2 NDMI 20m overlay" width="100%" />
  <p><sub><strong>Living-Map Workspace (<code>/app/farms/[farmId]</code>)</strong> — MapLibre GL JS parcel canvas with clipped <code>EPSG:3857</code> Sentinel-2 NDMI overlay, 20 m native SWIR resolution badge, SCL pass timeline (<code>[</code> / <code>]</code>), and contextual inspector drawer.</sub></p>
</div>

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/01-landing-daylight.png" alt="LoamGrid daylight editorial landing page" width="100%" />
      <p><sub><strong>Daylight Landing Page (<code>/</code>)</strong> — Warm Alabaster (<code>#F7F8F5</code>) outdoor-readable surface showcasing non-blended <code>ESTIMATED</code> vs. <code>MEASURED</code> provenance cards.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/02-public-demo-provenance.png" alt="Zero-login Public Demo with ProvenancePopover open" width="100%" />
      <p><sub><strong>Zero-Login Public Demo (<code>/demo</code>)</strong> — Immediate seeded workspace inspection with interactive <code>ProvenancePopover</code> exposing source ID, UTC timestamps, and method version.</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/04-weather-spray-fao56.png" alt="Weather and Water tab with Spray Windows and FAO-56 metrics" width="100%" />
      <p><sub><strong>Weather &amp; Water (<code>Weather</code> tab)</strong> — Open-Meteo 7-day forecast + ERA5 archive separated from hourly Stull Delta-T spray workability screening and FAO-56 water balance.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/05-soil-comparison.png" alt="Soil tab separating ISRIC SoilGrids from lab soil results" width="100%" />
      <p><sub><strong>Non-Blended Soil Comparison (<code>Soil</code> tab)</strong> — Geo-tagged <code>MEASURED</code> laboratory soil pins plotted against <code>ESTIMATED</code> 250 m ISRIC SoilGrids v2.0 depth baselines.</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/screenshots/06-research-exports.png" alt="Research and Reproducible Exports workspace" width="100%" />
      <p><sub><strong>Research Exports (<code>/app/research</code>)</strong> — Domain-scoped export builder with opt-in-only <code>SYNTHETIC</code> isolation, embedded <code>NOTICE</code> attributions, and SHA-256 export history.</sub></p>
    </td>
    <td width="50%" valign="top" align="center">
      <img src="docs/assets/screenshots/07-mobile-demo-daylight.png" alt="Mobile daylight demo viewport at 390x844" width="44%" />
      <p><sub><strong>Mobile Daylight Viewport (<code>390×844</code>)</strong> — Responsive parcel selector and provenance cards calibrated for outdoor field tablets and phones.</sub></p>
    </td>
  </tr>
</table>

---

## What Makes LoamGrid Different (The Epistemic Contract)

Most agricultural dashboards collapse satellite reflectance, gridded climate models, and physical lab assays into opaque scores. LoamGrid enforces four structural invariants across PostgreSQL, FastAPI, Python workers, and Next.js components:

| Invariant | Implementation in Codebase | Why It Matters |
|---|---|---|
| **1. Mandatory 4-Field Provenance (`ProvenanceEnvelope`)** | Every scientific response embeds `data_kind`, `epistemic_badge`, `source_name` / `source_identifier` / `source_citation`, UTC `observed_at` & `retrieved_at`, `method_name` / `method_version`, `spatial_resolution_m`, `resampling_method`, `uncertainty`, and `advisory_boundary_note` ([`provenance.py`](packages/loamgrid_core/src/loamgrid_core/provenance.py)). | Reviewers and agronomists can trace every number to its exact STAC scene ID, formula version, and resampling kernel via one click (`Method` popover or `M` drawer). |
| **2. Strict Data Separation** | `soil_estimates` (`global_model`), `soil_samples` + `soil_lab_results` (`lab_measured`), and `sensor_readings` (`observed` vs. `simulated`) never share blended averages; virtual telemetry exports are isolated behind `include_simulated_telemetry=true` (`sensor_readings_simulated.csv`). | Prevents 250 m global model priors or synthetic test streams from contaminating physical laboratory records and sensor analyses. |
| **3. Honest Failure & Missing-Input States** | Sentinel-2 passes with `valid_pixel_fraction < 0.50` (`SAT_MIN_VALID_PIXEL_FRACTION`) gate to `UNAVAILABLE` with zero raster uploads; missing `sowing_date` or `crop_preset` returns `INSUFFICIENT_INPUTS` listing exact `missing_inputs`; screening rules carry `PROVISIONAL`. | Eliminates silent `0.0`, `NaN`, or interpolated spectral averages when clouds block a scene or agronomic inputs are incomplete. |
| **4. Featherweight `$0` Split Architecture** | `rasterio`, `numpy`, `pillow`, and `pyproj` live exclusively in `apps/worker`; `apps/api` and `packages/loamgrid_core` enforce a zero-heavy-dependency audit in [`preflight_release1.py`](scripts/preflight_release1.py). | Keeps the FastAPI control plane safely inside Render Free's 512 MB RAM ceiling while processing multi-band Sentinel-2 GeoTIFFs out-of-band. |

---

## Shipped Capabilities by Persona (`Release 1.0.0`)

All capabilities below are implemented and verified in Release 1.0.0 (Phases 1–11 + 15A):

| Persona | Shipped `v1.0.0` Workflows |
|---|---|
| **Farmers & Farm Operators** | • Under-60s polygon drawing (`D` shortcut via Terra Draw) and GeoJSON import validated with PostGIS `ST_IsValid`, geodesic area (`ha`/`acres`), and local UTM perimeter<br>• Permanent farm features (`F` shortcut: `borewell`, `pond`, `canal`, `pump_house`, `weather_station`, `access_track`, `storage_shed`, `boundary_hazard`)<br>• Multi-year `seasons` lifecycle paired with 8 seeded FAO-56 Table 12 `crop_presets`<br>• 48-hour Stull Delta-T Spray & Workability Windows, 7-day Open-Meteo forecast + NASA POWER reanalysis, FAO-56 water balance, and capped GDD<br>• Sentinel-2 L2A `NDVI`, `NDMI`, `EVI`, `NDRE` clipped overlays with `[` / `]` pass scrubbing and Metric/Imperial unit switching |
| **Agronomists & Cooperatives** | • Multi-farm 4-role RBAC (`admin`, `farmer`, `agronomist`, `researcher`) with atomic ownership transfer and single-use email-bound cooperative invitations (`/invitations/accept`)<br>• Strictly separated ISRIC SoilGrids v2.0 250 m baseline (`Q0.05`/`Q0.50`/`Q0.95` across 6 depths) vs. geo-tagged laboratory soil assays<br>• Dry-run validated bulk lab CSV import (`POST /api/v1/parcels/{parcel_id}/soil/samples/import-csv`) enforcing PostGIS 50 m `ST_DWithin` parcel proximity<br>• Partial N / P₂O₅ / K₂O nutrient removal balance (`IPNI` / `FAO` baselines) and consecutive-pass spectral change screening (`PROVISIONAL`)<br>• Live `WS /api/v1/ws` telemetry stream + deterministic virtual sensor simulator (`drought`, `rain`, `irrigation`) |
| **Researchers & Students** | • Zero-login seeded Public Demo (`/demo`) with `ProvenancePopover` and `MethodologyDrawer` (`M` shortcut)<br>• `/app/research` reproducible export builder supporting RFC 7946 `GeoJSON`, formula-safe `CSV` ZIP bundles, and structured `JSON`<br>• Embedded `provenance_manifest.json`, SHA-256 artifact checksums, verbatim `ATTRIBUTIONS.txt`, and `GET /api/v1/methodology` live formula registry<br>• Strict opt-in isolation for `SYNTHETIC` simulator telemetry (`include_simulated_telemetry`) and preservation of `null`/blank values on `UNAVAILABLE` passes |

---

## System Architecture & `$0` Cloud Stack

LoamGrid runs identical business logic locally via Docker Compose and in production on a `$0/month` cloud topology through four dependency-injected adapters in [`packages/loamgrid_core/src/loamgrid_core/adapters/`](packages/loamgrid_core/src/loamgrid_core/adapters/).

### Production Topology (`$0` Cloud)

```mermaid
flowchart LR
  Browser["Browser Client<br/>MapLibre GL JS · Terra Draw · ECharts"] -->|HTTPS| Web["Cloudflare Workers<br/>apps/web · OpenNext + Static Assets"]
  Browser -->|"REST + WS /api/v1/ws"| API["Render Free 512 MB<br/>apps/api · FastAPI --workers 1"]
  Browser -->|"Presigned S3 GET"| Storage["Object Storage<br/>Cloudflare R2 or Neon S3"]

  API -->|"SQL / PostGIS 18"| DB["Neon Postgres<br/>27 Tables · citext · GIST"]
  API -->|"Presigned URLs"| Storage
  API -->|"HTTPS API"| Email["Resend Email<br/>Auth & Invitations"]
  API -->|"repository_dispatch"| Worker["GitHub Actions Runner<br/>apps/worker · rasterio · numpy · Pillow"]

  Worker -->|"FOR UPDATE SKIP LOCKED"| DB
  Worker -->|"Clipped WebP & ZIPs"| Storage
  Worker -->|"provider_circuits + cache"| Providers["Open Scientific APIs<br/>Planetary Computer STAC · Open-Meteo<br/>NASA POWER · ISRIC SoilGrids v2.0"]
```

### Asynchronous Enrichment & Export Lifecycle

Parcel creation and boundary imports return in `< 500 ms` after PostGIS validation; heavy geospatial and upstream API tasks execute asynchronously without blocking the `512 MB` API process:

```mermaid
sequenceDiagram
  autonumber
  participant Browser as Browser Client
  participant API as FastAPI Control Plane
  participant DB as PostGIS + Jobs Queue
  participant Worker as Worker Container / GH Runner
  participant S3 as SeaweedFS / R2 / Neon S3

  Browser->>API: POST /api/v1/farms/{farm_id}/parcels (or /exports)
  API->>DB: Validate ST_IsValid + insert parcel + enqueue deduped job
  API-->>Browser: 201 Created (parcel + queued job IDs)
  API->>Worker: JobDispatcher (postgres_poll or repository_dispatch)
  Worker->>DB: Claim job (FOR UPDATE SKIP LOCKED) + check provider_circuits
  Worker->>Worker: SCL cloud mask, FAO-56, SoilGrids, or CSV/GeoJSON bundle
  Worker->>S3: Upload clipped EPSG:3857 RGBA WebP or SHA-256 export bundle
  Worker->>DB: Persist index_summaries / raster_assets / job succeeded
  Browser->>API: Poll job status or receive WS notification
  API-->>Browser: Short-lived presigned S3 GET URL
  Browser->>S3: Fetch WebP overlay or export directly from Object Storage
```

### Cloud Infrastructure Breakdown & Operational Safeguards

| Layer | `$0` Cloud Service | Local Docker Equivalent | Operational Safeguard |
|---|---|---|---|
| **Web Frontend** | Cloudflare Workers (`@opennextjs/cloudflare`) | Next.js 16 container (`:3000`) | `wrangler.jsonc` with `nodejs_compat` and `ASSETS` binding; `images: { unoptimized: true }` |
| **Control Plane & WS** | Render Free Web Service (`512 MB`, `--workers 1`) | FastAPI Uvicorn (`:8000`) | Zero `rasterio`/`numpy`/`pillow`/`pyproj`/`pandas` deps; single worker keeps in-memory `WebSocketBroker` consistent; visibility-aware WS pause protects free hours |
| **Database** | Neon Postgres 18 (`PostGIS` + `citext`) | `postgis/postgis:18-3.7` (`:5432`) | Pooled `-pooler` `DATABASE_URL` for runtime; direct `DATABASE_DIRECT_URL` for Alembic DDL migrations |
| **Object Storage** | Neon Object Storage or Cloudflare R2 | SeaweedFS (`chrislusf/seaweedfs`, `:8333`) | `S3_FORCE_PATH_STYLE=true`, zero `x-amz-acl` headers (prevents `501 NotImplemented`), direct client presigned transfers |
| **Async Worker** | GitHub Actions (`worker-drain.yml`) | Python `loamgrid_worker` loop | `repository_dispatch` (`loamgrid-job-queued`) + 15-min cron drain; Postgres `provider_circuits` + `provider_rate_windows` + `provider_cache` |
| **Transactional Email** | Resend HTTPS API (`EMAIL_PROVIDER=resend`) | Mailpit SMTP (`:1025`, UI `:8025`) | Scanner-safe preview before token consumption on cooperative invites and email verification |

---

## Scientific Engines & Methodology Reference

Every formula below is registered in [`apps/api/src/loamgrid_api/routers/methodology.py`](apps/api/src/loamgrid_api/routers/methodology.py) (`GET /api/v1/methodology`) and implemented as pure stdlib Python in `packages/loamgrid_core` (or `rasterio`/`numpy` inside `apps/worker` for remote sensing):

| Domain | `method_version` | Formula / Core Rule | Native Resolution & Disclosure |
|---|---|---|---|
| **Geodesy & Topology** | PostGIS 18 | `ST_IsValid`, geodesic `ST_Area(geography)`, centroid UTM perimeter, `ST_PointOnSurface` | Exact WGS84 (`EPSG:4326`) storage; invalid rings/bowties return `400 invalid_geometry` |
| **NDVI** | `ndvi-scl-v1.0.0` | `(B08 - B04) / (B08 + B04)` | `10 m` native NIR & Red; PB 04.00+ `-1000` DN offset applied |
| **NDMI (Canopy Water)** | `ndmi-scl-v1.0.0` | `(B08 - B11) / (B08 + B11)` | **`20 m` native** SWIR `B11` bilinearly resampled to `10 m`; never labeled `NDWI` |
| **NDWI (Open Water)** | `ndwi-scl-v1.0.0` | `(B03 - B08) / (B03 + B08)` | `10 m` native; reserved strictly for open water bodies |
| **EVI** | `evi-scl-v1.0.0` | `2.5 * (B08 - B04) / (B08 + 6*B04 - 7.5*B02 + 1)` | `10 m` native surface reflectance clipped to `[0, 1]` |
| **NDRE** | `ndre-scl-v1.0.0` | `(B08 - B05) / (B08 + B05)` | **`20 m` native** Red-Edge `B05` bilinearly resampled to `10 m` |
| **SCL Cloud Mask** | `scl-mask-v1.0` | Excludes SCL `{0, 1, 3, 8, 9, 10, 11}`; `valid_pixel_fraction >= 0.50` | `20 m` nearest-neighbor; failing scenes gate to `UNAVAILABLE` with zero raster uploads |
| **Spectral Change** | `spectral-change-screen-v1.0` | `NDMI <= -0.08`, `NDVI <= -0.10`, `NDRE <= -0.08` within 45 days | `PROVISIONAL` screening across consecutive ready passes; skips cloudy scenes |
| **FAO-56 Reference ET₀** | `fao56-pm-v1.0` | FAO-56 Penman-Monteith (`G = 0`, 10 m-to-2 m wind adjustment Eq. 47) | Verified against Allen et al. (1998) Example 18; `reanalysis` / `forecast` |
| **FAO-56 Water Balance** | `fao56-water-balance-v1.0` | `ETc = Kc * ET0`; `Dr,i = Dr,i-1 - (P_eff + I) + ETc` | `INSUFFICIENT_INPUTS` if `sowing_date` or `crop_preset` missing (default TAW 100 mm) |
| **Growing Degree Days** | `gdd-capped-v1.0` | `max(0, ((min(Tmax, Tupper) + max(Tmin, Tbase)) / 2) - Tbase)` | Tracks `missing_days` explicitly without zero-filling gaps |
| **Spray & Workability** | `spray-delta-t-v1.0` | `Delta-T = T - Tw(T, RH)` via Stull (2011) wet-bulb equation | Go: wind `<= 15 km/h`, gusts `<= 22 km/h`, `2 <= Delta-T <= 8 °C` (`11 km` Open-Meteo) |
| **Disease Screening** | `disease-screen-v1.0` | Foliar humidity (`RH >= 85%`, `15–28 °C`) & 48h rain-splash (`>= 10 mm`, `12–26 °C`) | Strictly `PROVISIONAL` weather-favorability screening; never a clinical diagnosis |
| **SoilGrids v2.0** | `soilgrids-v2-parse-v1.0` | `conventional = mapped_value / d_factor` (6 depths `0-5` to `100-200 cm`) | `250 m` `global_model` (`Q0.05`/`Q0.50`/`Q0.95`), `<= 5 calls/min`, 90d cache, non-moisture |
| **Nutrient Balance** | `partial-nutrient-balance-v1.0` | `Net_Balance = applied_kg_ha - (target_yield_t_ha * coeff)` | IPNI / FAO Bulletin 16 N/P₂O₅/K₂O removal baselines; legume N₂ fixation disclosed |
| **Telemetry Ingest** | `telemetry-ingest-v1.0` | `ST_DWithin(..., 50.0 m)`, SI unit bounds, UTC skew `<= 5 min` | `OBSERVED` hardware telemetry via SHA-256 device credentials; idempotent upserts |
| **Virtual Simulator** | `virtual-sensor-sim-v1.0` | Deterministic `drought`, `rain`, `irrigation` physical profiles | Strictly `data_kind="simulated"` (`SYNTHETIC`), never mixed with observed telemetry |
| **Research Exports** | `research-export-v1.0` | RFC 7946 GeoJSON, CSV ZIP, JSON + SHA-256 + CSV formula neutralization | Neutralizes `'=`, `'+`, `'@`, `'\t`, `'\r`, non-numeric `'-` while keeping negative floats intact |

---

## Interactive End-to-End Walkthroughs

<details>
<summary><strong>Walkthrough A — Zero-Login Public Demo (2 minutes)</strong></summary>

1. Start the local stack (or open your deployed `/demo` route) and navigate to `http://localhost:3000/demo` — no account or login is required.
2. Select **North Block** (`18.40 ha`, Winter Wheat) or **South Terrace** (`12.10 ha`, Soybean) to inspect parcel metadata, geodesic area, and centroid coordinates.
3. Click any **Method** button on a card to open `ProvenancePopover` and inspect its `source_identifier`, UTC `observed_at`, `method_version`, `spatial_resolution_m`, and `advisory_boundary_note`.
4. Switch to the **Satellite & Cloud** tab to compare a clear Sentinel-2 pass (`92.0%` valid pixels) against a cloud-masked `UNAVAILABLE` pass, and inspect an `INSUFFICIENT INPUTS` water-balance state listing exact missing inputs.
5. Press `M` at any time (or `Esc` to close) to open the global `MethodologyDrawer` backed by `GET /api/v1/methodology`.

</details>

<details>
<summary><strong>Walkthrough B — Farmer Flow: Under-60s Parcel to Satellite Overlay &amp; Spray Windows</strong></summary>

1. Sign up at `http://localhost:3000/signup`, open the verification link in Mailpit (`http://localhost:8025`), and sign in at `/login`.
2. Click **Create farm** on `/app` to create a farm workspace (automatically assigning `admin` role and `farm_quotas`).
3. On `/app/farms/[farmId]`, press `D` to draw a polygon directly on the MapLibre canvas (or click **Import GeoJSON** to upload a `FeatureCollection`), and press `F` to add permanent farm features (e.g., `borewell`, `pump_house`).
4. Open the **Seasons** tab -> **Add season** -> select `Winter Wheat` (FAO-56 Table 12 preset) and set a sowing date; FAO-56 water balance and GDD recompute immediately once weather data lands.
5. Open the **Weather** tab to inspect 48-hour Stull Delta-T **Go / Caution / Avoid** spray windows, then switch to the **Satellite** tab and press `[` / `]` to step chronologically across Sentinel-2 passes and `20 m` NDMI/NDRE overlays.

</details>

<details>
<summary><strong>Walkthrough C — Agronomist Flow: Cooperative Invite, Lab Soil CSV &amp; Live WebSockets</strong></summary>

1. Open **Members** (`/app/settings/members`), enter a collaborator email, select role `agronomist` (or `researcher` / `farmer`), and send a single-use cooperative invitation; accept via `/invitations/accept?token=...` from Mailpit.
2. Select a parcel -> open the **Soil** tab -> click **Import CSV** and paste geo-tagged soil sample rows (`sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph,organic_carbon_pct`).
3. Click **Validate CSV (Dry Run)** to verify physical bounds (e.g., `pH` range) and PostGIS `ST_DWithin(..., 50.0 m)` proximity before clicking **Import verified samples** — `MEASURED` pins render directly on the map alongside `ESTIMATED` 250 m SoilGrids horizons without blending.
4. Open the **Sensors & IoT** tab -> **Add device** -> choose **Virtual Simulator Node**, then trigger a `drought`, `rain`, or `irrigation` scenario (`SYNTHETIC`) and watch live `WS /api/v1/ws` updates stream into `TelemetryChartCard` (pausing cleanly when the browser tab is hidden).

</details>

<details>
<summary><strong>Walkthrough D — Researcher Flow: Provenance-Complete Exports (<code>/app/research</code>)</strong></summary>

1. Navigate to `/app/research` from the left navigation rail (`Research` icon).
2. Select **All active parcels** (or specific parcels), select scientific domains (`Parcels & Geometry`, `Weather Daily Series`, `FAO-56 Water Balance`, `SoilGrids 250 m Baseline`, `Verified Lab Soil Results`, `Sentinel-2 Index Summaries`, `Observed Hardware Telemetry`), and verify **Include Virtual Simulator Telemetry (`SYNTHETIC`)** remains unchecked by default.
3. Choose **CSV Research Bundle (`.zip`)** and click **Generate provenance export** (`POST /api/v1/exports`).
4. Once `apps/worker` finishes and marks the row `Succeeded`, click **Download** to fetch the archive directly from Object Storage via a presigned URL, inspect `provenance_manifest.json` + `ATTRIBUTIONS.txt`, and verify the displayed SHA-256 checksum.
5. Repeat with **GeoJSON (`.geojson`)** and opt-in `SYNTHETIC` telemetry to load RFC 7946 parcel geometries and geo-tagged features directly in QGIS.

</details>

---

## Monorepo Structure

```text
LoamGrid/
├── apps/
│   ├── api/                 # Featherweight FastAPI control plane (64 REST paths + WS, 10 Alembic migrations)
│   ├── web/                 # Next.js 16 App Router daylight UI, MapLibre GL JS, ECharts, OpenNext CF config
│   └── worker/              # Isolated geospatial worker (rasterio, numpy, Pillow, pyproj, STAC/FAO-56/exports)
├── packages/
│   ├── contracts/           # Committed OpenAPI 3.1 schema (openapi.json) synced with TypeScript types
│   └── loamgrid_core/       # Shared SQLAlchemy 2/PostGIS models, ProvenanceEnvelope, 4 adapters, stdlib engines
├── infra/
│   ├── docker-compose.yml   # 6-service local stack: PostGIS 18, SeaweedFS, Mailpit, API, Worker, Web
│   └── seaweedfs/           # Local S3 bucket & credential bootstrap config
├── scripts/
│   ├── check.ps1 / .sh      # Unified lint, mypy, pytest, OpenAPI/TS drift check, vitest, eslint, next build
│   ├── preflight_release1.py# Repo audit & strict-cloud Release 1 verifier
│   └── sync_contracts.*     # OpenAPI -> TypeScript contract regeneration
├── tests/unit/              # Cross-package unit tests (adapters, config, provenance, preflight)
├── docs/
│   ├── adr/                 # Architecture Decision Records (0001-dual-target-zero-cost-stack.md)
│   ├── assets/screenshots/  # Verified daylight screenshots rendered in README
│   ├── brand/               # Clean-room Apache-2.0 SVG marks & wordmark
│   ├── ARCHITECTURE.md      # Canonical architecture, API, and schema specification
│   ├── BRAND_AND_UI.md      # Daylight tokens, cartography, and UI QA specification
│   ├── DEPLOYMENT.md        # Step-by-step $0 cloud provisioning guide
│   ├── PHASE_TRACKER.md     # 20-phase roadmap across Releases 1, 2, and 3
│   └── PROVENANCE_CONTRACT.md
├── .github/workflows/       # ci.yml, worker-drain.yml, migrate-neon.yml, deploy-web-cloudflare.yml
├── render.yaml              # Render Free 512 MB API service blueprint
├── LICENSE                  # Apache License, Version 2.0
└── NOTICE                   # Mandatory external scientific dataset attributions
```

---

## Local Development Quickstart (Docker Compose)

### Prerequisites
- Docker Desktop (or Docker Engine + Compose v2)
- Optional for running local test suites / contract sync outside containers: Python `3.12+` and Node.js `22+` / `24 LTS`

### 1. Boot the 6-Service Local Stack

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
docker compose -f infra/docker-compose.yml up -d --build
docker compose -f infra/docker-compose.yml ps
```

**macOS / Linux (bash):**
```bash
cp .env.example .env
docker compose -f infra/docker-compose.yml up -d --build
docker compose -f infra/docker-compose.yml ps
```

### 2. Local Service URLs

| Service | Local URL | Purpose |
|---|---|---|
| **Web Workspace & Demo** | `http://localhost:3000` | Light editorial landing page, `/demo` sandbox, `/app` workspace |
| **FastAPI & OpenAPI Docs** | `http://localhost:8000/docs` | Interactive Swagger UI & `/api/v1/health` status check |
| **Mailpit Web Inbox** | `http://localhost:8025` | Captures all local signup verification, password reset, and invite emails |
| **SeaweedFS S3 Endpoint** | `http://localhost:8333` | Local Apache-2.0 S3-compatible storage for WebP rasters & export ZIPs |
| **PostGIS 18** | `localhost:5432` | PostgreSQL 18 + PostGIS 3.7 (`loamgrid` / `loamgrid`) |

### 3. Useful Worker & Contract Commands

```bash
# Run a one-shot worker drain locally (drains queued jobs and exits)
python -m loamgrid_worker.cli run-once --drain --max-jobs 50

# Regenerate OpenAPI JSON + TypeScript client after API schema changes
./scripts/sync_contracts.sh   # or .\scripts\sync_contracts.ps1 on Windows
```

---

## Security, Multi-Tenancy & Automated Quality Gates

### Implemented Security & Isolation Controls

| Control | Mechanism in Codebase |
|---|---|
| **Password & Session Auth** | Argon2id (`argon2-cffi`), short-lived JWT access tokens, rotating `HttpOnly` refresh cookie (`loamgrid_refresh`) with `token_family_id` reuse revocation |
| **CSRF & Proxy Hardening** | Origin + `X-LoamGrid-CSRF` header validation; strict `CORS_ALLOW_ORIGINS` (wildcard `*` rejected); `--proxy-headers` with `TRUST_PROXY_HEADERS` toggle |
| **Centralized BOLA & Quotas** | `authorize_farm_access()` / `require_farm_permission()` verify `farm_memberships` (`admin`, `farmer`, `agronomist`, `researcher`) on every farm-scoped route + `farm_quotas` caps (`25` parcels, `10,000 ha`, `250 MB` storage default) |
| **WebSocket Security** | 2-step 60-second single-use tickets (`POST /api/v1/ws/ticket` -> `WS /api/v1/ws`), Origin check, pre-accept ticket consumption, per-topic BOLA check, live session revocation |
| **Hardware Telemetry Ingest** | `POST /api/v1/telemetry/ingest` authenticates `X-Device-Code` + `X-Device-Secret` via SHA-256 `credential_hash`, bounded payload (`256 KB`), and UTC skew validation (`<= 5 min`) |
| **Export & Input Hygiene** | Pydantic v2 `ConfigDict(extra="forbid")` on all request bodies; CSV formula-prefix neutralization (`'=`, `'+`, `'@`, `'\t`, `'\r`, non-numeric `'-`) |

### Automated Quality & Test Suites

Run the full CI gate locally before pushing:

```powershell
# Windows PowerShell (ruff + mypy + pytest + OpenAPI/TS drift + vitest + tsc + eslint + next build)
.\scripts\check.ps1

# Repo hygiene audit (checks zero heavy deps in core/api, light-mode-only CSS, NOTICE credits)
python scripts/preflight_release1.py --mode repo-audit
```

```bash
# macOS / Linux
./scripts/check.sh
python3 scripts/preflight_release1.py --mode repo-audit
```

Granular test commands:

```bash
# Python unit, API security/BOLA/migration, and worker scientific fixture tests
pytest tests/unit apps/api/tests apps/worker/tests -v

# Frontend unit & WCAG 2.1 AA contrast / anti-slop tests
npm --prefix apps/web run test

# 4-viewport Playwright layout smoke suite (1440x900, 1280x800, 768x1024, 390x844)
npm --prefix apps/web run test:e2e:smoke

# Live Docker stack Playwright domain suites (auth, farms, parcels, enrichment, weather, soil, satellite, telemetry, research)
npm --prefix apps/web run test:e2e:auth
npm --prefix apps/web run test:e2e:farms
npm --prefix apps/web run test:e2e:parcels
npm --prefix apps/web run test:e2e:enrichment
npm --prefix apps/web run test:e2e:weather
npm --prefix apps/web run test:e2e:soil
npm --prefix apps/web run test:e2e:satellite
npm --prefix apps/web run test:e2e:telemetry
npm --prefix apps/web run test:e2e:research

# Re-capture README daylight screenshots against running local stack
npm --prefix apps/web run screenshots:readme
```

---

## `$0` Cloud Production Deployment

LoamGrid deploys without code changes across six free-tier services using the configurations already committed in this repository (see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for exact secret names and CORS setup):

1. **Neon Postgres:** Provision a PostGIS-enabled database, set `DATABASE_DIRECT_URL` in GitHub Secrets, and trigger `.github/workflows/migrate-neon.yml` (`confirm: MIGRATE`) to apply all 10 Alembic revisions (`0001`–`0010`).
2. **Object Storage (R2 or Neon S3):** Create a bucket with CORS allowing `GET`, `PUT`, `HEAD` from your web origin and `S3_FORCE_PATH_STYLE=true`.
3. **Resend Email:** Verify a sending domain and configure `EMAIL_PROVIDER=resend` + `RESEND_API_KEY`.
4. **Render Free API:** Import [`render.yaml`](render.yaml) (`apps/api/Dockerfile`, `healthCheckPath: /api/v1/health`, `--workers 1`) and populate environment secrets (`DATABASE_URL`, S3, `JWT_SECRET_KEY`, `GITHUB_DISPATCH_TOKEN`, `WEB_BASE_URL`, `CORS_ALLOW_ORIGINS`).
5. **GitHub Actions Worker:** Configure repository secrets for `.github/workflows/worker-drain.yml` (runs on `repository_dispatch` `loamgrid-job-queued` and every 15 minutes).
6. **Cloudflare Workers Web:** Set `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, and `NEXT_PUBLIC_API_BASE_URL`, then deploy via `.github/workflows/deploy-web-cloudflare.yml` (`apps/web/wrangler.jsonc`), and validate with:
   ```bash
   python scripts/preflight_release1.py --mode strict-cloud --env-file .env.prod
   ```

---

## Roadmap (`Release 1.0.0` Shipped vs. `Release 2` Planned)

See [`docs/PHASE_TRACKER.md`](docs/PHASE_TRACKER.md) for full phase exit gates.

| Phase | Milestone / Scope | Status |
|---|---|---|
| **Phases 1–3** | Clean-room governance, monorepo & 4 adapters, daylight design tokens & `ProvenanceEnvelope` UI | **Shipped (`v1.0.0`)** |
| **Phases 4–6** | Argon2id auth, `/demo`, 4-role multi-farm RBAC, cooperative invites, PostGIS parcels, features & seasons | **Shipped (`v1.0.0`)** |
| **Phases 7–8** | Durable `jobs` queue + circuits, Open-Meteo + NASA POWER, Delta-T spray windows, FAO-56 water balance & GDD | **Shipped (`v1.0.0`)** |
| **Phases 9–11** | ISRIC SoilGrids v2.0 vs. dry-run lab CSV, Sentinel-2 L2A SCL + WebP overlays, IoT simulator & `WS /api/v1/ws` | **Shipped (`v1.0.0`)** |
| **Phase 15A** | `/app/research` provenance-complete async exports (`GeoJSON`, formula-safe `CSV` ZIP, `JSON`, SHA-256) | **Shipped (`v1.0.0`)** |
| **Phase 12** | Offline-capable mobile scouting PWA (`field_events`, IndexedDB sync queue, EXIF-stripped attachments) | **Planned (Release 2)** |
| **Phase 13** | Controlled `input_catalog` (PHI/REI), `inventory_lots` stock deduction, `cost_items`, `harvests` & economics | **Planned (Release 2)** |
| **Phase 14** | Persistent threshold `advisories`, `field_tasks` delegation, and weekly digest notifications | **Planned (Release 2)** |
| **Phase 15B** | `parcel_calibrations` ($K_c$/AWC/GDD residual RMSE) & optional non-diagnostic educational leaf gallery | **Planned (Release 2)** |
| **Phases 16–20** | Hardened public production polish, GDPR/DPDP self-service erasure, WCAG AA & VPS `compose.prod.yml` pack | **Planned (Release 3)** |

---

## Data Sources, Scientific Citations & Attributions

External datasets retain their respective licenses and are **not** relicensed under Apache-2.0. Full legal terms are documented in [`NOTICE`](NOTICE):

| Provider / Reference | Required Attribution & Scope | License / Terms |
|---|---|---|
| **Copernicus Sentinel-2 L2A** *(Microsoft Planetary Computer STAC)* | *"Contains modified Copernicus Sentinel data [2026]."* EU, ESA, and Copernicus do not endorse LoamGrid or derivative products. | Copernicus Sentinel Data Policy (open access) |
| **Open-Meteo** | *"Weather data by Open-Meteo.com"* — hosted free API is **strictly non-commercial**; commercial deployments must obtain a paid plan or self-host. | CC BY 4.0 |
| **NASA POWER** | *"NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program."* | Public domain / U.S. Gov (acknowledgment required) |
| **ISRIC SoilGrids v2.0** | *"SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021)."* 250 m modeled predictions; never presented as field lab assays or live soil moisture. | CC BY 4.0 |
| **OpenStreetMap & EOxCloudless 2025** | *"© OpenStreetMap contributors"* (`ODbL v1.0`). Default satellite toggle uses EOxCloudless (`s2maps.eu`, `CC BY-NC-SA 4.0`); commercial deployments must swap `NEXT_PUBLIC_SATELLITE_TILES_URL`. | ODbL v1.0 / CC BY-NC-SA 4.0 |
| **FAO-56 & Stull (2011)** | Allen et al. (1998), *Crop evapotranspiration — FAO Irrigation and Drainage Paper No. 56*; Stull (2011), *Wet-Bulb Temperature from Relative Humidity and Air Temperature*, J. Appl. Meteor. Climatol. | Scientific citation |

---

## Contributing, Documentation Index & License

| Document | Contents |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Dual-target architecture, database model design, API contracts, error codes, and UI sitemap |
| [`docs/PROVENANCE_CONTRACT.md`](docs/PROVENANCE_CONTRACT.md) | Canonical `DataKind`, `EpistemicBadge`, and `ProvenanceEnvelope` specification |
| [`docs/BRAND_AND_UI.md`](docs/BRAND_AND_UI.md) | Daylight CSS tokens (`#F7F8F5` / `#155734`), 12-color palette, typography, and SVG brand guide |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Step-by-step Neon, R2/Neon S3, Resend, Render, GitHub Actions, and Cloudflare Workers setup |
| [`docs/PHASE_TRACKER.md`](docs/PHASE_TRACKER.md) | Detailed checklist across all 20 phases |
| [`docs/adr/0001-dual-target-zero-cost-stack.md`](docs/adr/0001-dual-target-zero-cost-stack.md) | Technical ADR for Neon PostGIS, worker offloading, Apache-2.0, and daylight UI |
| [`AGENTS.md`](AGENTS.md) | Engineering, scientific integrity, and clean-room governance rules |
| [`NOTICE`](NOTICE) | Complete third-party open-data notices and commercial deployment disclosures |

**License:** [Apache License, Version 2.0](LICENSE) (`Copyright 2026 Om Bhalodiya`).  
**Author & Maintainer:** Om Bhalodiya ([@ombhalodiya21](https://github.com/ombhalodiya21)).
