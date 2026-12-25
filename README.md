<div align="center">

<img src="docs/brand/loamgrid-mark.svg" alt="LoamGrid parcel mark" width="64" height="64" />

<h1>LoamGrid</h1>

<p>
  <strong>Open-source, map-first agricultural intelligence built on epistemic honesty, provenance transparency, and a $0 cloud architecture.</strong>
</p>

<p>
  <a href="https://loamgrid-web.loamgrid.workers.dev/demo"><strong>Try Public Demo (No Login)</strong></a>
  &nbsp;&middot;&nbsp;
  <a href="https://loamgrid-web.loamgrid.workers.dev">Live App</a>
  &nbsp;&middot;&nbsp;
  <a href="https://loamgrid-api.onrender.com/api/v1/health">API Health</a>
  &nbsp;&middot;&nbsp;
  <a href="#system-architecture-and-zero-cost-cloud-stack">Architecture</a>
  &nbsp;&middot;&nbsp;
  <a href="docs/PROVENANCE_CONTRACT.md">Provenance Contract</a>
  &nbsp;&middot;&nbsp;
  <a href="docs/DEPLOYMENT.md">Deployment Guide</a>
  &nbsp;&middot;&nbsp;
  <a href="https://github.com/ombhalodiya21/LoamGrid/issues">Report Issue</a>
</p>

<p>
  <a href="https://github.com/ombhalodiya21/LoamGrid/releases"><img src="https://img.shields.io/badge/release-v1.0.0-155734?style=flat" alt="Release v1.0.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-155734?style=flat" alt="License: Apache-2.0" /></a>
  <a href=".github/workflows/ci.yml"><img src="https://github.com/ombhalodiya21/LoamGrid/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
  <img src="https://img.shields.io/badge/python-3.12-3776AB?style=flat&logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/next.js-16-141C16?style=flat&logo=nextdotjs&logoColor=white" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/postgis-18-336791?style=flat&logo=postgresql&logoColor=white" alt="PostGIS 18" />
  <img src="https://img.shields.io/badge/ui-daylight%20light%20mode-1DB954?style=flat" alt="Daylight Light Mode UI" />
</p>

</div>

---

LoamGrid unites parcel geometry, permanent farm infrastructure, Sentinel-2 L2A satellite observations, agro-weather, soil baselines, sensor telemetry, and provenance-complete research exports in a single daylight-readable workspace. Every scientific output exposes its **source, UTC timestamp, formula version, native spatial resolution, and uncertainty** so farmers, agronomists, and researchers can decide what to inspect or measure next in the field.

> [!IMPORTANT]
> **Decision-Support Boundary:** LoamGrid never presents satellite indices, 250 m soil predictions, FAO-56 water-balance estimates, or threshold screening rules as physical field measurements or clinical diagnoses. Modeled (`ESTIMATED`), measured (`MEASURED`), provisional (`PROVISIONAL`), and virtual (`SYNTHETIC`) streams remain strictly separated across database tables, API contracts, UI charts, and exports.

---

## Product Showcase

<p align="center">
  <img src="docs/assets/screenshots/03-living-map-satellite.png" alt="LoamGrid Living-Map workspace with Sentinel-2 NDMI 20 m overlay and pass timeline" width="100%" />
  <br />
  <em>Living-Map Workspace (<code>/app/farms/[farmId]</code>): PostGIS parcel polygons over OpenFreeMap Positron, clipped Sentinel-2 L2A NDMI WebP overlay, pass timeline with <code>0% valid / Cloudy / Unavailable</code> gating, and explicit 10 m vs. 20 m native resolution cards.</em>
</p>

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/assets/screenshots/02-public-demo-provenance.png"><img src="docs/assets/screenshots/02-public-demo-provenance.png" alt="Public Demo workspace with ProvenancePopover open" width="100%" /></a>
      <br />
      <strong>Zero-Login Public Demo (<code>/demo</code>)</strong> — Inspect seeded parcels, a <code>PROVISIONAL</code> screening rule, <code>ProvenancePopover</code> fields (source ID, UTC timestamps, <code>20 m</code> native resolution, <code>bilinear</code> resampling), and Copernicus attribution without signing in.
    </td>
    <td width="50%" valign="top">
      <a href="docs/assets/screenshots/04-weather-spray-fao56.png"><img src="docs/assets/screenshots/04-weather-spray-fao56.png" alt="Weather and Spray Workability timeline" width="100%" /></a>
      <br />
      <strong>Weather &amp; Spray Windows</strong> — Separated Open-Meteo 7-day forecast and ERA5/NASA POWER reanalysis alongside 48-hour Stull (2011) wet-bulb Delta-T spray workability windows (<code>Go</code> / <code>Caution</code> / <code>Avoid</code>) and FAO-56 water balance.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/assets/screenshots/05-soil-comparison.png"><img src="docs/assets/screenshots/05-soil-comparison.png" alt="Soil Depth-Profile Comparison keeping SoilGrids and lab results separate" width="100%" /></a>
      <br />
      <strong>Soil Intelligence (Non-Blended)</strong> — Geo-pinned physical lab assays (<code>MEASURED</code>, PostGIS 50 m proximity check) displayed alongside ISRIC SoilGrids v2.0 250 m predictions and <code>Q0.05</code>–<code>Q0.95</code> bounds (<code>ESTIMATED</code>) without ever averaging them.
    </td>
    <td width="50%" valign="top">
      <a href="docs/assets/screenshots/06-research-exports.png"><img src="docs/assets/screenshots/06-research-exports.png" alt="Research Export Builder and History with SHA-256 checksums" width="100%" /></a>
      <br />
      <strong>Research Exports (<code>/app/research</code>)</strong> — Async RFC 7946 GeoJSON, formula-safe CSV ZIP, and structured JSON bundles with <code>provenance_manifest.json</code>, SHA-256 checksums, embedded <code>NOTICE</code> citations, and opt-in-only <code>SYNTHETIC</code> isolation.
    </td>
  </tr>
