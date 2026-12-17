# LoamGrid Master Architecture Specification

**Repository:** `https://github.com/ombhalodiya21/loamgrid`  
**Author / Sole Maintainer:** Om Bhalodiya (`@ombhalodiya21`, `https://github.com/ombhalodiya21`)  
**License:** Apache License, Version 2.0 (see `LICENSE` and `NOTICE`)  
**Status:** Phase 1 Canonical Specification (Governs Phases 2–20)

---

## 1. Product Vision, Personas & First-Use Targets

### Vision
LoamGrid is an open-source, map-first farm intelligence workspace uniting parcel records, permanent farm features, satellite observations, weather, soil baselines, sensor telemetry, and field operations. Every derived metric pairs transparent scientific provenance (`docs/PROVENANCE_CONTRACT.md`) with clear uncertainty and an explicit advisory boundary.

### Primary Personas & End-to-End Flows
1. **Farmer / Farm Manager (Field Operator):**
   - **Flow:** Opens workspace on desktop or mobile -> creates or selects a farm and draws a parcel polygon (`D`) plus permanent farm features (`F` — borewells, ponds, pump houses, access tracks) -> views latest Sentinel-2 vegetation/canopy water status (`NDVI`, `NDMI`, `EVI`, `NDRE`), 7-day hourly spray/workability windows, and root-zone water balance -> logs field scouting, input applications, irrigation events, and harvests offline or online -> reviews gross margin/ha and delegates tasks to workers.
2. **Agronomist / Cooperative Advisor (Multi-Farm Reviewer):**
   - **Flow:** Accepts cooperative invitation across multiple member farms (`viewer` or `agronomist` role) -> compares parcel temporal trajectories (`/app/compare`), reviews cloud-masked satellite anomalies alongside laboratory soil test CSV imports (`lab_measured` separated from `global_model`), flags uncalibrated screening advisories, assigns follow-up field tasks, and reviews parcel calibration residuals (`/app/farms/{farmId}` / parcel calibration drawer).
3. **Researcher / Student (Reproducible Science & Benchmarking):**
   - **Flow:** Explores `/demo` or `/app/research` -> queries multi-season spectral time series, NASA POWER reanalysis, SoilGrids 250 m quantile baselines, and synthetic telemetry streams -> inspects exact formulas, SCL valid-pixel fractions, and residual comparisons against physical lab assays -> exports reproducible GeoJSON/CSV/JSON provenance bundles.

### First-Use Targets
- **Zero-Login Public Demo (`/demo`):** Immediate interactive map-first demonstration seeded with realistic multi-parcel farm data, pre-computed Sentinel-2 overlays, SoilGrids vs. lab sample comparisons, and synthetic telemetry (`SYNTHETIC` badge) requiring zero registration.
- **Under-60-Second Farm + Parcel Onboarding:** Authenticated users create a farm and draw or upload a parcel polygon in under 60 seconds; PostGIS computes geodesic area/perimeter immediately while satellite, weather, and soil enrichment jobs execute asynchronously without blocking the UI.

---

## 2. Feature Matrix (10 Modules + Operational Capabilities)

| # | Module / Capability | MVP Acceptance Criteria (Release 1: Phases 1–11 + 15A) | V2 Scope (Release 2–3: Phases 12–20) |
|---|---|---|---|
| **1** | **Identity, Multi-Farm RBAC & Quotas** | Email/password auth (Argon2id), email verification, password reset, rotating refresh cookies, farm creation, `owner`/`agronomist`/`operator`/`viewer` RBAC, BOLA isolation, per-farm `farm_quotas` enforcement | Cooperative invitations (`farm_invitations`), session management UI, audit log viewer, GDPR/DPDP JSON/CSV export & erasure workflow |
| **2** | **Parcel GIS & Permanent Farm Features** | Draw/edit/upload GeoJSON/KML parcel polygons (PostGIS SRID 4326, topology validation, area ha/acres), soft-delete (`archived_at`), `farm_features` (wells, tanks, tracks, structures, hazards) | Bulk shapefile/GeoPackage import, parcel split/merge history, multi-farm cooperative map switcher |
| **3** | **Crop Seasons & Presets** | `seasons` lifecycle (`planned`, `active`, `harvested`, `fallow`), versioned `crop_presets` ($K_c$ stage curves, $T_{base}$/GDD thresholds, rooting depth) | Custom farm-level crop preset overrides, multi-season rotation timeline |
| **4** | **Satellite Remote Sensing (Sentinel-2 L2A)** | Planetary Computer STAC search, SCL cloud/shadow/snow masking, `valid_pixel_fraction` gating, NDVI/NDMI/EVI/NDRE/NDWI stats, clipped RGBA WebP overlays, native resolution disclosure | Multi-parcel batch scene sync, `compare` side-by-side acquisition slider, user-drawn zone statistics |
| **5** | **Agro-Weather & Hourly Workability** | Open-Meteo 7-day forecast + NASA POWER reanalysis, rainfall/Tmin/Tmax/ET0 charts, 72-hour hourly spray & field-workability windows (wind, rain, delta-T) | Anomaly departure vs. 10-year NASA POWER climatology, frost/heat threshold alert digests |
| **6** | **FAO-56 Water Balance & GDD** | Daily $ET_0$, $ET_c = K_c \times ET_0$, effective rain, irrigation integration, root-zone depletion, GDD accumulation; explicit `INSUFFICIENT_INPUTS` gating | Soil-probe feedback residual diagnostics, seasonal irrigation efficiency report |
| **7** | **Soil Baseline vs. Lab Assays** | ISRIC SoilGrids v2.0 250 m baseline (6 depths, Q0.05/Q0.50/Q0.95) rate-limited `<= 5/min` + cached; strictly separated `soil_samples` + `soil_lab_results` manual entry & CSV import | Automated lab PDF parser review queue, spatial sample interpolation warning & residual plots |
| **8** | **IoT Telemetry & Virtual Simulator** | `devices` registry (`is_simulated` flag), webhook/API key ingestion, deterministic synthetic telemetry generator (`SYNTHETIC` badge), live WebSocket stream | LoRaWAN/TTN webhook adapter, battery/RSSI offline watchdog alerts |
| **9** | **Field Operations, Compliance & Economics** | Offline-capable scouting (`field_events` with `client_idempotency_key`), EXIF-stripped photo attachments, `cost_items`, `harvests`, margin/ha, cost/kg, WUE (gated on required inputs) | Controlled `input_catalog` (PHI/REI intervals), `inventory_lots` stock deduction, compliance journal export, `field_tasks` delegation |
| **10** | **Advisories, Calibration & Methodology** | Deterministic threshold advisories (`PROVISIONAL` boundary), `/app/research` methodology inspector, structured `field_feedback` | `parcel_calibrations` (local $K_c$/AWC/GDD calibration offsets with before/after residual metrics), weekly digest emails, optional PlantVillage V2 educational reference gallery (non-diagnostic) |