</table>

<details>
<summary>Additional daylight views: Editorial Landing (<code>/</code>) and Responsive Mobile Demo (<code>390&times;844</code>)</summary>

| Desktop Landing (`1440x900`) | Mobile Public Demo (`390x844`) |
| :---: | :---: |
| <img src="docs/assets/screenshots/01-landing-daylight.png" alt="LoamGrid daylight landing page" width="100%" /> | <img src="docs/assets/screenshots/07-mobile-demo-daylight.png" alt="LoamGrid mobile public demo" width="280" /> |

</details>

---

## What Makes LoamGrid Different (The Epistemic Contract)

| Pillar | Implementation in LoamGrid |
|---|---|
| **1. Mandatory 4-Field Provenance (`ProvenanceEnvelope`)** | Every scientific API response and export bundle carries `source_name` / `source_identifier`, UTC `observed_at` and `retrieved_at`, versioned `method_name` / `method_version`, and structured `uncertainty` (`valid_pixel_fraction`, `missing_days`, `Q0.05`–`Q0.95` quantiles, and `spatial_resolution_m` / `resampling_method`). See [`docs/PROVENANCE_CONTRACT.md`](docs/PROVENANCE_CONTRACT.md). |
| **2. Strict Data Separation (`data_kind` & `epistemic_badge`)** | Seven mutually exclusive `data_kind` enums (`observed`, `forecast`, `reanalysis`, `satellite_derived`, `global_model`, `lab_measured`, `simulated`) map to six UI badges (`ESTIMATED`, `MEASURED`, `SYNTHETIC`, `PROVISIONAL`, `INSUFFICIENT_INPUTS`, `UNAVAILABLE`). Modeled SoilGrids baselines and lab assays never share a table or summary series; virtual simulator readings (`SYNTHETIC`) never mix with hardware telemetry (`MEASURED`). |
| **3. Honest Failure & Missing-Input States** | Sentinel-2 L2A passes below `0.50` `valid_pixel_fraction` after SCL masking gate strictly to `UNAVAILABLE` with zero raster uploads and zero temporal interpolation. Missing `sowing_date` or `crop_preset` returns `INSUFFICIENT_INPUTS` listing exact `missing_inputs` fields—never silent zeros or `NaN`. |
| **4. Featherweight `$0` Split Architecture** | Heavy geospatial/array packages (`rasterio`, `numpy`, `pillow`, `pyproj`) live exclusively in [`apps/worker`](apps/worker/pyproject.toml), never in [`loamgrid_core`](packages/loamgrid_core/pyproject.toml) or [`apps/api`](apps/api/pyproject.toml). Enforced automatically by [`scripts/preflight_release1.py`](scripts/preflight_release1.py) so the FastAPI service stays safely inside Render's 512 MB limit. |

---

## Shipped Capabilities by Persona (`Release 1.0.0`)

| Persona | Shipped Workflows in `v1.0.0` (Phases 1–11 + 15A) |
|---|---|
| **Farmers** | Draw parcel boundaries (`D`) or import GeoJSON in under 60 seconds with PostGIS topology validation (`ST_IsValid`, geodesic hectares, UTM perimeter); map permanent farm infrastructure (`F`: gates, pipes, drains, bore wells, sheds, tracks, hazards); manage multi-year crop rotations (`planned`, `active`, `harvested`, `archived`) from 8 seeded FAO-56 `crop_presets`; inspect 48-hour Delta-T spray workability windows, FAO-56 water balance, GDD phenology, and Sentinel-2 NDVI/NDMI/EVI/NDRE overlays (`[` / `]`). |
| **Agronomists & Cooperatives** | Manage multi-farm workspaces with 4-role centralized BOLA RBAC (`admin`, `farmer`, `agronomist`, `researcher`), atomic ownership transfer, and per-farm quotas; send single-use email-bound cooperative invitations; upload geo-tagged lab soil assays (`ST_DWithin` 50 m check) or validate bulk CSVs with `dry_run` preview; inspect partial N/P2O5/K2O nutrient balance; stream real device telemetry (`POST /api/v1/telemetry/ingest`) or deterministic virtual sensor scenarios (`drought`, `rain`, `irrigation`) over authenticated `WS /api/v1/ws`. |
| **Researchers & Students** | Explore the zero-login seeded Public Demo (`/demo` & `/api/v1/demo/workspace`); inspect live formulas and literature citations in the global Methodology drawer (`M` or `GET /api/v1/methodology`); generate async provenance-complete exports on `/app/research` in RFC 7946 `GeoJSON`, formula-safe `CSV ZIP`, or structured `JSON` complete with `provenance_manifest.json`, SHA-256 checksums, `ATTRIBUTIONS.txt`, and opt-in-only `SYNTHETIC` isolation. |