---

## 3. Dual-Target Architecture ($0 Local Docker vs. $0 Cloud Topology)

LoamGrid shares a single codebase across two deployment targets via four dependency-injected adapter interfaces (`packages/adapters` / `apps/api/app/adapters`).

```
+-----------------------------------------------------------------------------+
|                        CLIENT (Browser / Offline PWA)                       |
|   Next.js (App Router, Node 22+ LTS) + MapLibre GL JS + PMTiles Basemaps    |
|   Strict Daylight UI (#F7F8F5 / #FFFFFF / #155734)                          |
+----------------------+-------------------------------+----------------------+
                       | HTTPS / WSS                   | Direct Presigned URLs
                       v                               v
+----------------------------------------+   +--------------------------------+
|  FASTAPI CONTROL PLANE (512 MB Limit)  |   |       OBJECT STORAGE           |
|  - Auth, RBAC/BOLA, Pydantic v2        |   |  Local: SeaweedFS (S3)         |
|  - PostGIS queries, Provenance wrap    |   |  Cloud: Neon Obj Storage / R2  |
|  - NO rasterio / NO binary proxying    |   |  - Clipped RGBA WebP overlays  |
+----+-----------------+-----------------+   |  - EXIF-stripped attachments   |
     |                 |                     |  - User CSV/GeoJSON exports    |
     v                 v                     +---------------+----------------+
+--------------+  +----------------------+                   ^
| POSTGIS DB   |  |   JOB DISPATCHER     |                   |
| Local:PG16   |  | Local: Redis/Worker  |                   |
| Cloud: Neon  |  | Cloud: GH Actions +  |                   |
| (SRID 4326)  |  |   DB `jobs` queue    |                   |
+--------------+  +----------+-----------+                   |
                             |                               |
                             v                               |
                  +------------------------------------------+----+
                  |         HEAVY GEOSPATIAL WORKER               |
                  |  Python: rasterio, planetary-computer,        |
                  |  numpy, shapely, FAO-56, exports              |
                  |  Runs outside 512 MB API RAM envelope         |
                  +-----------------------------------------------+
```

### The Four Swappable Adapters
| Adapter Interface | Local Docker Target (`compose.yml`) | $0 Cloud Target | Responsibility |
|---|---|---|---|
| `StorageAdapter` | SeaweedFS (`chrislusf/seaweedfs`, Apache-2.0; S3 endpoint via `seaweedfs:8333`) | Cloudflare R2 / Neon Object Storage (S3 API) | Generate presigned `PUT`/`GET` URLs; upload worker-generated WebPs, exports, and attachments. Never stream bytes through FastAPI. |
| `JobDispatcher` | Local DB polling worker container (optional Redis queue on VPS) | GitHub Actions `workflow_dispatch` trigger + PostgreSQL `jobs` table (`SKIP LOCKED`) | Enqueue `satellite_sync`, `soilgrids_fetch`, `weather_sync`, `water_balance`, `export_bundle` without holding open HTTP requests. |
| `RasterDeliveryAdapter` | Local TiTiler (`titiler:8000`) or SeaweedFS clipped WebP | Presigned Object Storage clipped RGBA WebP (+ optional external TiTiler COG endpoint) | Deliver parcel-clipped RGBA WebP overlays + bounding-box coordinates (`[west, south, east, north]`) for crisp MapLibre `image` source rendering. |
| `EmailAdapter` | Mailpit SMTP (`mailpit:1025`, UI `:8025`) | Resend HTTPS API | Send email verification, password reset, farm invitations, and weekly operational digests. |

> **Local Object Store Amendment (2026):** Because MinIO Community was archived in April 2026, LoamGrid uses **SeaweedFS (`chrislusf/seaweedfs`, Apache-2.0)** as the local S3-compatible object store while preserving Cloudflare R2 / Neon Object Storage for the `$0` cloud topology.

### Upgrade Path (Self-Hosted VPS / ARM Cluster)
Because all external integrations obey the four adapter contracts and PostgreSQL + PostGIS runs over standard TCP (`DATABASE_URL`), migrating from `$0` cloud tiers to a single `€4–€10/mo` ARM/x86 VPS requires only swapping `.env` adapter flags to `docker compose -f compose.prod.yml up -d` (FastAPI + PostGIS + SeaweedFS + Redis + Geospatial Worker + TiTiler + Caddy TLS).

---

## 4. Complete PostgreSQL + PostGIS Database Schema

All tables obey these structural invariants:
- **Primary Keys:** `UUID` (`DEFAULT gen_random_uuid()`).
- **Timestamps:** `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **Soft-Delete Policy:** Mutable domain entities (`farms`, `parcels`, `farm_features`, `seasons`, `devices`, `field_events`, `input_catalog`, `inventory_lots`, `field_tasks`) include `archived_at TIMESTAMPTZ NULL`; deleted items are excluded from active queries and hard-purged only during account erasure or retention expiry.
- **Geometries:** PostGIS `geometry(..., 4326)` with explicit `GIST` spatial indexes.

### 4.1 Identity & Governance
1. **`users`**
   - Columns: `id (PK)`, `email (UNIQUE, CITEXT)`, `password_hash (TEXT)`, `full_name`, `locale`, `email_verified_at (TIMESTAMPTZ NULL)`, `is_active (BOOLEAN)`, `last_login_at`, `created_at`, `updated_at`, `archived_at`.
   - Indexes: `UNIQUE (email)`, `idx_users_active (is_active) WHERE archived_at IS NULL`.
2. **`auth_sessions`**
   - Columns: `id (PK)`, `user_id (FK -> users.id ON DELETE CASCADE)`, `refresh_token_hash (TEXT UNIQUE)`, `token_family_id (UUID)`, `user_agent`, `ip_hash`, `expires_at (TIMESTAMPTZ)`, `revoked_at (TIMESTAMPTZ NULL)`, `created_at`, `updated_at`.
   - Indexes: `idx_auth_sessions_user (user_id)`, `idx_auth_sessions_family (token_family_id)`.
3. **`email_tokens`**
   - Columns: `id (PK)`, `user_id (FK -> users.id ON DELETE CASCADE)`, `purpose (ENUM: verify_email, reset_password)`, `token_hash (TEXT UNIQUE)`, `expires_at`, `consumed_at (TIMESTAMPTZ NULL)`, `created_at`, `updated_at`.
   - Indexes: `idx_email_tokens_user_purpose (user_id, purpose)`.
4. **`farms`**
   - Columns: `id (PK)`, `name`, `slug (UNIQUE)`, `country_code`, `timezone`, `currency_code`, `area_unit (ENUM: ha, acre)`, `is_demo (BOOLEAN DEFAULT false)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`, `archived_at`.
   - Indexes: `UNIQUE (slug)`, `idx_farms_demo (is_demo) WHERE archived_at IS NULL`.
5. **`farm_memberships`**
   - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `user_id (FK -> users.id ON DELETE CASCADE)`, `role (ENUM: owner, agronomist, operator, viewer)`, `invited_by (FK -> users.id NULL)`, `created_at`, `updated_at`, `archived_at`.
   - Constraints & Indexes: `UNIQUE (farm_id, user_id)`, `idx_memberships_user (user_id)`.
6. **`farm_invitations`**
   - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `email (CITEXT)`, `role (ENUM: agronomist, operator, viewer)`, `token_hash (TEXT UNIQUE)`, `invited_by (FK -> users.id)`, `status (ENUM: pending, accepted, revoked, expired)`, `expires_at (TIMESTAMPTZ)`, `accepted_at (TIMESTAMPTZ NULL)`, `created_at`, `updated_at`.
   - Indexes: `idx_invitations_farm_status (farm_id, status)`, `idx_invitations_email (email)`.
7. **`farm_quotas`**
   - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE, UNIQUE)`, `max_parcels (INT)`, `max_total_area_ha (NUMERIC(12,2))`, `max_devices (INT)`, `max_storage_mb (INT)`, `used_storage_mb (NUMERIC(12,2) DEFAULT 0)`, `max_monthly_jobs (INT)`, `jobs_this_month (INT DEFAULT 0)`, `quota_reset_at (TIMESTAMPTZ)`, `created_at`, `updated_at`.
   - Indexes: `UNIQUE (farm_id)`.
8. **`audit_events`**
   - Columns: `id (PK)`, `farm_id (FK -> farms.id NULL)`, `actor_user_id (FK -> users.id NULL)`, `action (TEXT)`, `resource_type (TEXT)`, `resource_id (UUID NULL)`, `request_id (TEXT)`, `ip_hash (TEXT NULL)`, `metadata_json (JSONB)`, `created_at`, `updated_at`.
   - Indexes: `idx_audit_farm_created (farm_id, created_at DESC)`, `idx_audit_actor (actor_user_id, created_at DESC)`.

### 4.2 Spatial & Agronomy Core
9. **`parcels`**
   - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `name`, `code (TEXT NULL)`, `geometry (geometry(MultiPolygon, 4326) NOT NULL)`, `centroid (geometry(Point, 4326) NOT NULL)`, `area_ha (NUMERIC(12,4) NOT NULL)`, `perimeter_m (NUMERIC(12,2) NOT NULL)`, `elevation_m (NUMERIC(8,2) NULL)`, `palette_color (TEXT DEFAULT '#4F9D54')`, `soil_awc_mm_per_m (NUMERIC(6,2) NULL)`, `notes (TEXT NULL)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`, `archived_at`.
   - Constraints & Indexes: `GIST (geometry)`, `GIST (centroid)`, `idx_parcels_farm_active (farm_id) WHERE archived_at IS NULL`.
10. **`farm_features`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id NULL)`, `feature_type (ENUM: borewell, pond, canal, pump_house, weather_station, access_track, storage_shed, boundary_hazard)`, `name`, `geometry (geometry(Geometry, 4326) NOT NULL)`, `palette_color (TEXT NOT NULL)`, `capacity_value (NUMERIC(12,2) NULL)`, `capacity_unit (TEXT NULL)`, `status (ENUM: operational, maintenance, inactive)`, `notes (TEXT NULL)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`, `archived_at`.
    - Indexes: `GIST (geometry)`, `idx_farm_features_farm (farm_id, feature_type) WHERE archived_at IS NULL`.
11. **`crop_presets`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id NULL)` (`NULL` = global open preset), `crop_code`, `common_name`, `scientific_name`, `variety`, `kc_ini (NUMERIC(4,2))`, `kc_mid (NUMERIC(4,2))`, `kc_end (NUMERIC(4,2))`, `stage_days_json (JSONB)`, `t_base_c (NUMERIC(4,1))`, `t_upper_c (NUMERIC(4,1) NULL)`, `root_depth_max_m (NUMERIC(4,2))`, `depletion_fraction_p (NUMERIC(3,2))`, `palette_color (TEXT)`, `source_citation (TEXT)`, `created_at`, `updated_at`, `archived_at`.
    - Indexes: `idx_crop_presets_code (crop_code)`.
12. **`seasons`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `crop_preset_id (FK -> crop_presets.id NULL)`, `name`, `sowing_date (DATE NULL)`, `expected_harvest_date (DATE NULL)`, `actual_harvest_date (DATE NULL)`, `status (ENUM: planned, active, harvested, fallow)`, `target_yield_kg_per_ha (NUMERIC(10,2) NULL)`, `notes (TEXT NULL)`, `created_at`, `updated_at`, `archived_at`.
    - Indexes: `idx_seasons_parcel_status (parcel_id, status) WHERE archived_at IS NULL`, `idx_seasons_farm (farm_id)`.
13. **`parcel_calibrations`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `season_id (FK -> seasons.id NULL)`, `parameter_name (ENUM: kc_multiplier, awc_mm_per_m, gdd_base_c, ndvi_saturation_floor)`, `baseline_value (NUMERIC(10,4))`, `calibrated_value (NUMERIC(10,4))`, `residual_rmse_before (NUMERIC(10,4) NULL)`, `residual_rmse_after (NUMERIC(10,4) NULL)`, `evidence_count (INT)`, `rationale (TEXT)`, `calibrated_by (FK -> users.id)`, `is_active (BOOLEAN DEFAULT true)`, `created_at`, `updated_at`.
    - Indexes: `idx_calibrations_parcel_active (parcel_id, is_active)`.

### 4.3 Remote Sensing
14. **`satellite_scenes`**
    - Columns: `id (PK)`, `stac_item_id (TEXT UNIQUE NOT NULL)`, `collection (TEXT NOT NULL DEFAULT 'sentinel-2-l2a')`, `acquired_at (TIMESTAMPTZ NOT NULL)`, `cloud_cover_pct (NUMERIC(5,2))`, `mgrs_tile (TEXT)`, `footprint (geometry(Polygon, 4326))`, `stac_asset_hrefs_json (JSONB)`, `scl_rule_version (TEXT NOT NULL)`, `created_at`, `updated_at`.
    - Indexes: `UNIQUE (stac_item_id)`, `GIST (footprint)`, `idx_scenes_acquired (acquired_at DESC)`.