---

## System Architecture and Zero-Cost Cloud Stack

LoamGrid runs identically across local Docker Compose and the `$0` cloud topology through four dependency-injected infrastructure adapters in `packages/loamgrid_core/src/loamgrid_core/adapters/`: `StorageAdapter`, `JobDispatcher`, `RasterDeliveryAdapter`, and `EmailAdapter`.

```mermaid
flowchart LR
  Browser["Browser (MapLibre GL JS + Terra Draw + ECharts)"] -->|"HTTPS"| Web["Cloudflare Workers (apps/web via OpenNext)"]
  Browser -->|"HTTPS REST + Two-Step Ticket WS /api/v1/ws"| Api["Render Free 512 MB (apps/api, FastAPI --workers 1)"]
  Api -->|"Pooled SQL + PostGIS 18"| Db["Neon Postgres 18 (PostGIS + citext)"]
  Api -->|"S3v4 Path-Style Presigned URLs"| Storage["Neon Object Storage / Cloudflare R2 (S3)"]
  Api -->|"HTTPS API"| Email["Resend Transactional Email"]
  Api -->|"repository_dispatch (loamgrid-job-queued)"| Worker["GitHub Actions Runner (apps/worker: rasterio, numpy, Pillow, pyproj)"]
  Worker -->|"Direct SQL + FOR UPDATE SKIP LOCKED"| Db
  Worker -->|"Clipped EPSG:3857 WebP + COG + Export ZIPs"| Storage
  Worker -->|"Circuit Breaker + Rate Window + Provider Cache"| Providers["Open-Meteo, NASA POWER, ISRIC SoilGrids v2.0, Planetary Computer STAC"]
```

### Async Enrichment & Export Lifecycle

```mermaid
sequenceDiagram
  autonumber
  participant Browser as "Browser UI"
  participant API as "FastAPI API (Render)"
  participant DB as "Neon Postgres (PostGIS)"
  participant Worker as "GH Actions Worker"
  participant Ext as "STAC / Weather / SoilGrids + S3"

  Browser->>API: "POST /farms/{farm_id}/parcels or POST /exports"
  API->>DB: "Validate geometry, commit record, enqueue deduped job"
  API-->>Browser: "201/202 (< 500 ms) with job_id"
  API->>Worker: "POST repository_dispatch (loamgrid-job-queued)"
  Worker->>DB: "Claim job via FOR UPDATE SKIP LOCKED"
  Worker->>Ext: "Check provider_cache / rate window -> fetch & process COG/WebP or ZIP"
  Worker->>Ext: "Upload artifact to S3 (zero ACL, path-style)"
  Worker->>DB: "Persist scene/weather/soil/export metadata + SHA-256 & mark succeeded"
  Browser->>API: "Poll job status -> request presigned GET URL"
  API-->>Browser: "Short-lived presigned S3 URL (zero proxy through API)"
  Browser->>Ext: "Fetch WebP overlay or ZIP export directly from S3"
```

### `$0` Cloud Infrastructure Stack

| Layer | Provider | Role & Repo Manifest | Key Operational Safeguards |
|---|---|---|---|
| **Web Frontend** | Cloudflare Workers | Next.js 16 App Router via `@opennextjs/cloudflare` ([`apps/web/wrangler.jsonc`](apps/web/wrangler.jsonc), [`deploy-web-cloudflare.yml`](.github/workflows/deploy-web-cloudflare.yml)) | `nodejs_compat`, static `ASSETS` binding, `images: { unoptimized: true }`, built on `ubuntu-latest`. |
| **API & WebSockets** | Render Free (`512 MB`) | FastAPI control plane ([`render.yaml`](render.yaml), [`apps/api/Dockerfile`](apps/api/Dockerfile)) | `--workers 1 --proxy-headers`, zero `rasterio`/`numpy`/`pandas`, `SKIP_MIGRATIONS=true`, visibility-aware WS teardown protecting Render's 750h/mo. |
| **Database** | Neon Postgres 18 | Serverless PostGIS + `citext` ([`migrate-neon.yml`](.github/workflows/migrate-neon.yml)) | Pooled `DATABASE_URL` for API; direct `DATABASE_DIRECT_URL` for Alembic (`0001`–`0010`) and ephemeral worker drains. |
| **Object Storage** | Neon Object Storage or Cloudflare R2 | Clipped satellite WebPs/COGs & research ZIPs ([`storage.py`](packages/loamgrid_core/src/loamgrid_core/adapters/storage.py)) | Strict S3v4 `addressing_style: "path"`, zero `ACL` / `x-amz-acl` headers, browser CORS `GET`/`HEAD`, direct presigned downloads. |
| **Async Worker** | GitHub Actions | Geospatial & export runner ([`worker-drain.yml`](.github/workflows/worker-drain.yml)) | Triggered via `repository_dispatch`, `workflow_dispatch`, or `*/15 * * * *` cron; `GDAL_CACHEMAX=64`, HTTP-range COG clipping, stale-job recovery. |
| **Transactional Email** | Resend | Verification, password reset, and farm invites | `EMAIL_PROVIDER=resend` + `RESEND_API_KEY`; sandbox `onboarding@resend.dev` or verified custom domain. |