15. **`raster_assets`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `scene_id (FK -> satellite_scenes.id ON DELETE CASCADE)`, `index_code (ENUM: NDVI, NDMI, EVI, NDRE, NDWI, TRUE_COLOR)`, `storage_key (TEXT NOT NULL)`, `mime_type (TEXT NOT NULL DEFAULT 'image/webp')`, `bbox_json (JSONB NOT NULL)`, `native_resolution_m (NUMERIC(6,2) NOT NULL)`, `resampling_method (TEXT NULL)`, `byte_size (BIGINT)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (parcel_id, scene_id, index_code)`, `idx_raster_assets_farm (farm_id)`.
16. **`index_summaries`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `scene_id (FK -> satellite_scenes.id ON DELETE CASCADE)`, `index_code (ENUM: NDVI, NDMI, EVI, NDRE, NDWI)`, `status (ENUM: ready, unavailable)`, `mean_val (NUMERIC(8,5) NULL)`, `median_val (NUMERIC(8,5) NULL)`, `p10_val (NUMERIC(8,5) NULL)`, `p90_val (NUMERIC(8,5) NULL)`, `std_dev (NUMERIC(8,5) NULL)`, `pixel_count_total (INT)`, `pixel_count_valid (INT)`, `valid_pixel_fraction (NUMERIC(5,4))`, `native_resolution_m (NUMERIC(6,2))`, `resampling_method (TEXT NULL)`, `method_version (TEXT NOT NULL)`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (parcel_id, scene_id, index_code)`, `idx_index_summaries_parcel_code (parcel_id, index_code, created_at DESC)`.

### 4.4 Weather & Water
17. **`weather_records`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `observed_at (TIMESTAMPTZ NOT NULL)`, `granularity (ENUM: hourly, daily)`, `data_kind (ENUM: observed, forecast, reanalysis)`, `source_name (TEXT NOT NULL)`, `temp_c (NUMERIC(5,2) NULL)`, `temp_min_c (NUMERIC(5,2) NULL)`, `temp_max_c (NUMERIC(5,2) NULL)`, `rel_humidity_pct (NUMERIC(5,2) NULL)`, `precip_mm (NUMERIC(7,2) NULL)`, `wind_speed_ms (NUMERIC(6,2) NULL)`, `solar_rad_mj_m2 (NUMERIC(7,3) NULL)`, `et0_fao_mm (NUMERIC(6,3) NULL)`, `delta_t_c (NUMERIC(5,2) NULL)`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (parcel_id, observed_at, granularity, data_kind, source_name)`, `idx_weather_parcel_time (parcel_id, granularity, observed_at DESC)`.
18. **`water_balances`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `season_id (FK -> seasons.id NULL)`, `balance_date (DATE NOT NULL)`, `status (ENUM: ready, insufficient_inputs)`, `et0_mm (NUMERIC(7,3) NULL)`, `kc_applied (NUMERIC(4,2) NULL)`, `etc_mm (NUMERIC(7,3) NULL)`, `effective_rain_mm (NUMERIC(7,3) NULL)`, `irrigation_mm (NUMERIC(7,3) NULL)`, `root_zone_depletion_mm (NUMERIC(8,3) NULL)`, `gdd_daily (NUMERIC(7,2) NULL)`, `gdd_cumulative (NUMERIC(9,2) NULL)`, `missing_inputs_json (JSONB NOT NULL DEFAULT '[]')`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (parcel_id, season_id, balance_date)`, `idx_water_balance_parcel_date (parcel_id, balance_date DESC)`.

### 4.5 Soil (Strictly Separated)
19. **`soil_estimates`** *(Modeled 250 m global baseline ONLY — never mixed with lab results)*
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `source_name (TEXT NOT NULL DEFAULT 'ISRIC SoilGrids v2.0')`, `depth_interval_cm (ENUM: 0-5, 5-15, 15-30, 30-60, 60-100, 100-200)`, `property_code (ENUM: phh2o, soc, clay, sand, silt, nitrogen, cec, bdod)`, `unit (TEXT NOT NULL)`, `q05 (NUMERIC(10,4) NULL)`, `q50 (NUMERIC(10,4) NULL)`, `mean_val (NUMERIC(10,4) NULL)`, `q95 (NUMERIC(10,4) NULL)`, `spatial_resolution_m (NUMERIC(6,2) NOT NULL DEFAULT 250.0)`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (parcel_id, source_name, depth_interval_cm, property_code)`, `idx_soil_estimates_parcel (parcel_id)`.
20. **`soil_samples`** *(Physical field sample collections)*
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `sample_code (TEXT NOT NULL)`, `sample_location (geometry(Point, 4326) NULL)`, `depth_top_cm (INT NOT NULL)`, `depth_bottom_cm (INT NOT NULL)`, `collected_at (TIMESTAMPTZ NOT NULL)`, `collector_name (TEXT NULL)`, `lab_name (TEXT NULL)`, `lab_report_ref (TEXT NULL)`, `notes (TEXT NULL)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`, `archived_at`.
    - Constraints & Indexes: `UNIQUE (farm_id, sample_code)`, `GIST (sample_location)`, `idx_soil_samples_parcel (parcel_id)`.
21. **`soil_lab_results`** *(Laboratory measured analytes linked strictly to `soil_samples`)*
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `sample_id (FK -> soil_samples.id ON DELETE CASCADE)`, `property_code (TEXT NOT NULL)`, `measured_value (NUMERIC(12,4) NOT NULL)`, `unit (TEXT NOT NULL)`, `analytical_method (TEXT NOT NULL)`, `uncertainty_std (NUMERIC(10,4) NULL)`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (sample_id, property_code)`, `idx_lab_results_sample (sample_id)`.

### 4.6 Telemetry
22. **`devices`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id NULL)`, `device_eui (TEXT UNIQUE NOT NULL)`, `name (TEXT NOT NULL)`, `device_type (ENUM: soil_moisture, weather_station, flow_meter, rain_gauge, virtual_probe)`, `is_simulated (BOOLEAN NOT NULL DEFAULT false)`, `api_key_hash (TEXT NOT NULL)`, `location (geometry(Point, 4326) NULL)`, `last_seen_at (TIMESTAMPTZ NULL)`, `battery_mv (INT NULL)`, `status (ENUM: active, offline, retired)`, `created_at`, `updated_at`, `archived_at`.
    - Indexes: `GIST (location)`, `idx_devices_farm (farm_id) WHERE archived_at IS NULL`.
23. **`sensor_readings`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `device_id (FK -> devices.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id NULL)`, `recorded_at (TIMESTAMPTZ NOT NULL)`, `metric_code (TEXT NOT NULL)`, `value (NUMERIC(14,4) NOT NULL)`, `unit (TEXT NOT NULL)`, `data_kind (ENUM: observed, simulated)`, `quality_flag (ENUM: valid, suspect, out_of_range)`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (device_id, recorded_at, metric_code)`, `idx_readings_device_time (device_id, recorded_at DESC)`, `idx_readings_parcel_time (parcel_id, recorded_at DESC)`.

### 4.7 Operations, Compliance & Economics
24. **`field_events`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `season_id (FK -> seasons.id NULL)`, `event_type (ENUM: scouting, irrigation, spray, fertilization, tillage, planting, observation, incident)`, `occurred_at (TIMESTAMPTZ NOT NULL)`, `location (geometry(Point, 4326) NULL)`, `title (TEXT NOT NULL)`, `notes (TEXT NULL)`, `irrigation_mm (NUMERIC(8,2) NULL)`, `input_lot_id (FK -> inventory_lots.id NULL)`, `quantity_applied (NUMERIC(12,3) NULL)`, `quantity_unit (TEXT NULL)`, `phi_clear_at (TIMESTAMPTZ NULL)`, `rei_clear_at (TIMESTAMPTZ NULL)`, `client_idempotency_key (TEXT NULL)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`, `archived_at`.
    - Constraints & Indexes: `UNIQUE (farm_id, client_idempotency_key) WHERE client_idempotency_key IS NOT NULL`, `GIST (location)`, `idx_field_events_parcel_time (parcel_id, occurred_at DESC) WHERE archived_at IS NULL`.
25. **`attachments`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `field_event_id (FK -> field_events.id ON DELETE CASCADE NULL)`, `storage_key (TEXT NOT NULL)`, `original_filename (TEXT NOT NULL)`, `mime_type (TEXT NOT NULL)`, `byte_size (BIGINT NOT NULL)`, `exif_stripped (BOOLEAN NOT NULL DEFAULT true)`, `uploaded_by (FK -> users.id)`, `created_at`, `updated_at`.
    - Indexes: `idx_attachments_event (field_event_id)`, `idx_attachments_farm (farm_id)`.
26. **`input_catalog`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `name (TEXT NOT NULL)`, `category (ENUM: seed, fertilizer, herbicide, fungicide, insecticide, biological, fuel, water)`, `active_ingredient (TEXT NULL)`, `registration_number (TEXT NULL)`, `default_unit (TEXT NOT NULL)`, `phi_days (INT NULL)`, `rei_hours (INT NULL)`, `notes (TEXT NULL)`, `created_at`, `updated_at`, `archived_at`.
    - Constraints & Indexes: `UNIQUE (farm_id, name) WHERE archived_at IS NULL`, `idx_input_catalog_farm (farm_id)`.
27. **`inventory_lots`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `input_catalog_id (FK -> input_catalog.id ON DELETE RESTRICT)`, `lot_code (TEXT NOT NULL)`, `quantity_initial (NUMERIC(12,3) NOT NULL)`, `quantity_remaining (NUMERIC(12,3) NOT NULL)`, `unit (TEXT NOT NULL)`, `unit_cost (NUMERIC(12,4) NULL)`, `currency_code (TEXT NOT NULL DEFAULT 'USD')`, `purchased_at (DATE NULL)`, `expires_at (DATE NULL)`, `created_at`, `updated_at`, `archived_at`.
    - Constraints & Indexes: `UNIQUE (farm_id, input_catalog_id, lot_code) WHERE archived_at IS NULL`, `idx_inventory_lots_farm (farm_id)`.
28. **`cost_items`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `season_id (FK -> seasons.id NULL)`, `field_event_id (FK -> field_events.id NULL)`, `category (ENUM: seed, fertilizer, crop_protection, irrigation, labor, machinery, land, other)`, `description (TEXT NOT NULL)`, `amount (NUMERIC(12,2) NOT NULL)`, `currency_code (TEXT NOT NULL)`, `incurred_on (DATE NOT NULL)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`.
    - Indexes: `idx_cost_items_season (season_id, incurred_on DESC)`, `idx_cost_items_parcel (parcel_id)`.
29. **`harvests`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `season_id (FK -> seasons.id ON DELETE CASCADE)`, `harvested_on (DATE NOT NULL)`, `mass_kg (NUMERIC(12,2) NOT NULL)`, `moisture_pct (NUMERIC(5,2) NULL)`, `sale_price_per_kg (NUMERIC(10,4) NULL)`, `total_revenue (NUMERIC(14,2) NULL)`, `currency_code (TEXT NOT NULL)`, `grade_notes (TEXT NULL)`, `created_by (FK -> users.id)`, `created_at`, `updated_at`.
    - Indexes: `idx_harvests_season (season_id, harvested_on DESC)`, `idx_harvests_parcel (parcel_id)`.
30. **`advisories`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id ON DELETE CASCADE)`, `season_id (FK -> seasons.id NULL)`, `rule_code (TEXT NOT NULL)`, `rule_version (TEXT NOT NULL)`, `severity (ENUM: info, inspect, caution)`, `title (TEXT NOT NULL)`, `summary (TEXT NOT NULL)`, `thresholds_json (JSONB NOT NULL)`, `evidence_json (JSONB NOT NULL)`, `status (ENUM: active, acknowledged, dismissed, resolved)`, `provenance_json (JSONB NOT NULL)`, `created_at`, `updated_at`.
    - Indexes: `idx_advisories_parcel_status (parcel_id, status, created_at DESC)`.
31. **`field_tasks`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id NULL)`, `advisory_id (FK -> advisories.id NULL)`, `assigned_to_user_id (FK -> users.id NULL)`, `created_by (FK -> users.id)`, `title (TEXT NOT NULL)`, `description (TEXT NULL)`, `due_on (DATE NULL)`, `priority (ENUM: low, normal, high)`, `status (ENUM: open, in_progress, done, cancelled)`, `completed_at (TIMESTAMPTZ NULL)`, `completed_event_id (FK -> field_events.id NULL)`, `created_at`, `updated_at`, `archived_at`.
    - Indexes: `idx_field_tasks_farm_status (farm_id, status, due_on)`, `idx_field_tasks_assignee (assigned_to_user_id, status)`.
32. **`notification_preferences`**
    - Columns: `id (PK)`, `user_id (FK -> users.id ON DELETE CASCADE)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `email_digest_freq (ENUM: none, daily, weekly DEFAULT 'weekly')`, `alert_weather_frost (BOOLEAN DEFAULT true)`, `alert_device_offline (BOOLEAN DEFAULT true)`, `alert_task_assigned (BOOLEAN DEFAULT true)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (user_id, farm_id)`.
33. **`field_feedback`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `parcel_id (FK -> parcels.id NULL)`, `advisory_id (FK -> advisories.id NULL)`, `user_id (FK -> users.id)`, `target_type (ENUM: advisory, satellite_summary, water_balance, spray_window, general)`, `outcome (ENUM: accurate, partial, inaccurate, unclear)`, `comment (TEXT NULL)`, `created_at`, `updated_at`.
    - Indexes: `idx_feedback_farm (farm_id, created_at DESC)`.