---

## Scientific Engines & Methodology Reference

All formulas, assumptions, and limitations below are served live by `GET /api/v1/methodology` ([`methodology.py`](apps/api/src/loamgrid_api/routers/methodology.py)) and accessible from any screen via the `M` shortcut.

| Domain | `method_version` | Governing Equation / Rule | Native Resolution & Resampling | Epistemic Badge |
|---|---|---|---|---|
| **Parcel Geodesy** | PostGIS 18 | `ST_IsValid`, geodesic `ST_Area(geography)`, centroid UTM zone perimeter, `ST_PointOnSurface` label point | Vector `EPSG:4326` | `MEASURED` |
| **NDVI** | `ndvi-scl-v1.0.0` | `(B08 - B04) / (B08 + B04)` (PB 04.00+ `-1000` DN offset applied) | `10 m` native (`B08`, `B04`) | `ESTIMATED` |
| **EVI** | `evi-scl-v1.0.0` | `2.5 * (B08 - B04) / (B08 + 6*B04 - 7.5*B02 + 1)` | `10 m` native (`B02`, `B04`, `B08`) | `ESTIMATED` |
| **NDMI (Canopy Water)** | `ndmi-scl-v1.0.0` | `(B08 - B11) / (B08 + B11)` — default canopy moisture index; never labeled NDWI | `20 m` native SWIR (`B11`), bilinear to `10 m` disclosed | `ESTIMATED` |
| **NDRE (Red-Edge)** | `ndre-scl-v1.0.0` | `(B08 - B05) / (B08 + B05)` | `20 m` native Red-Edge (`B05`), bilinear to `10 m` disclosed | `ESTIMATED` |
| **NDWI (Open Water)** | `ndwi-scl-v1.0.0` | `(B03 - B08) / (B03 + B08)` — reserved strictly for open water bodies | `10 m` native (`B03`, `B08`) | `ESTIMATED` |
| **SCL Cloud Gate** | `scl-mask-v1.0` | Excludes SCL `{0, 1, 3, 8, 9, 10, 11}`; gates `< 0.50` `valid_pixel_fraction` to `UNAVAILABLE` | `20 m` native, `nearest_neighbor` resampling only | `ESTIMATED` / `UNAVAILABLE` |
| **Spectral Change Screen** | `spectral-change-screen-v1.0` | `Delta = mean(t_curr) - mean(t_prev)` across consecutive SCL-ready passes (`<= 45` days) | `20 m` native (`NDMI`/`NDRE`) | `PROVISIONAL` |
| **Reference ET0** | `fao56-pm-v1.0` | FAO-56 Penman-Monteith daily `ET0` (verified against Allen et al. 1998 Example 18) | Gridded (`~11 km` Open-Meteo / `~50 km` NASA POWER) | `ESTIMATED` |
| **Water Balance** | `fao56-water-balance-v1.0` | `ETc = Kc * ET0`; `Dr,i = Dr,i-1 - (P_eff + I) + ETc` (requires `sowing_date` + `crop_preset`) | Parcel centroid grid | `ESTIMATED` / `INSUFFICIENT_INPUTS` |
| **Phenology (GDD)** | `gdd-capped-v1.0` | `max(0, ((min(Tmax, Tupper) + max(Tmin, Tbase)) / 2) - Tbase)` | Parcel centroid grid | `ESTIMATED` |
| **Spray Windows** | `spray-delta-t-v1.0` | Stull (2011) wet-bulb `Delta-T = T - Tw(T, RH)`; `Go` requires `2 <= Delta-T <= 8 C`, wind `<= 15 km/h` | `11000 m` Open-Meteo hourly NWP | `ESTIMATED` |
| **Disease Screening** | `disease-screen-v1.0` | Hourly foliar humidity (`RH >= 85%`, `15–28 C`) and 48h rain-splash (`>= 10 mm`, `12–26 C`) | `11000 m` Open-Meteo 72h forecast | `PROVISIONAL` |
| **SoilGrids Baseline** | `soilgrids-v2-parse-v1.0` | `value = mapped_value / d_factor` across 6 depths (`0–5` to `100–200 cm`) + `Q0.05`/`Q0.50`/`Q0.95`; `<= 5 calls/min` | `250 m` global model (non-moisture) | `ESTIMATED` |
| **Nutrient Balance** | `partial-nutrient-balance-v1.0` | `Net = applied_kg_ha - (target_yield_t_ha * removal_coeff)` (IPNI/FAO Bulletin 16) | Parcel crop season inputs | `ESTIMATED` / `INSUFFICIENT_INPUTS` |
| **Telemetry Ingest** | `telemetry-ingest-v1.0` | PostGIS `ST_DWithin(50.0 m)`, SI scalar bounds across 7 channels, `<= 5 min` clock skew, SHA-256 device secret | Point measurement | `MEASURED` |
| **Virtual Sensor Sim** | `virtual-sensor-sim-v1.0` | Deterministic `drought`, `rain`, and `irrigation` physical profiles isolated as `simulated` | Virtual node | `SYNTHETIC` |
| **Research Exports** | `research-export-v1.0` | RFC 7946 GeoJSON, formula-safe CSV ZIP, JSON + `provenance_manifest.json` + SHA-256 + `ATTRIBUTIONS.txt` | Preserves per-domain native resolution | `MEASURED` / `ESTIMATED` / `SYNTHETIC` |