### 4.8 Infrastructure
34. **`jobs`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id NULL)`, `parcel_id (FK -> parcels.id NULL)`, `job_type (ENUM: satellite_sync, soilgrids_fetch, weather_sync, water_balance, export_bundle, device_sim_tick)`, `status (ENUM: queued, running, succeeded, failed, cancelled)`, `payload_json (JSONB NOT NULL)`, `result_json (JSONB NULL)`, `error_message (TEXT NULL)`, `attempts (INT NOT NULL DEFAULT 0)`, `max_attempts (INT NOT NULL DEFAULT 3)`, `dispatched_via (TEXT NOT NULL)`, `started_at (TIMESTAMPTZ NULL)`, `finished_at (TIMESTAMPTZ NULL)`, `created_by (FK -> users.id NULL)`, `created_at`, `updated_at`.
    - Indexes: `idx_jobs_status_created (status, created_at)`, `idx_jobs_farm (farm_id, created_at DESC)`.
35. **`provider_cache`**
    - Columns: `id (PK)`, `provider_name (TEXT NOT NULL)`, `cache_key (TEXT NOT NULL)`, `response_json (JSONB NOT NULL)`, `fetched_at (TIMESTAMPTZ NOT NULL)`, `expires_at (TIMESTAMPTZ NOT NULL)`, `created_at`, `updated_at`.
    - Constraints & Indexes: `UNIQUE (provider_name, cache_key)`, `idx_provider_cache_expires (expires_at)`.
36. **`exports`**
    - Columns: `id (PK)`, `farm_id (FK -> farms.id ON DELETE CASCADE)`, `requested_by (FK -> users.id)`, `export_type (ENUM: parcel_bundle_zip, lab_comparison_csv, compliance_journal_csv, account_erasure_json)`, `status (ENUM: queued, ready, failed, expired)`, `storage_key (TEXT NULL)`, `checksum_sha256 (TEXT NULL)`, `expires_at (TIMESTAMPTZ NULL)`, `job_id (FK -> jobs.id NULL)`, `created_at`, `updated_at`.
    - Indexes: `idx_exports_farm_created (farm_id, created_at DESC)`.

---

## 5. REST (`/api/v1`) & WebSocket (`WS /api/v1/ws`) API Contract

### Canonical Provenance Envelope & Standardized Error Codes
Every scientific, agronomic, telemetry, and economic response embeds the `provenance` envelope defined in `docs/PROVENANCE_CONTRACT.md` using the 7 canonical `data_kind` values (`observed`, `forecast`, `reanalysis`, `satellite_derived`, `global_model`, `lab_measured`, `simulated`) and 6 `epistemic_badge` states (`ESTIMATED`, `MEASURED`, `SYNTHETIC`, `PROVISIONAL`, `INSUFFICIENT_INPUTS`, `UNAVAILABLE`).

All non-2xx responses return `{ "error": { "code": "<code_below>", "message": "...", "request_id": "...", "details": {...} } }`:
- `400 invalid_geometry` — Self-intersecting polygon, unclosed ring, out-of-bounds WGS84 coordinates, or non-polygon where polygon required.
- `401 unauthenticated` — Missing, expired, or revoked access/refresh token.
- `403 insufficient_scope` — Valid user lacks membership or required role (`owner`, `agronomist`, `operator`, `viewer`) on the target `farm_id`.
- `404 not_found` — Entity does not exist or is soft-deleted (`archived_at IS NOT NULL`); returned identically to prevent ID enumeration across farms.
- `409 duplicate_or_state_conflict` — Unique constraint violation (e.g., duplicate `sample_code`), idempotency mismatch, or invalid state transition.
- `422 invalid_input` — Pydantic validation failure (`extra="forbid"` violation, bad date range, invalid unit).
- `422 quota_exceeded` — Operation exceeds `farm_quotas` limits (`max_parcels`, `max_total_area_ha`, `max_devices`, `max_storage_mb`, `max_monthly_jobs`).
- `429 rate_limited` — Client or upstream provider rate cap exceeded (e.g., SoilGrids `<= 5 calls/min` guard).
- `503 provider_unavailable` — Upstream external provider unreachable or circuit-broken with no valid cache fallback.

### Grouped Endpoint Catalog
Every endpoint under `/api/v1/farms/{farm_id}/...` enforces centralized BOLA verification against `farm_memberships` and `farms.archived_at IS NULL`.

| Domain | Method & Path | Primary Tables | Min Role | Notes |
|---|---|---|---|---|
| **Health** | `GET /api/v1/health` | — | Public | DB ping + adapter mode status (`local` / `cloud`) |
| **Auth** | `POST /api/v1/auth/signup`, `POST /login`, `POST /refresh`, `POST /logout`, `POST /verify-email`, `POST /forgot-password`, `POST /reset-password` | `users`, `auth_sessions`, `email_tokens` | Public / Auth | Argon2id + rotating HTTP-only refresh cookie |
| **Profile & Privacy** | `GET /api/v1/me`, `PATCH /api/v1/me`, `GET /api/v1/me/notifications`, `PUT /api/v1/me/notifications`, `POST /api/v1/me/export`, `DELETE /api/v1/me` | `users`, `notification_preferences`, `exports`, `audit_events` | Auth | GDPR/DPDP portable export + account erasure |
| **Farms & RBAC** | `GET/POST /api/v1/farms`, `GET/PATCH/DELETE /api/v1/farms/{farm_id}`, `GET /api/v1/farms/{farm_id}/quota` | `farms`, `farm_memberships`, `farm_quotas` | Member / Owner | `DELETE` sets `archived_at`; `GET /quota` reads `farm_quotas` |
| **Members & Invites** | `GET /api/v1/farms/{farm_id}/members`, `PATCH/DELETE /members/{user_id}`, `GET/POST /invitations`, `POST /api/v1/invitations/accept`, `DELETE /invitations/{inv_id}` | `farm_memberships`, `farm_invitations`, `audit_events` | Owner | Email token invite flow |
| **Parcels & Import** | `GET/POST /api/v1/farms/{farm_id}/parcels`, `GET/PATCH/DELETE /parcels/{parcel_id}`, `POST /parcels/import` | `parcels`, `farm_quotas` | Viewer / Operator | Validates topology (`400 invalid_geometry`); enforces `farm_quotas` |
| **Farm Features** | `GET/POST /api/v1/farms/{farm_id}/features`, `PATCH/DELETE /features/{feature_id}` | `farm_features` | Viewer / Operator | Permanent infra (wells, ponds, tracks, hazards) |
| **Seasons & Presets** | `GET /api/v1/crop-presets`, `POST /farms/{farm_id}/crop-presets`, `GET/POST /farms/{farm_id}/parcels/{parcel_id}/seasons`, `PATCH/DELETE /seasons/{season_id}` | `crop_presets`, `seasons` | Viewer / Operator | Links crop $K_c$ and GDD parameters |
| **Satellite & Tiles** | `POST /api/v1/farms/{farm_id}/parcels/{parcel_id}/satellite/sync`, `GET /satellite/scenes`, `GET /satellite/indices`, `GET /satellite/rasters/{asset_id}/url` | `satellite_scenes`, `index_summaries`, `raster_assets`, `jobs` | Viewer / Operator | Dispatches async worker job; returns presigned WebP URL via `RasterDeliveryAdapter` |
| **Weather & Spray** | `GET /api/v1/farms/{farm_id}/parcels/{parcel_id}/weather`, `POST /weather/sync`, `GET /spray-windows` | `weather_records`, `provider_cache`, `jobs` | Viewer / Operator | Open-Meteo + NASA POWER; returns `delta_t_c`, wind, rain workability |
| **Water Balance & GDD** | `GET /api/v1/farms/{farm_id}/parcels/{parcel_id}/water-balance`, `POST /water-balance/recompute` | `water_balances`, `seasons`, `crop_presets`, `weather_records`, `field_events` | Viewer / Operator | Returns `INSUFFICIENT_INPUTS` if sowing date, $K_c$, or AWC missing |
| **Soil & Lab CSV** | `GET /api/v1/farms/{farm_id}/parcels/{parcel_id}/soil/baseline`, `POST /soil/baseline/sync`, `GET/POST /soil/samples`, `POST /soil/samples/import-csv`, `GET/POST /soil/samples/{sample_id}/results` | `soil_estimates`, `soil_samples`, `soil_lab_results`, `provider_cache`, `jobs` | Viewer / Operator | Strictly separate baseline vs. lab endpoints; `<= 5/min` SoilGrids guard |
| **Devices & Telemetry** | `GET/POST /api/v1/farms/{farm_id}/devices`, `PATCH/DELETE /devices/{device_id}`, `POST /devices/{device_id}/simulate`, `POST /api/v1/telemetry/ingest`, `GET /farms/{farm_id}/parcels/{parcel_id}/readings` | `devices`, `sensor_readings`, `farm_quotas` | Viewer / Operator / Device Key | `ingest` uses device API key (`X-Device-Key`); `simulate` marks `is_simulated` + `SYNTHETIC` |
| **Scouting & Attachments** | `GET/POST /api/v1/farms/{farm_id}/parcels/{parcel_id}/events`, `PATCH/DELETE /events/{event_id}`, `POST /events/{event_id}/attachments/presign`, `POST /events/{event_id}/attachments/confirm` | `field_events`, `attachments`, `farm_quotas` | Viewer / Operator | Uses `client_idempotency_key`; direct-to-storage presigned upload + EXIF strip |
| **Input Catalog & Inventory** | `GET/POST /api/v1/farms/{farm_id}/inputs`, `PATCH/DELETE /inputs/{input_id}`, `GET/POST /inventory-lots`, `PATCH/DELETE /inventory-lots/{lot_id}`, `GET /compliance-journal` | `input_catalog`, `inventory_lots`, `field_events` | Viewer / Operator | Tracks PHI/REI and lot deductions |
| **Economics** | `GET/POST /api/v1/farms/{farm_id}/parcels/{parcel_id}/costs`, `GET/POST /harvests`, `GET /seasons/{season_id}/economics` | `cost_items`, `harvests`, `water_balances` | Viewer / Operator | Margin/ha, cost/kg, WUE; `INSUFFICIENT_INPUTS` if harvest/cost missing |
| **Advisories & Tasks** | `GET /api/v1/farms/{farm_id}/advisories`, `PATCH /advisories/{advisory_id}`, `GET/POST /farms/{farm_id}/tasks`, `PATCH/DELETE /tasks/{task_id}` | `advisories`, `field_tasks` | Viewer / Operator | Screening advisories (`PROVISIONAL`) + task delegation |
| **Calibration & Residuals** | `GET/POST /api/v1/farms/{farm_id}/parcels/{parcel_id}/calibrations`, `GET /calibrations/residuals` | `parcel_calibrations`, `water_balances`, `sensor_readings` | Agronomist / Owner | Compares baseline vs. calibrated residual RMSE |
| **Exports, Jobs & Feedback** | `POST /api/v1/farms/{farm_id}/exports`, `GET /exports/{export_id}`, `GET /jobs/{job_id}`, `GET /api/v1/methodology`, `POST /api/v1/farms/{farm_id}/feedback` | `exports`, `jobs`, `field_feedback` | Viewer / Operator | Presigned export downloads; methodology catalog |
| **WebSocket** | `WS /api/v1/ws` | `auth_sessions`, `farm_memberships`, `jobs`, `sensor_readings`, `advisories` | Auth | Client sends `{ "action": "subscribe", "farm_id": "..." }`; server enforces BOLA membership before streaming `job.updated`, `reading.created`, `advisory.created` |

---

## 6. Free & Open Data Integration Map

| Provider | Data & Role | Rate Limit & Caching Key | Terms & Commercial Warning | Failure / Fallback Policy |
|---|---|---|---|---|
| **Microsoft Planetary Computer STAC (Sentinel-2 L2A)** | Optical & SWIR bands (`B02`, `B03`, `B04`, `B05`, `B08`, `B11`, `SCL`) | Respect SAS token TTL; cache STAC search results in `provider_cache` by `(stac_collection, parcel_geohash, date_window)` (6h TTL) | Free, open access (`Contains modified Copernicus Sentinel data [2026]`; non-endorsement required) | Mark job `failed` with retry backoff; never fabricate indices on timeout (`503 provider_unavailable`) |
| **Open-Meteo** | 7-day hourly forecast & recent archive (`ET0`, precip, temp, wind, RH) | Cache by `(lat_round_2, lon_round_2, forecast_date)` in `provider_cache` (3h TTL) | CC BY 4.0. **Hosted free API is strictly non-commercial**; commercial deployments require paid Open-Meteo plan or self-hosting | Fallback to last valid cached forecast marked `ESTIMATED` + stale timestamp warning; or NASA POWER for historical window |
| **NASA POWER** | Historical daily agroclimatology (`Tmin`, `Tmax`, solar radiation, precip, RH) | Cache by `(lat_round_1, lon_round_1, start_date, end_date)` (7d TTL) | Public domain / U.S. Gov (LaRC attribution required) | Surface `missing_days` in `uncertainty`; withhold water balance if gap exceeds threshold |
| **ISRIC SoilGrids v2.0** | 250 m static soil baselines (6 depths, Q0.05/Q0.50/Q0.95) | Hard client rate limit `<= 5 calls/min`; cache permanently (90d TTL) by `(grid_cell_250m, property, depth)`. **Never trigger on map click** | CC BY 4.0; modeled prediction, NOT field lab data | Queue backoff (`429 rate_limited`); parcel remains usable using manual `lab_measured` imports |
| **SRTM / Open-Elevation** | Parcel elevation (`elevation_m`) | One-time fetch per parcel creation/edit; cached on `parcels.elevation_m` | Open elevation datasets | Nullable `elevation_m`; FAO-56 notes sea-level psychrometric assumption if missing |
| **PMTiles / OpenStreetMap** | Vector basemaps & road/water context | Static CDN/object-storage PMTiles range requests | `© OpenStreetMap contributors` (ODbL) visible in map footer | Fallback to clean Warm Alabaster `#F7F8F5` vector grid if tile CDN unreachable |
| **Resend / Mailpit** | Transactional auth & digest emails | Free-tier daily/monthly cap tracked in `EmailAdapter` | Resend free tier subject to provider quota | Log failure in `jobs`/`audit_events`; auth tokens remain inspectable in local Mailpit |