---

## Interactive End-to-End Walkthroughs

<details>
<summary><strong>Walkthrough A — Zero-Login Public Demo (2 minutes)</strong></summary>

1. Open [https://loamgrid-web.loamgrid.workers.dev/demo](https://loamgrid-web.loamgrid.workers.dev/demo) (backed by `GET /api/v1/demo/workspace`).
2. Switch between the two seeded parcels (**North Block** and **South Terrace**).
3. Click any **Method** button or epistemic badge (`ESTIMATED`, `MEASURED`, `PROVISIONAL`) to open `ProvenancePopover` and inspect source IDs, UTC observation/retrieval timestamps, `20 m` native resolution disclosures, and Copernicus citations.
4. Inspect the Satellite & Cloud card to see a cloud-masked Sentinel-2 pass flagged explicitly as `UNAVAILABLE` with its `valid_pixel_fraction`, and check an unconfigured crop metric displaying `INSUFFICIENT_INPUTS` with exact missing fields instead of silent zeros.
5. Press `M` (or click **Methodology**) to inspect the full live formula registry.

</details>

<details>
<summary><strong>Walkthrough B — Farmer Flow: Under-60s Parcel to Satellite Overlay &amp; Spray Windows</strong></summary>

1. Sign up on `/signup` (or log in locally via Mailpit at `http://localhost:8025` for verification tokens) and create a farm workspace.
2. Inside `/app/farms/[farmId]`, press `D` to draw a polygon directly on the MapLibre canvas (or click **Import GeoJSON**) and save—PostGIS validates topology, computes geodesic area in `ha`, and enqueues non-blocking `enrichment.weather_sync`, `enrichment.soil_baseline`, and `enrichment.satellite_discovery` jobs.
3. Press `F` to add a permanent farm feature (for example, a bore well `Point`, irrigation pipe `LineString`, or hazard zone `Polygon`).
4. Add a **Winter Wheat** season with an explicit `sowing_date` from the 8 seeded FAO-56 `crop_presets`.
5. Open the **Weather** tab to inspect 48-hour Stull Delta-T spray workability windows (`Go` / `Caution` / `Avoid`), FAO-56 water balance (`ETc`, root-zone depletion), and GDD accumulation.
6. Open the **Satellite** tab and press `[` / `]` to step through Sentinel-2 L2A passes, toggle the clipped `EPSG:3857` RGBA WebP overlay (`NDVI`, `NDMI`, `EVI`, `NDRE`), and check native `10 m` vs. `20 m` disclosures.

</details>

<details>
<summary><strong>Walkthrough C — Agronomist Flow: Cooperative Invite, Lab Soil CSV &amp; Live WebSockets</strong></summary>

1. Open **Members** (`/app/settings/members`) and send a role-scoped cooperative invitation (`agronomist` or `researcher`); the recipient accepts via the scanner-safe `/invitations/accept` route.
2. In the parcel **Soil** tab, download the template from `GET /api/v1/soil/lab-csv-template`, upload a lab soil CSV using **Dry Run** (`POST /api/v1/parcels/{parcel_id}/soil/samples/import-csv`) to preview row-level PostGIS `ST_DWithin(50 m)` and range checks, then commit the import.
3. Compare the `MEASURED` lab pins and depth-aligned deltas against `ESTIMATED` ISRIC SoilGrids v2.0 `Q0.05`–`Q0.95` baselines without blending the two datasets.
4. Open the **Sensors & IoT** tab, create a `virtual_node` device, and run a deterministic `drought`, `rain`, or `irrigation` simulation (`POST /api/v1/devices/{device_id}/simulate`) to watch live `SYNTHETIC` readings stream over the 2-step ticket-authenticated WebSocket (`POST /api/v1/ws/ticket` -> `WS /api/v1/ws`).

</details>

<details>
<summary><strong>Walkthrough D — Researcher Flow: Provenance-Complete Exports (<code>/app/research</code>)</strong></summary>

1. Navigate to `/app/research` from the left navigation rail.
2. Select parcel scope, optional date range, and scientific domains (`Parcels & Geometry`, `Weather Daily Series`, `FAO-56 Water Balance`, `SoilGrids 250 m Baseline`, `Verified Lab Soil Results`, `Sentinel-2 Index Summaries`, `Observed Hardware Telemetry`). Leave **Include Virtual Simulator Telemetry (`SYNTHETIC`)** unchecked to guarantee zero synthetic contamination.
3. Choose **CSV Bundle (`.zip`)**, **RFC 7946 GeoJSON**, or **JSON**, then click **Generate provenance export** (`POST /api/v1/exports`).
4. Once the worker finishes (`export.research_bundle`), click **Download** to fetch the presigned S3 artifact directly from Object Storage, verify the displayed SHA-256 checksum, inspect `provenance_manifest.json` and `ATTRIBUTIONS.txt`, or open the `.geojson` output in QGIS.

</details>

---

## Monorepo Structure

```text
LoamGrid/
├── apps/
│   ├── api/                 # Featherweight FastAPI control plane, Alembic (0001-0010), OpenAPI exporter
│   ├── web/                 # Next.js 16 App Router, MapLibre GL JS, Terra Draw, ECharts, Playwright E2E
│   └── worker/              # Python async worker (rasterio, numpy, Pillow, pyproj), STAC & export handlers
├── packages/
│   ├── contracts/           # Canonical exported OpenAPI schema (openapi.json)
│   └── loamgrid_core/       # Shared SQLAlchemy/PostGIS models, ProvenanceEnvelope, 4 adapters, agromet/soil/exports
├── infra/
│   ├── docker-compose.yml   # Local 6-service stack (PostGIS 18, SeaweedFS S3, Mailpit, API, Worker, Web)
│   └── seaweedfs/           # Local S3-compatible SeaweedFS bucket/CORS configuration
├── scripts/
│   ├── check.ps1 / check.sh # Full local CI gate (ruff, mypy, pytest, OpenAPI/TS drift, vitest, tsc, lint, build)
│   ├── preflight_release1.py# Repo-audit (no secrets) & strict-cloud production config verification
│   └── sync_contracts.*     # Regenerates packages/contracts/openapi.json & apps/web/src/lib/api/generated.ts
├── docs/
│   ├── ARCHITECTURE.md      # Full 36-table target design, API contracts, error codes, and UI sitemap
│   ├── PROVENANCE_CONTRACT.md # Canonical DataKind, EpistemicBadge, and ProvenanceEnvelope specification
│   ├── BRAND_AND_UI.md      # Daylight tokens, 12-color living-map palette, typography, and SVG brand rules
│   ├── DEPLOYMENT.md        # Step-by-step $0 cloud deployment runbook
│   ├── PHASE_TRACKER.md     # 20-phase delivery tracker across Releases 1, 2, and 3
│   ├── brand/               # Clean-room SVG marks (loamgrid-mark, wordmark, favicon, monogram)
│   └── assets/screenshots/  # Verified daylight screenshots rendered in this README
├── tests/                   # Cross-package unit and integration test suites
├── .github/workflows/       # ci.yml, migrate-neon.yml, worker-drain.yml, deploy-web-cloudflare.yml
├── render.yaml              # Render Free 512 MB blueprint for loamgrid-api
├── AGENTS.md                # Engineering, scientific integrity, daylight UI, and clean-room IP governance
├── LICENSE                  # Apache License, Version 2.0
└── NOTICE                   # Mandatory third-party scientific and open-data attributions
```

---

## Local Development Quickstart (Docker Compose)

### Prerequisites
- Docker Desktop (or Docker Engine + Compose v2)
- Python 3.12+ (for local checks, worker one-shot runs, and contract codegen)
- Node.js 22+ LTS (`node -v` >= 22; CI builds on Node 24 LTS)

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

On startup, `apps/api/entrypoint.sh` automatically runs `alembic upgrade head` against PostGIS 18 (`0001` through `0010`), SeaweedFS initializes local S3 storage, and `worker` begins polling PostgreSQL for async enrichment and export jobs.

### 2. Local Service Endpoints

| Service | Local URL | Purpose |
|---|---|---|
| **Web Workspace** | `http://localhost:3000` | Next.js 16 daylight UI & Public Demo (`/demo`) |
| **FastAPI & OpenAPI Docs** | `http://localhost:8000/docs` | Interactive API docs (`http://localhost:8000/api/v1/health` for health) |
| **Mailpit Inbox** | `http://localhost:8025` | Captures verification, password reset, and farm invitation emails |
| **SeaweedFS S3 Endpoint** | `http://localhost:8333` | Local S3-compatible object storage for satellite overlays & exports |
| **PostGIS 18** | `localhost:5432` | PostgreSQL 18 + PostGIS 3.x + `citext` (`loamgrid` / `loamgrid`) |

### 3. Useful Developer Commands

**Drain queued worker jobs once (without leaving a polling loop running):**
```bash
python -m loamgrid_worker.cli run-once --drain --max-jobs 50 --max-runtime-seconds 240
```

**Regenerate OpenAPI schema and TypeScript API client after changing FastAPI schemas:**
```powershell
# Windows PowerShell
.\scripts\sync_contracts.ps1
```
```bash
# macOS / Linux
./scripts/sync_contracts.sh
```

---

## Security, Multi-Tenancy & Automated Quality Gates

### Implemented Security Controls (`v1.0.0`)

| Control Area | Mechanism |
|---|---|
| **Passwords & Sessions** | `argon2-cffi` password hashing; rotating `HttpOnly` refresh cookies (`AUTH_COOKIE_NAME=loamgrid_refresh`, `SameSite=none; Secure` in cross-origin cloud) with `family_id` reuse detection and revocation. |
| **CSRF & Input Validation** | `Origin` check + `X-LoamGrid-CSRF` header guard on cookie-authenticated mutations; Pydantic v2 `ConfigDict(extra="forbid")` on request models and explicit `response_model` declarations on FastAPI routes. |
| **BOLA & Multi-Farm RBAC** | Centralized `FarmPermission` / `require_farm_permission` dependency verifying `farm_id` membership across 4 roles (`admin`, `farmer`, `agronomist`, `researcher`), atomic ownership transfer, and PostgreSQL row-locked `QuotaService` (`parcels`, `area_ha`, `daily_stac_jobs`, `storage_mb`). |
| **Authenticated WebSockets** | Two-step flow (`POST /api/v1/ws/ticket` -> `WS /api/v1/ws?ticket=...`) with `Origin` validation, 60 s single-use ticket consumption prior to `accept()`, and `authorize_farm_access()` per-topic BOLA verification + live revocation. |
| **IoT Device Auth & CSV Safety** | Device secrets stored as SHA-256 `credential_hash` and compared with constant-time `hmac.compare_digest`; CSV exports neutralize leading `=`, `+`, `@`, `\t`, `\r`, and non-numeric `-` spreadsheet formula prefixes. |

### Verification Commands

Run the full repository quality gate (Ruff, Mypy, Pytest, OpenAPI/TS drift check, Vitest + WCAG contrast tests, TypeScript check, ESLint, and Next.js production build):
```powershell
# Windows PowerShell
.\scripts\check.ps1
```
```bash
# macOS / Linux
./scripts/check.sh
```

Run Release 1 preflight checks (`repo-audit` runs secret-free in CI; `strict-cloud` validates production invariants against an env file):
```bash
python scripts/preflight_release1.py --mode repo-audit
python scripts/preflight_release1.py --mode strict-cloud --env-file .env.prod
```

Run Playwright E2E suites from `apps/web` (with local stack running):
```bash
cd apps/web
npm run test:e2e:smoke      # 4-viewport layout smoke suite (1440x900, 390x844)
npm run test:e2e:auth       # Signup, verification, login, refresh, logout
npm run test:e2e:farms      # Multi-farm RBAC, invitations, quotas
npm run test:e2e:parcels    # Parcel drawing, GeoJSON import, farm features, seasons
npm run test:e2e:enrichment # Async job lifecycle and provider status
npm run test:e2e:weather    # Open-Meteo/NASA POWER, spray windows, FAO-56, GDD
npm run test:e2e:soil       # SoilGrids vs. lab assays, CSV dry-run, nutrient balance
npm run test:e2e:satellite  # Sentinel-2 scenes, WebP overlays, SCL gating
npm run test:e2e:telemetry  # Devices, virtual simulator, live WebSockets
npm run test:e2e:research   # Provenance-complete CSV/GeoJSON/JSON exports
```

---

## `$0` Cloud Production Deployment

LoamGrid's Release 1 cloud topology deploys at `$0/month` using the repository manifests and workflows:

1. **Neon Postgres 18:** Provision database with `postgis` and `citext`; set `DATABASE_DIRECT_URL` in GitHub Secrets and run [`.github/workflows/migrate-neon.yml`](.github/workflows/migrate-neon.yml) (`MIGRATE` confirmation).
2. **Object Storage (Neon Object Storage or Cloudflare R2):** Create bucket `loamgrid-prod`, configure CORS (`GET`, `HEAD` from your Workers origin, exposing `ETag` and `Content-Length`), and keep `S3_FORCE_PATH_STYLE=true`.
3. **Resend Email:** Configure `EMAIL_PROVIDER=resend`, `EMAIL_ADAPTER=resend`, `EMAIL_FROM`, and `RESEND_API_KEY`.
4. **Render Free API (`apps/api`):** Import [`render.yaml`](render.yaml) (`loamgrid-api`, Docker runtime, `--workers 1`, `/api/v1/health`) and set secrets plus `GITHUB_DISPATCH_TOKEN`.
5. **GitHub Actions Async Worker (`apps/worker`):** Add `DATABASE_URL` and S3 secrets so [`.github/workflows/worker-drain.yml`](.github/workflows/worker-drain.yml) drains queued jobs via `repository_dispatch` and its 15-minute schedule.
6. **Cloudflare Workers Web (`apps/web`):** Set `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, and `NEXT_PUBLIC_API_BASE_URL`, then run [`.github/workflows/deploy-web-cloudflare.yml`](.github/workflows/deploy-web-cloudflare.yml) and lock `WEB_BASE_URL` / `CORS_ALLOW_ORIGINS` on Render.

Full environment variables and step-by-step troubleshooting are documented in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## Roadmap (`Release 1.0.0` Shipped vs. `Release 2` Planned)

| Phase / Release | Scope | Status |
|---|---|---|
| **Phases 1–11 (`v1.0.0`)** | Governance, 6-service Docker stack, 4 swappable adapters, Daylight Design System, Auth & Public Demo, Multi-Farm RBAC & Quotas, Parcel GIS & Features, Async Job Queue & Resilience, Agro-Weather & FAO-56, SoilGrids vs. Lab Soil, Sentinel-2 L2A WebP/COG Worker, IoT Telemetry & WebSockets | **Shipped (`v1.0.0`)** |
| **Phase 15A (`v1.0.0`)** | `/app/research` Provenance-Complete Async Exports (RFC 7946 GeoJSON, Formula-Safe CSV ZIP, JSON, SHA-256, `ATTRIBUTIONS.txt`) | **Shipped (`v1.0.0`)** |
| **Phase 16 (`v1.0.0` Wiring)** | `$0` Cloud Topology Wiring (`render.yaml`, `wrangler.jsonc`, `open-next.config.ts`, `migrate-neon.yml`, `deploy-web-cloudflare.yml`, `preflight_release1.py`) | **Shipped (`v1.0.0`)** |
| **Phase 12 (`Release 2`)** | Offline-Capable PWA Scouting (`field_events`, IndexedDB replay queue, worker EXIF-stripped photo uploads, mobile bottom sheet) | **Planned** |
| **Phase 13 (`Release 2`)** | Controlled Input Catalog (`PHI`/`REI`), Inventory Lots, Compliance Journal & Field Economics (`cost_items`, `harvests`, margin/ha, WUE) | **Planned** |
| **Phase 14 (`Release 2`)** | Persistent Rule-Based Screening `advisories` (`PROVISIONAL`), `field_tasks` delegation & weekly email digest | **Planned** |
| **Phase 15B (`Release 2`)** | Local `parcel_calibrations` (`Kc`, AWC, GDD base) with before/after residual RMSE plots & optional V2 non-diagnostic educational gallery | **Planned** |
| **Phases 17–20 (`Release 3`)** | Hardened CSP & OWASP audit, GDPR/DPDP full account export & erasure (`DELETE /api/v1/me`), WCAG AA field performance pass, contributor/security pack | **Planned** |

---

## Data Sources, Scientific Citations & Attributions

External datasets retain their original licenses and are never relicensed under Apache-2.0. Full legal notices are maintained in [`NOTICE`](NOTICE).

| Provider / Reference | Attribution & Citation | License / Usage Terms |
|---|---|---|
| **Copernicus Sentinel-2 L2A** | *"Contains modified Copernicus Sentinel data [2026]"* via Microsoft Planetary Computer STAC | Copernicus Sentinel Data Policy (open access; non-endorsed by EU/ESA/Copernicus) |
| **Open-Meteo** | Weather data by [Open-Meteo.com](https://open-meteo.com/) | **CC BY 4.0** — hosted free API is strictly non-commercial; commercial use requires a paid plan or self-hosting |
| **NASA POWER** | [NASA Langley Research Center (LaRC) POWER Project](https://power.larc.nasa.gov/) | Public domain / U.S. Government work (acknowledgment requested) |
| **ISRIC SoilGrids v2.0** | SoilGrids v2.0, ISRIC - World Soil Information ([soilgrids.org](https://soilgrids.org/), Poggio et al. 2021) | **CC BY 4.0** — 250 m modeled global baseline, never a site-specific lab assay |
| **OpenStreetMap** | `&copy; OpenStreetMap contributors` ([openstreetmap.org/copyright](https://www.openstreetmap.org/copyright)) via OpenFreeMap / PMTiles | **ODbL v1.0** (visible attribution required in every map viewport) |
| **EOxCloudless 2025** | Sentinel-2 cloudless (`s2maps.eu`) by EOX IT Services GmbH | **CC BY-NC-SA 4.0** for free public WMTS; replace `NEXT_PUBLIC_SATELLITE_TILES_URL` for commercial deployments |
| **Agronomic Literature** | Allen et al. (1998), *Crop evapotranspiration* (FAO Irrigation and Drainage Paper No. 56); Stull (2011), *Wet-Bulb Temperature from Relative Humidity and Air Temperature* | Scientific methodology references |

---

## Documentation Index & License

| Document | Description |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Master architecture specification, 36-table schema target, REST/WS contracts, and UI sitemap |
| [`docs/PROVENANCE_CONTRACT.md`](docs/PROVENANCE_CONTRACT.md) | Canonical `DataKind`, `EpistemicBadge`, and `ProvenanceEnvelope` specification & JSON examples |
| [`docs/BRAND_AND_UI.md`](docs/BRAND_AND_UI.md) | Daylight CSS tokens, 12-color living-map palette, typography, and SVG brand asset rules |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Complete `$0` cloud deployment guide (Neon, R2/Neon Storage, Resend, Render, Cloudflare Workers) |
| [`docs/PHASE_TRACKER.md`](docs/PHASE_TRACKER.md) | Phase-by-phase implementation deliverables and exit gates across Phases 1–20 |
| [`docs/adr/0001-dual-target-zero-cost-stack.md`](docs/adr/0001-dual-target-zero-cost-stack.md) | Architecture decision record for the dual-target `$0` cloud + Docker stack |
| [`AGENTS.md`](AGENTS.md) | Governance rules for scientific integrity, daylight-only UI, security, and clean-room IP |
| [`NOTICE`](NOTICE) | Complete third-party dataset attributions and license notices |

- **Author & Sole Maintainer:** Om Bhalodiya ([@ombhalodiya21](https://github.com/ombhalodiya21))
- **License:** [Apache License, Version 2.0](LICENSE) (`Copyright 2026 Om Bhalodiya`).