---

## 7. Daylight UI/UX Sitemap & Design System Spec

### Complete Route Map
- **Public & Demo:** `/`, `/demo`, `/legal/terms`, `/legal/privacy`, `/legal/data-attributions`
- **Authentication:** `/login`, `/signup`, `/verify-email`, `/forgot-password`, `/reset-password`
- **Authenticated Workspace:**
  - `/app` (Farm selector & workspace home)
  - `/app/farms/[farmId]` (Farm overview, members, quotas, tasks, feature inventory)
  - `/app/parcels/[parcelId]` (Parcel analytical overview: indices, weather, water balance, soil comparison, economics)
  - `/app/parcels/[parcelId]/map` (Full-bleed map workspace + overlay scrubber + feature tools)
  - `/app/parcels/[parcelId]/scouting` (Timeline, offline-queued scouting logs, attachments)
  - `/app/seasons/[seasonId]` (Season agronomy, inputs, harvests, gross margin/ha, WUE)
  - `/app/compare` (Multi-parcel / multi-date spectral and yield comparison)
  - `/app/research` (Formula transparency, method versions, provenance & residual inspector)
  - `/app/settings/profile`, `/app/settings/farm`, `/app/settings/notifications`, `/app/settings/privacy`

### 3-Zone Desktop & Mobile Spatial Rules
- **Desktop (`>= 1024px`):**
  1. **Left Slim Rail (`56px`):** Farm switcher, Map, Parcels, Tasks, Research, Settings (`lucide-react` icons only).
  2. **Center Map Canvas (`>= 70%` viewport width):** Full-bleed MapLibre GL JS canvas with protected corner lanes (`top-left` parcel jump `/` + layer pills; `top-right` draw tools `D`/`F` + scale/compass; `bottom-left` timeline scrubber `[`/`]`; `bottom-right` OSM/Copernicus attribution).
  3. **Right Contextual Inspection Drawer (`360–420px`, collapsible with `Esc`):** Tabs for Overview, Indices, Weather/Spray, Water, Soil (Baseline vs. Lab), Telemetry, Events/Economics — every card displays an `epistemic_badge`, `observed_at`, and `source_name`.
- **Mobile (`< 1024px`):** Full-viewport map with snap-height bottom sheet (`collapsed` 22%, `half` 50%, `expanded` 90%) and large `>= 44px` outdoor tap targets for offline field scouting.

### Daylight Tokens & Shortcuts
Strictly enforced per `AGENTS.md`: `#F7F8F5` Warm Alabaster canvas, `#FFFFFF` cards, `#F0F2EC` muted surfaces, `1px solid #E2E5DD` borders, `#155734` Deep Field Pine primary, `#1DB954` Meadow Green active selection/live indicator, 12-color semantic parcel palette (`1.5px` white border + `22%` fill), `Plus Jakarta Sans` + `Inter` + `JetBrains Mono` (`tabular-nums`), and keyboard shortcuts `D`, `F`, `/`, `[`, `]`, `Esc`.

---

## 8. Security, Privacy & Observability Baseline

- **Authentication & Sessions:** Passwords hashed with Argon2id; short-lived JWT access tokens in memory paired with `HttpOnly`, `SameSite=Lax`, `Secure` rotating refresh cookies (`auth_sessions.token_family_id` detects reuse and revokes the family).
- **BOLA & Input Hardening:** Every farm-scoped FastAPI route depends on `require_farm_role(min_role)` checking `farm_memberships` and `farms.archived_at IS NULL`. All request models set `ConfigDict(extra="forbid")`; all responses enforce `response_model`.
- **Media & Storage Hygiene:** Client photo uploads go directly to Object Storage via short-lived presigned `PUT` URLs (`<= 10 MB`, image MIME allowlist); worker strips GPS/camera EXIF metadata (`exif_stripped = true`) and re-encodes sanitized derivatives.
- **Web Security:** Next.js runs on Node 22+ LTS with `import "server-only"` on credential/session helpers, strict `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, and zero private secrets in `NEXT_PUBLIC_*`.
- **Observability:** Structured JSON logs emitted with `request_id`, `user_id` (hashed/UUID), `farm_id`, `job_id`, latency, and status code; zero PII or raw tokens logged.
- **GDPR / DPDP Lifecycle:** Users can request a full JSON/CSV archive (`/api/v1/me/export`) and execute irreversible account deletion (`/api/v1/me`) anonymizing/purging PII while preserving explicit `audit_events` integrity constraints.
- **Email Deliverability:** Production custom domain configures SPF, DKIM, DMARC (`p=quarantine` -> `p=reject`), and a dedicated custom `MAIL FROM` subdomain matching Resend DNS records.

---

## 9. Cost & Licensing Reality

- **Codebase License:** LoamGrid source code is licensed under **Apache-2.0**. All bundled Python and Node dependencies must hold permissive licenses (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `MPL-2.0`). PostGIS operates solely as an external database service over TCP.
- **External Dataset Licenses:** External scientific datasets retain their original licenses (`NOTICE`): Copernicus Sentinel-2 (open with attribution & non-endorsement), Open-Meteo (**CC BY 4.0, free hosted API is non-commercial only**), NASA POWER (public domain with citation), ISRIC SoilGrids v2.0 (CC BY 4.0), and OpenStreetMap (ODbL).
- **Hosted Free-Tier Caveat:** Cloud services (Neon, Cloudflare Pages/Vercel, Render Free, GitHub Actions, Resend) change free-tier quotas, sleep policies, and bandwidth allowances over time. LoamGrid's four-adapter architecture ensures zero vendor lock-in: any free tier can be swapped or moved to self-hosted Docker Compose without rewriting domain logic.
