# LoamGrid 20-Phase Delivery Tracker

LoamGrid is delivered across **20 incremental phases** organized into three milestone releases:
- **Release 1 — Scientific MVP:** Phases 1–11 + 15A
- **Release 2 — Field-Ready Operations & Calibration:** Phases 12–15B
- **Release 3 — Hardened Public Production:** Phases 16–20

---

## Release 1: Scientific MVP (Phases 1–11 + 15A)

### Phase 1: Clean-Room Governance, Licensing & Canonical Specification
- **Deliverables:**
  - [x] `LICENSE` (Apache-2.0, `Copyright 2026 Om Bhalodiya (https://github.com/ombhalodiya21)`)
  - [x] `NOTICE` (Copernicus Sentinel-2, Open-Meteo CC BY 4.0 non-commercial note, NASA POWER, ISRIC SoilGrids v2.0, OpenStreetMap ODbL, V2 PlantVillage placeholder)
  - [x] `.gitignore`, `.gitattributes` (LF enforcement with `.ps1` CRLF), `.editorconfig`
  - [x] `AGENTS.md` and `.github/copilot-instructions.md`
  - [x] `docs/PROVENANCE_CONTRACT.md` (Pydantic v2, TypeScript, and 5 JSON examples)
  - [x] `docs/ARCHITECTURE.md` (9 sections, 36 tables, full REST/WS contract, error codes)
  - [x] `docs/PHASE_TRACKER.md`, `docs/adr/0001-dual-target-zero-cost-stack.md`, `README.md`
- **Exit Gate (Verified):**
  - [x] All 4 cross-document consistency checks pass (Schema <-> API, Provenance enums & error codes, Clean-Room & Anti-Slop scan, Attribution parity) with zero application source files created prematurely.

### Phase 2: Monorepo Scaffolding, Dual-Target Local Dev Stack & Four Adapters
- **Deliverables:**
  - [x] `apps/web` (Next.js 16 App Router, Node 24 LTS, `Plus Jakarta Sans` / `Inter` / `JetBrains Mono`, OpenAPI TypeScript codegen)
  - [x] `apps/api` (FastAPI Control Plane with Pydantic v2 `extra="forbid"`, structured JSON logging, `/api/v1/health`, `/api/v1/methodology`)
  - [x] `apps/worker` (Python worker CLI `poll` + `run-once --drain`, `FOR UPDATE SKIP LOCKED`, stale-job reclaimer, `system.noop_health`)
  - [x] `infra/docker-compose.yml` (PostGIS 18, SeaweedFS S3, Mailpit, API, Worker, Web) + `.env.example`
  - [x] Shared `packages/loamgrid_core` (`ProvenanceEnvelope`, `jobs` + `provider_cache` Alembic bootstrap migration, `StorageAdapter`, `JobDispatcher`, `RasterDeliveryAdapter`, `EmailAdapter`)
  - [x] CI workflow (`.github/workflows/ci.yml`) + local check scripts (`scripts/check.ps1`, `scripts/check.sh`)
- **Exit Gate (Verified):**
  - [x] `docker compose up` boots all 6 containers cleanly; `/api/v1/health` reports healthy DB & SeaweedFS wiring; zero dark-mode classes or forbidden dependency licenses; tagged `v0.2.0-phase-02`.

### Phase 3: Strict Light-Mode Design System, i18n Shell & Epistemic Primitives
- **Deliverables:**
  - [x] Daylight CSS tokens (`apps/web/src/styles/tokens.css`) with WCAG 2.1 AA >= 4.5:1 verified contrast and `color-scheme: light only`
  - [x] Prefix-free `next-intl` scaffolding (`apps/web/messages/en.json`, `apps/web/src/i18n/request.ts`, `createNextIntlPlugin`)
  - [x] Clean-room brand marks (`LoamGridMark`, `LoamGridWordmark`) & accessible Radix UI primitives (`button`, `card`, `badge`, `input`, `popover`, `sheet`, `tabs`, `tooltip`, `skeleton`)
  - [x] Epistemic & provenance primitives (`EpistemicBadge`, `ProvenanceStrip`, `ProvenancePopover`, `AsyncJobPill`, `DataPanel`, `ColdWakeBanner`, global `MethodologyDrawer` with `M`/`Esc` shortcuts)
  - [x] Light Apache ECharts wrapper (`LoamGridChart` + modeled/measured/synthetic series builders) & MapLibre cartography constants (`cartography.ts`, `ParcelListRowPreview`)
  - [x] Upgraded `/` diagnostics shell & `/design-system` verification gallery
- **Exit Gate (Verified):**
  - [x] `vitest` (22/22 tests including WCAG AA contrast & anti-slop scan), `tsc --noEmit`, `eslint .`, `next build`, and `scripts/check.ps1` pass with zero OpenAPI drift. *(Domain table migrations for the 36-table schema land incrementally with Phases 4–14.)*

### Phase 4: Authentication, Email Verification, Sessions & Public Demo Sandbox
- **Deliverables:**
  - [x] Alembic migration `0002_auth_identity_and_audit` (`users`, `auth_sessions`, `email_tokens`, `audit_events` with nullable `farm_id` reserved for Phase 5)
  - [x] Argon2id signup/login/refresh/logout, single-use `EmailAdapter` verification & password reset tokens, rotating `HttpOnly` refresh cookies with `family_id` reuse detection, CSRF/Origin guards, and zero-Redis rate limiting
  - [x] Profile API (`GET`/`PATCH /api/v1/me`) and zero-login seeded Public Demo (`/api/v1/demo/workspace`) returning canonical `ProvenanceEnvelope` payloads
  - [x] Light Editorial Landing Page (`/`), `/status` Diagnostics, `/demo` Public Demo Sandbox, split-screen Auth routes (`/login`, `/signup`, `/verify-email`, `/forgot-password`, `/reset-password`), protected `/app` shell, and `/app/settings/profile`
- **Exit Gate (Verified):**
  - [x] `pytest` security/profile/demo/migration suite (26 passed, 1 live-integration skipped), Vitest (52 passed), and 4-viewport Playwright layout smoke suite (28 passed) pass with zero OpenAPI/TypeScript drift.

### Phase 5: Multi-Farm RBAC, Cooperative Invitations & Quotas
- **Deliverables:**
  - [x] Alembic migration `0003_farms_rbac_invitations_quotas` (`farms`, `farm_memberships`, `farm_invitations`, `farm_quotas`, and `audit_events.farm_id` FK -> `farms.id` with clean downgrade)
  - [x] Centralized FastAPI BOLA dependency (`FarmPermission`, `require_farm_permission`, WebSocket-ready `authorize_farm_access`), atomic ownership transfer, last-admin/owner guards, signed single-use cooperative invitations (`EmailAdapter`), and `QuotaService`
  - [x] Frontend `FarmProvider`, `FarmSwitcher`, `CreateFarmDialog`, `QuotaUsageCard`, `/app` multi-farm directory, `/app/farms/[farmId]` workspace shell, `/app/settings/members`, and scanner-safe `/invitations/accept`
- **Exit Gate (Verified):**
  - [x] Backend BOLA/invitation/quota/migration `pytest` suite (39 passed, 1 live-integration skipped), Vitest (64 passed), 4-viewport Playwright layout smoke suite (32 passed), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift.

### Phase 6: Parcel GIS, Permanent Farm Features & Daylight Map Shell
- **Deliverables:**
  - [x] Parcel CRUD + GeoJSON import + PostGIS-native topology validation (`400 invalid_geometry`) + geodesic ha & centroid-derived UTM perimeter calculation (`0004_parcels_features_seasons_presets.py`)
  - [x] `farm_features` CRUD (`Point`, `LineString`, `Polygon` infrastructure: irrigation pipes, drains, gates, bore wells, sheds, tracks, hazards)
  - [x] 3-zone desktop daylight map workspace (`>= 70%` canvas, MapLibre GL JS + PMTiles + Terra Draw, 12-color palette, corner lanes, shortcuts `D`, `F`, `/`, `Esc`, deep-links `/app/parcels/[parcelId]` and `/app/parcels/[parcelId]/map`)
  - [x] Global `crop_presets` seed catalog (8 FAO-56 Table 12 presets) + multi-year `seasons` CRUD (`planned`, `active`, `harvested`, `archived`)
- **Exit Gate (Verified):**
  - [x] Authenticated user draws and saves a parcel + farm feature in under 60 seconds; backend PostGIS/RBAC/quota `pytest` suite (52 passed), Vitest (77 passed), Playwright 4-viewport smoke suite (36 passed), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift.

### Phase 7: Durable Async Job Queue, Provider Cache & Resilient External Adapters
- **Deliverables:**
  - [x] Alembic migration `0005_async_enrichment_circuits_and_dedupe` (`jobs` extensions with active `uq_jobs_active_dedupe_key` partial unique index, `provider`, `progress_pct`, `stage_label`, `triggered_by_user_id`; Postgres-backed `provider_circuits` and `provider_rate_windows`; composite parcel/farm job indexes)
  - [x] Shared resilience core (`packages/loamgrid_core/src/loamgrid_core/providers/`): `ProviderPolicy`, deterministic `cache_keys`, `PostgresCircuitBreaker`, `PostgresRateLimiter`, `ProviderCacheService` with stale-while-error fallback, and `BaseProviderClient` (`httpx` timeouts, polite `User-Agent`, `Retry-After` jittered retries)
  - [x] Non-blocking parcel enrichment hooks (`enrichment.weather_sync`, `enrichment.soil_baseline`, `enrichment.satellite_discovery`) on create, boundary update, and GeoJSON import with STAC quota-safe degradation
  - [x] BOLA-scoped Job & Provider Status APIs (`GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/retry`, `GET /api/v1/farms/{farm_id}/jobs`, `GET /api/v1/parcels/{parcel_id}/jobs`, `POST /api/v1/parcels/{parcel_id}/enrichment/refresh`, `GET /api/v1/providers/status`) + OpenAPI/TS zero-drift sync
  - [x] Worker orchestration handlers (`enrichment_stubs.py`) + `.github/workflows/worker-drain.yml` for `$0` GitHub Actions runner drain
  - [x] Visibility-aware polling (`useParcelJobs`), live `ParcelEnrichmentPanel` with `AsyncJobPill` + manual `Retry` / `Refresh data`, and degraded provider circuit banners on `/status` and workspace
- **Exit Gate (Verified):**
  - [x] `pytest` (`test_provider_resilience.py`, `test_jobs_and_enrichment.py`, `test_enrichment_worker.py`, `test_migrations.py`; 65 passed, 2 skipped live-integration), Vitest (83 passed), 4-viewport Playwright smoke (36 passed), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift and zero heavy raster deps in `apps/api`.

### Phase 8: Agro-Weather (Open-Meteo + NASA POWER), Spray Windows & FAO-56 Water Balance / GDD
- **Deliverables:**
  - [x] Alembic migration `0006_weather_and_water_balance` (`weather_records`, `water_balances`, `weather_data_kind`, `weather_granularity`, `water_balance_status`)
  - [x] Pure-Python `loamgrid_core.agromet` engines (`fao56.py`, `gdd.py`, `spray_windows.py`, `disease_screening.py`) using Python stdlib `math` only
  - [x] Open-Meteo Forecast + Archive (`reanalysis` 30-day TTL) and NASA POWER (`-999` sentinel sanitized) connectors built on `BaseProviderClient` replacing `enrichment.weather_sync` stub
  - [x] BOLA-scoped `/weather`, `/spray-windows`, `/water-balance`, `/gdd`, and `/disease-screening` APIs with canonical `ProvenanceEnvelope`, synced `/api/v1/methodology`, and OpenAPI/TS contracts
  - [x] Daylight `Weather & Water` inspector tab (`SprayWindowTimeline`, `WaterBalancePanel` with `LoamGridChart` `connectNulls: false`, `GddPhenologyCard`, `DiseaseScreeningCard`) honoring Metric/Imperial units and `INSUFFICIENT_INPUTS` / `UNAVAILABLE` / `PROVISIONAL` states
- **Exit Gate (Verified):**
  - [x] Deterministic FAO-56 textbook & Gujarat winter wheat CSV fixtures, worker `MockTransport` + NASA POWER `-999` fallback tests, API BOLA/provenance tests, Vitest (88 passed), 4-viewport Playwright smoke (36 passed), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift and zero heavy raster deps in `apps/api` or `loamgrid_core`.

### Phase 9: ISRIC SoilGrids v2.0 Baseline vs. Laboratory Soil Assays
- **Deliverables:**
  - [x] Alembic migration `0007_soil_intelligence` (`soil_estimates`, `soil_samples`, `soil_lab_results`, and Postgres ENUMs)
  - [x] Pure-Python `loamgrid_core.soil` informatics modules (`soilgrids_units.py`, `lab_csv_parser.py`, `nutrient_balance.py`) using Python stdlib `csv` and `math` only
  - [x] Rate-limited (`<= 5 calls/min`) + 90-day spatial cell-cached SoilGrids v2.0 worker connector (`BaseProviderClient`, stale-while-error fallback) replacing `enrichment.soil_baseline` stub
  - [x] BOLA-scoped Soil APIs (`soil/estimates`, `soil/samples`, `soil/samples/import-csv` with `dry_run`, `soil/lab-csv-template`, `soil/comparison`, `soil/nutrient-balance`) enforcing PostGIS `ST_DWithin(50 m)` and hard `ESTIMATED` vs `MEASURED` separation, synced `/api/v1/methodology`, and OpenAPI/TS contracts
  - [x] Daylight `Soil` tab (`SoilBaselineCard`, `SoilComparisonChart`, `SoilLabSamplesPanel`, `SoilLabCsvImportDialog`, `NutrientBalanceCard`) + toggleable `Soil samples` pin layer in `FarmLivingMap`
- **Exit Gate (Verified):**
  - [x] Deterministic SoilGrids `d_factor` & CSV validation `pytest` fixtures, worker `MockTransport` spatial-cell dedupe & rate-limit/stale-cache tests, API PostGIS/BOLA tests, Vitest (94 passed), 4-viewport Playwright smoke (36 passed), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift and zero heavy deps in `apps/api` or `loamgrid_core`.

### Phase 10: Copernicus Sentinel-2 L2A Worker & Clipped WebP Overlays
- **Deliverables:**
  - [x] Alembic migration `0008_satellite_remote_sensing` (`satellite_scenes`, `raster_assets`, `index_summaries`) + pure-Python spectral change screening (`loamgrid_core.satellite.anomalies`)
  - [x] Worker-only raster pipeline (`apps/worker/src/loamgrid_worker/raster/`) with PB 04.00+ `-1000` radiometric offset, versioned SCL cloud/shadow/snow masking (`scl-mask-v1.0`), `valid_pixel_fraction` gating, NDVI/NDMI/EVI/NDRE zonal stats, masked Float32 COG, and `EPSG:3857`-aligned RGBA WebP overlays
  - [x] Planetary Computer STAC + 30-min cached SAS connector (`BaseProviderClient`) replacing `enrichment.satellite_discovery` stub with farm `max_storage_mb` quota guard
  - [x] BOLA-scoped `/satellite/scenes`, `/satellite/scenes/{id}`, `/satellite/timeseries`, `/satellite/anomalies` APIs, `RasterDeliveryAdapter` (`webp_overlay` & `titiler`), live `storage_mb_used` in `QuotaService`, synced `/api/v1/methodology`, and OpenAPI/TS contracts
  - [x] MapLibre `spectral-overlay-slot` overlay (below parcel borders, surviving `Map | Satellite` basemap switches), `SpectralOverlayControls`, `SceneTimelineStrip` (`[`/`]`), `SpectralTrendChart` (`connectNulls: false`), `SatelliteAlertsCard`, and `ParcelSatelliteTab`
- **Exit Gate (Verified):**
  - [x] Deterministic synthetic GeoTIFF PB 04.00+ & SCL gating `pytest`, worker STAC `MockTransport` `pytest`, API BOLA/delivery/quota `pytest`, Vitest (`102 passed`), 4-viewport Playwright smoke (`36 passed`), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift and zero heavy raster deps in `apps/api` or `loamgrid_core`.

### Phase 11: IoT Telemetry, Virtual Simulator & WebSocket Live Stream
- **Deliverables:**
  - [x] Alembic migration `0009_devices_and_sensor_readings` (`devices`, `sensor_readings`, `device_type`, `device_status`, `sensor_data_kind`, `sensor_metric_code`)
  - [x] Pure-Python telemetry validation (`loamgrid_core.telemetry.validation`, `telemetry-ingest-v1.0`) & deterministic Virtual Sensor Simulator (`drought`, `rain`, `irrigation`, `virtual-sensor-sim-v1.0`, strictly `data_kind="simulated"` / `SYNTHETIC`)
  - [x] Shared MQTT-ready `TelemetryIngestionService.ingest_batch()`, device CRUD + credential rotation (SHA-256 `credential_hash`, 50 m PostGIS `ST_DWithin` parcel proximity), manual observed readings (`MEASURED`), hardware `POST /api/v1/telemetry/ingest` (`X-Device-Code` + `X-Device-Secret`), and bounded in-memory `WebSocketBroker`
  - [x] Two-step authenticated WebSocket (`POST /api/v1/ws/ticket` + `WS /api/v1/ws`) with Origin check, 60 s single-use ticket consumption before `accept()`, and `authorize_farm_access()` per-topic BOLA enforcement + synced `/api/v1/methodology` & OpenAPI/TS contracts
  - [x] Frontend `useTelemetryStream` (WS + visibility pause + 10 s REST fallback), MapLibre toggleable `Sensors` pin layer (hardware vs. virtual nodes), and daylight `Sensors & IoT` tab (`DeviceListCard`, `AddReadingDialog`, `VirtualSimulatorPanel`, `TelemetryChartCard`, `ParcelSensorsTab`)
- **Exit Gate (Verified):**
  - [x] Deterministic telemetry validation & simulator `pytest`, API PostGIS/BOLA/MQTT-ingest `pytest`, authenticated WebSocket BOLA & broadcast `pytest` (128 passed, 2 skipped live-integration), Vitest (`108 passed`), 4-viewport Playwright smoke (`36 passed`), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift and zero heavy raster/MQTT deps in `apps/api` or `loamgrid_core`.

### Phase 15A: Early Export Slice — Research Workspace & Provenance-Complete Async Exports
- **Deliverables:**
  - [x] Alembic migration `0010_research_exports` (`research_exports`, `export_format`, `export_status`) + `StorageAdapter.presign_get(..., download_filename=...)` + `EXPORT_*` config
  - [x] Pure-Python stdlib provenance export module (`loamgrid_core.exports`: `csv_safety.py`, `domains.py`, `manifest.py`, `serializers.py` for RFC 7946 GeoJSON, CSV-ZIP with `provenance_manifest.json` + `ATTRIBUTIONS.txt`, and JSON)
  - [x] Worker `export.research_bundle` handler (`apps/worker/src/loamgrid_worker/handlers/research_export.py`) with SHA-256 checksum, farm storage quota check, S3 upload/rollback, and `prune_expired_research_exports()` in `maintenance.py`
  - [x] BOLA-scoped Export APIs (`POST /api/v1/exports`, `GET /api/v1/farms/{farm_id}/exports`, `GET /api/v1/exports/{export_id}`, `GET /api/v1/exports/{export_id}/download`, `DELETE /api/v1/exports/{export_id}`), live `storage_mb_used` in `QuotaService`, synced `/api/v1/methodology` (`research-export-v1.0`), and OpenAPI/TS contracts
  - [x] Daylight `/app/research` workspace (`ExportBuilderCard`, `ProvenanceManifestPreview`, `ExportHistoryTable`, `useFarmExports` visibility-aware polling) + `Research` slot in `AppLeftRail`
- **Exit Gate (Verified):**
  - [x] Pure-Python serializer/CSV-safety `pytest`, worker export/quota/pruner `pytest`, API BOLA/role-matrix/download/quota/migration `pytest` (`141 passed, 2 skipped`), Vitest (`115 passed`), 4-viewport Playwright smoke (`36 passed`), and `./scripts/check.ps1` pass with zero OpenAPI/TypeScript drift and zero heavy deps (`pandas`/`numpy`/`rasterio`) in `apps/api` or `loamgrid_core`.

---

## Release 2: Field-Ready Operations & Calibration (Phases 12–15B)

### Phase 12: Offline-Capable PWA Scouting & EXIF-Stripped Attachments
- **Deliverables:**
  - [x] Alembic migration `0011_field_events_attachments` (`field_events`, `attachments`), pure-Python magic-byte sniffer & validation (`loamgrid_core.scouting`), and `StorageAdapter` `presign_put` / `head_object` / `get_byte_range` (path-style, zero `x-amz-acl`)
  - [x] Worker-only Pillow EXIF/GPS stripper & WebP thumbnailer (`attachment.sanitize_exif`) + `sweep_abandoned_attachment_staging()` (> 24h)
  - [x] BOLA-scoped `/field-events` & `/attachments` APIs with `(farm_id, client_event_id)` idempotency, `409 sync_conflict`, PostGIS `ST_DWithin(50 m)`, live `storage_mb_used` in `QuotaService`, synced `/api/v1/methodology` (`field-scouting-v1.0`), and OpenAPI/TS zero-drift contracts
  - [x] Installable daylight PWA (`public/manifest.webmanifest`, `public/sw.js` with `<= 250` tile cache), user-partitioned IndexedDB offline queue (`clearUserOfflineData` on logout), conflict-safe auto-sync, `GpsAccuracyBadge`, toggleable `Scouting` map pins, and `/app/parcels/[parcelId]/scouting` (`>= 48px` outdoor tap targets)
- **Exit Gate (Verified):**
  - [x] Duplicate offline replay returns `200 idempotent_replay=True` without double-inserts; uploaded GPS JPEG contains zero EXIF tags after worker confirmation; `pytest` (`158 passed, 2 skipped`), Vitest (`121 passed`), Playwright 4-viewport smoke (`36 passed`), `preflight_release1.py --mode repo-audit`, and `./scripts/check.ps1` pass cleanly with zero heavy deps in `apps/api` or `loamgrid_core`.

### Phase 13: Input Catalog, Inventory Lots, Application Logs, Costs & Harvests
- **Deliverables:**
  - [x] Alembic migration `0012_operations_inventory_econ` (`input_catalog`, `inventory_lots`, `application_logs`, `cost_entries`, `harvest_records`) and pure-Python `Decimal` stdlib accounting + PHI/REI label-interval math (`loamgrid_core.operations`, `farm-economics-v1.0`)
  - [x] Row-locked inventory lot drawdown (`SELECT ... FOR UPDATE`) & archive-reversal service, auto-generated `CostEntry`, live Phase 8.5 FAO-56 `irrigation_mm` water-balance bridge, and applied NPK `kg/ha` bridge for Phase 9 `NutrientBalanceCard`
  - [x] BOLA-scoped `/catalog`, `/inventory-lots`, `/applications`, `/applied-nutrients`, `/costs`, `/harvests`, and currency-isolated `/economics` APIs with synced `/api/v1/methodology` and OpenAPI/TS zero-drift contracts
  - [x] Daylight `/app/operations` workspace (6-slot desktop + 5-slot mobile `AppLeftRail`), `ParcelOperationsTab`, `SeasonEconomicsCard` (`LoamGridChart`), and 1-click applied NPK pre-fill in `NutrientBalanceCard`
- **Exit Gate (Verified):**
  - [x] Missing harvest/price inputs return `INSUFFICIENT_INPUTS`; multi-currency entries stay strictly isolated; `pytest` (`169 passed, 2 skipped`), Vitest (`128 passed`), Playwright 4-viewport smoke (`36 passed`), `preflight_release1.py --mode repo-audit`, and `./scripts/check.ps1` pass cleanly with zero heavy deps in `apps/api` or `loamgrid_core`.

### Phase 14: Cooperative Invitations, Screening Advisories & Task Delegation
- **Deliverables:**
  - [x] Alembic migration `0013_advisories_tasks_and_digests.py` (`advisories`, `field_tasks`, `notification_preferences`, `digest_deliveries` with partial unique fingerprint & scheduled-delivery idempotency indexes)
  - [x] Pure-Python stdlib deterministic advisory rule engine (`loamgrid_core.advisories.rules`, `advisory-rules-v1.0`) covering 8 evidence-linked rules with strict `simulated` (`SYNTHETIC`) and `unavailable_cloudy` exclusions
  - [x] Daylight HTML + plain-text digest email renderer (`loamgrid_core.notifications.digest_email`), worker handlers (`advisories.evaluate_farm`, `notifications.send_digest`), and idempotent due-digest dispatch in `cli.py` + `.github/workflows/worker-drain.yml`
  - [x] BOLA-scoped Advisories, Field Tasks & opt-in Digest Preferences APIs (`apps/api/src/loamgrid_api/routers/advisories.py`) with cross-tenant assignee validation (`422 invalid_assignee`), synced `/api/v1/methodology`, and OpenAPI/TS contracts
  - [x] Daylight `/app/advisories` Action Inbox, `/app` & `/app/operations` `FarmActionInboxSummary`, `ParcelAdvisoriesTab` in `ParcelInspectorDrawer` & `/app/parcels/[parcelId]`, 1-click task conversion, and opt-in `DigestPreferencesCard` in `/app/settings/profile` (preserving 5-slot mobile `AppLeftRail`)
- **Exit Gate (Verified):**
  - [x] Pure-Python rules/digest worker `pytest`, API BOLA/cross-tenant-assignee/migration `pytest` (`184 passed, 2 skipped`), Vitest (`133 passed`), 4-viewport Playwright smoke (`36 passed`), `preflight_release1.py --mode repo-audit`, and `./scripts/check.ps1` pass cleanly with zero heavy deps in `apps/api` or `loamgrid_core`.

### Phase 15B: Parcel Calibrations, Multi-Parcel Comparison Experiments, Release 2 Export Domains & Public `/methodology` Documentation Page
- **Deliverables:**
  - [x] Alembic migration `0014_calibrations_and_research_experiments.py` (`parcel_calibrations`, `research_experiments`, `calibration_source`, physical check constraints, and scoped active partial unique indexes)
  - [x] Shared pure-Python `load_active_parcel_calibration()` bridge (`loamgrid_core.operations.calibration_bridge`) & backwards-compatible `kc_overrides` support in `agromet/fao56.py`, wired into BOTH `weather_service.py` (immediate recompute/revert) AND `apps/worker/handlers/weather_sync.py` (surviving every weather sync)
  - [x] Release 2 export domain extensions in `loamgrid_core.exports` + `POST /api/v1/exports` + `research_export` worker (`field_events`, `application_logs`, `cost_entries`, `harvest_records`, `advisories`, `parcel_calibrations`) across `geojson`, `csv` ZIP (formula-safe, zero `staging/` key leakage), and `json`
  - [x] BOLA-scoped Research APIs (`GET/POST /parcels/{parcel_id}/calibrations`, `DELETE /calibrations/{calibration_id}`, `POST /farms/{farm_id}/research/compare`, `GET/POST /farms/{farm_id}/research/experiments`, `DELETE /research/experiments/{experiment_id}`), full Release 1 + Release 2 catalog in public `GET /api/v1/methodology`, and OpenAPI/TS zero-drift contracts
  - [x] Daylight `ParcelCalibrationCard` in `ParcelWeatherTab`, upgraded `/app/research` (`ExportBuilderCard` Release 2 domains + `MultiParcelComparisonPanel` + `SavedExperimentsList`), and public unauthenticated `/methodology` documentation page linked from `/`, `/demo`, `/status`, and `MethodologyDrawer`
- **Exit Gate (Verified):**
  - [x] Calibration preservation in API & Worker `pytest`, multi-parcel comparison (`ESTIMATED` vs `MEASURED` vs `SYNTHETIC` separation & multi-currency non-blending) + BOLA `pytest`, Release 2 export `pytest`, offline Alembic `0001..0014` SQL round-trip (`196 passed, 2 skipped` live-integration), Vitest (`139 passed` across 20 files), 4-viewport Playwright layout smoke (`40 passed` including `/methodology` across `1440x900`, `1280x800`, `768x1024`, `390x844`), `preflight_release1.py --mode repo-audit` (4/4), and `./scripts/check.ps1` pass cleanly with zero heavy deps in `apps/api` or `loamgrid_core`.

---

## Release 3: Agronomic Prescriptions & Production Scale (Phases 16–20)

### Phase 16: Management Zones (Multi-Date Sentinel-2 Clustering, Despeckling, PostGIS Vectorization & MapLibre Zone Editing)
- **Deliverables:**
  - [x] `zone_maps` and `management_zones` database models + Alembic migration `0015_management_zones` (`packages/loamgrid_core`, `apps/api`)
  - [x] Pure-Python zone configuration validation (`packages/loamgrid_core/src/loamgrid_core/zones/validation.py`)
  - [x] Worker-only pure-NumPy deterministic quantile-seeded k-means clustering, 3x3 morphological despeckling + small-region absorption, and `rasterio.features.shapes` + `pyproj` WGS84 vectorization (`apps/worker/src/loamgrid_worker/raster/zoning.py`)
  - [x] Durable `zones.generate_map` worker handler enforcing the `>= 3` clear Sentinel-2 scene gate and PostGIS exact parcel clipping + geodesic area (`apps/worker/src/loamgrid_worker/handlers/zone_generation.py`)
  - [x] BOLA-scoped Management Zone APIs (`POST /parcels/{id}/zone-maps`, `GET /zone-maps/{id}` GeoJSON + `ProvenanceEnvelope`, `PATCH` relabel/recolor, PostGIS `ST_Union` 2-zone merge, `DELETE` archive, `GET /api/v1/methodology` sync, OpenAPI -> TS contracts)
  - [x] Interactive MapLibre Management Zones layer (`management-zones-slot`), `ZoneOverlayControls`, `ParcelZonesTab`, `GenerateZoneMapDialog`, and `ZoneListEditor`
- **Exit Gate:**
  - [x] Deterministic `pytest` (pure-NumPy math, worker `>= 3` gate, PostGIS `ST_IsValid` clipping & `ST_Union` merge, BOLA RBAC), Alembic `0015` live round-trip, Vitest, `./scripts/check.ps1`, `preflight_release1.py --mode repo-audit`, and 4-viewport Playwright smoke tests all pass cleanly.

### Cloud-Target Deployment Wiring ($0 Cloud Topology)
- **Deliverables:**
  - [ ] Render 512 MB API service manifest, Cloudflare Pages / Vercel Next.js config, Neon Postgres/PostGIS wiring, GitHub Actions geospatial worker workflow, R2/Neon Object Storage CORS & lifecycle rules
- **Exit Gate:**
  - [ ] Full smoke suite passes on live `$0` cloud topology with API peak RSS staying safely below 350 MB.

### Phase 17: Variable-Rate Application (VRA) Prescriptions, Human-in-the-Loop Rate Assignment, Inventory Sanity Checks & Shapefile / ISOXML Exports
- **Deliverables:**
  - [x] `vra_prescriptions` and `vra_zone_rates` database models + Alembic migration `0016_vra_prescriptions` (`packages/loamgrid_core`, `apps/api`)
  - [x] Pure-Python stdlib `Decimal` VRA calculations, Phase 13 inventory sanity math, and ISO 11783-10 v4.3 `TASKDATA.XML` serializer (`packages/loamgrid_core/src/loamgrid_core/vra/`)
  - [x] Worker-only ESRI Shapefile ZIP writer (`apps/worker/src/loamgrid_worker/raster/vra_shapefile.py`, `pyshp>=3.2,<4`), durable `export.vra_prescription` handler (`handlers/vra_export.py`), and 7-day expiry / 24h orphan pruners (`providers/maintenance.py`)
  - [x] BOLA-scoped VRA Prescription APIs (`apps/api/src/loamgrid_api/routers/vra.py`), live `storage_mb_used` aggregation in `QuotaService`, `GET /api/v1/methodology` (`vra-export-v1.0`) sync, `preflight_release1.py` dependency isolation update, and OpenAPI/TS zero-drift contracts
  - [x] Daylight VRA builder, `VraInventorySanityCard`, `VraPrescriptionDialog`, `VraPrescriptionsPanel` mounted cleanly inside `ParcelZonesTab` (`Management Zones` | `VRA Prescriptions`), MapLibre rate-label preview, and `/methodology` fallback sync (`apps/web`)
- **Exit Gate (Verified):**
  - [x] Deterministic `pytest` (Decimal totals, inventory sanity, ISOXML DDI `0006`/`0001`/`000B` & holes, PyShp CW/CCW readback, post-export immutability, BOLA), Alembic `0016` live round-trip (`218 passed, 4 skipped`), Vitest (`151 passed` across 22 files), 4-viewport Playwright layout smoke (`40 passed`), `preflight_release1.py --mode repo-audit` (`9/9`), and `./scripts/check.ps1` pass cleanly with `pyshp` strictly isolated to `apps/worker`.

### Phase 18: Live Hardware MQTT Gateway (EMQX Cloud Serverless Webhook, Local Docker Mosquitto Bridge, Bounded Ingest Logs & Render Sleep Protection)
- **Deliverables:**
  - [x] `devices` MQTT columns (`mqtt_enabled`, `mqtt_topic_prefix`, `mqtt_payload_profile`, `min_ingest_interval_seconds`, `last_mqtt_ingest_at`) + bounded `mqtt_ingest_logs` table + Alembic migration `0017_mqtt_hardware_gateway` (`packages/loamgrid_core`, `apps/api`)
  - [x] Pure-Python stdlib broker auth (`verify_broker_webhook_auth` HMAC-SHA256 replay window + constant-time static secret), canonical topic parser, and 3 payload normalizers (`loamgrid_v1`, `flat_kv_json`, `ttn_lorawan_uplink`) in `packages/loamgrid_core/src/loamgrid_core/telemetry/mqtt_webhook.py` — zero `paho-mqtt` in `loamgrid_core`, `apps/api`, or `apps/worker`
  - [x] Signed `POST /api/v1/telemetry/mqtt-webhook` routing through `TelemetryIngestionService.ingest_batch(..., source_tag="mqtt_webhook", expected_data_kind="observed")` with Render sleep-safe cadence throttling (HTTP `200`), virtual-device firewall, live WebSocket broadcast, BOLA config/log APIs, `prune_old_mqtt_ingest_logs` (7d) in `maintenance.py` + `worker.cli`, `GET /api/v1/methodology` (`mqtt-webhook-v1.0`) sync, and OpenAPI/TS zero-drift contracts
  - [x] Opt-in Docker Compose `--profile mqtt` (`mosquitto` + `infra/mqtt-bridge/` with `paho-mqtt` isolated solely inside `infra/mqtt-bridge/Dockerfile`) and standalone zero-dependency Cloudflare Worker cold-wake relay (`infra/cf-mqtt-relay/`)
  - [x] Daylight `MqttSetupDialog` (physical devices only) in `DeviceListCard`, `MqttIngestLogsPanel` sub-tab inside `ParcelSensorsTab` (preserving 5-tab mobile `AppLeftRail`), and `/methodology` fallback sync (`apps/web`)
- **Exit Gate (Verified):**
  - [x] Deterministic `pytest` (HMAC/replay auth, 3 payload profiles, live WS broadcast, virtual reject, cadence throttle, 7-day pruner, BOLA, offline Alembic `0017` SQL round-trip; `235 passed, 4 skipped`), Vitest (`156 passed` across 23 files), 4-viewport Playwright layout smoke (`40 passed`), `preflight_release1.py --mode repo-audit` (`9/9`), `docker compose -f infra/docker-compose.yml --profile mqtt config --quiet`, and `./scripts/check.ps1` pass cleanly.

### Phase 18B: GDPR / DPDP Data Portability & Account Erasure
- **Deliverables:**
  - [ ] Self-service full account export (`account_erasure_json` / ZIP) and irreversible account deletion (`DELETE /api/v1/me`)
  - [ ] Retention expiry cleanup job for expired `exports`, `provider_cache`, and unconsumed `email_tokens`
- **Exit Gate:**
  - [ ] Account deletion removes/anonymizes PII and storage objects while keeping relational audit integrity intact.

### Phase 19 (Benchmarks): Privacy-Preserving Cooperative Benchmarking (`benchmark_opt_ins`, `cooperative_benchmarks`, Strict `k >= 5` Anonymity & Instant Revocation)
- **Deliverables:**
  - [x] `benchmark_opt_ins` and `cooperative_benchmarks` models (`CheckConstraint("cohort_farm_count >= 5", name="ck_coop_benchmarks_min_k5")`) + Alembic migration `0018_cooperative_benchmarks` (`packages/loamgrid_core`, `apps/api`)
  - [x] Pure-Python stdlib `Decimal` continuous quartile engine (`p25`, `p50`, `p75`, `iqr` matching PostgreSQL `PERCENTILE_CONT`) and shared area-weighted farm-level cohort aggregator (`packages/loamgrid_core/src/loamgrid_core/benchmarks/`)
  - [x] Worker `benchmarks.recompute_cohorts` handler (`handlers/benchmarks_rollup.py`) + stale-cohort maintenance refresh hook in `runner.py` & `cli.py` (`apps/worker`)
  - [x] BOLA-scoped consent, cohorts, reciprocal compare, rate-limited refresh, and synchronous instant revocation APIs (`apps/api/src/loamgrid_api/routers/benchmarks.py`), `GET /api/v1/methodology` (`cooperative-benchmark-v1.0`) sync, and OpenAPI/TS zero-drift contracts
  - [x] Daylight `BenchmarkConsentCard` (`ConfirmDialog` revocation), `BenchmarkQuartileChart` (IQR band + median + farm marker, zero min/max whiskers), `CooperativeBenchmarksPanel` inside `/app/research`, read-only privacy status link in `/app/settings/members` (preserving 5-tab mobile `AppLeftRail`), and `/methodology` fallback sync (`apps/web`)
- **Exit Gate (Verified):**
  - [x] Deterministic `pytest` (Decimal quartiles, 5-parcels-on-2-farms suppression, DB `k >= 5` `CheckConstraint`, worker drain, instant `5 -> 4` cohort wipe & `6 -> 5` recompute, USD vs. INR non-blending, reciprocal opt-in gate, zero `min`/`max`/farm-ID leakage, 4-role BOLA, offline Alembic `0018` SQL round-trip; `251 passed, 4 skipped`), Vitest (`168 passed` across 25 files), 4-viewport Playwright layout smoke (`40 passed`), `preflight_release1.py --mode repo-audit` (`10/10`), and `./scripts/check.ps1` pass cleanly.

### Phase 20 (Multi-Season Analytics — Release 3 `v3.0.0`): `season_rollups`, Multi-Year Yield & WUE, Crop Rotation History, Per-Currency `Decimal` Margins & Calibrated vs. Uncalibrated Markers
- **Deliverables:**
  - [x] `SeasonRollup` (`season_rollups`), `RollupCalibrationStatus`, `CropRotationFamily` models + Alembic migration `0019_season_rollups` (`packages/loamgrid_core`, `apps/api`)
  - [x] Pure-Python stdlib `Decimal` rollup calculator, FAO crop water productivity (`kg/m3`), trapezoidal integrated NDVI, crop-family rotation streak analyzer, and `mark_season_rollup_stale()` helper (`packages/loamgrid_core/src/loamgrid_core/analytics/`) wired into Phase 13/15B/worker write paths
  - [x] Worker `analytics.refresh_season_rollups` handler (`handlers/season_rollups.py`), stale-rollup sweep in `runner.py` & `cli.py`, and Release 3 `season_rollups` export domain (formula-safe `season_rollups.csv` + JSON)
  - [x] BOLA-scoped Multi-Season Analytics & Rotation APIs (`apps/api/src/loamgrid_api/routers/analytics.py`), `GET /api/v1/methodology` (`multi-season-analytics-v1.0`) sync, and OpenAPI/TS zero-drift contracts
  - [x] Daylight `/app/analytics` workspace (`YearOverYearTrendCharts` with `connectNulls: false` and solid-diamond calibrated vs. hollow-circle uncalibrated markers, per-currency selector, `CropRotationMatrix`, `SeasonRollupTable`), `ParcelSeasonHistoryCard` on `/app/parcels/[parcelId]`, `season_rollups` in `ExportBuilderCard`, entry links from `/app`, `/app/research`, and `/app/operations` (preserving 5-tab mobile `AppLeftRail`), and `/methodology` fallback sync (`apps/web`)
- **Exit Gate (Verified):**
  - [x] Deterministic `pytest` (Decimal WUE, trapezoidal NDVI excluding cloudy scenes, mixed-currency isolation, crop-rotation streaks, worker drain + orphan cleanup + `season_rollups` CSV/JSON export, continuous year axis with `null` fallow gaps, live stale hooks, 4-role BOLA, offline Alembic `0019` SQL round-trip; `264 passed, 4 skipped`), Vitest (`175 passed` across 26 files), 4-viewport Playwright layout smoke (`40 passed`), `preflight_release1.py --mode repo-audit` (`10/10`), and `./scripts/check.ps1` pass cleanly with `loamgrid_core` and `apps/api` 100% free of heavy raster/ML/dataframe/MQTT dependencies.

### Phase 20.5: Final Multi-Season Analytics Audit & Release 3 (`v3.0.0`) Certification
- **Deliverables:**
  - [x] Complete `season_rollups` stale-hook coverage (`scouting_service.py`, `parcel_service.py`, `season_service.py`, `operations_service.py`, `economics_service.py`, `calibration_service.py`, `weather_sync.py`, `satellite_discovery.py`) + immediate orphan pruning (`delete_orphaned_season_rollups`) on parcel/season archival
  - [x] Truthful historical calibration attribution (`_resolve_season_calibration` inspecting persisted `water_balances` evidence before falling back, preventing retroactive rewriting of closed historical seasons)
  - [x] Double-cropping same-year non-overlapping windows (`_build_parcel_season_windows` capping at `next_sowing_date - 1d`, explicit `FieldEvent.season_id` honoring, zero cost/event double-counting)
  - [x] Transaction-scoped PostgreSQL advisory locking (`pg_advisory_xact_lock`) + constant `O(1)` batched queries (`<= 16` queries across 12 parcel-seasons)
  - [x] Formula-safe `season_rollups.csv` (`parcel_name`, `crop_name`, `calibration_source`, `economics_by_currency_json`, `assumptions` sanitized via `sanitize_csv_cell()`), Release 3 unified `scripts/preflight_release1.py` (`13/13` checks), mobile `390x844` analytics containment, and live `apps/web/e2e/multi-season-analytics-flow.spec.ts` (`test:e2e:analytics`)
- **Exit Gate (Verified):**
  - [x] All Release 3 (Phases 16–20.5) invariants, Alembic `0019` round-trip, OpenAPI/TS contract sync, `./scripts/check.ps1`, `preflight_release1.py --mode repo-audit`, 4-viewport Playwright layout smoke, and live Multi-Season Analytics E2E certified complete.

### Phase 19: Performance, Accessibility (WCAG AA) & Offline Field Testing
- **Deliverables:**
  - [ ] Bundle size audit, PostGIS query `EXPLAIN ANALYZE` verification, WCAG AA daylight contrast audit across all routes
  - [ ] Playwright end-to-end regression across desktop (`1440x900`) and mobile (`390x844`) viewports
- **Exit Gate:**
  - [ ] Zero WCAG AA contrast violations; initial map route interactive within target budget.

### Phase 20: v1.0.0 Open-Source Release, Documentation & Reproducibility Pack
- **Deliverables:**
  - [ ] Contributor guide (`CONTRIBUTING.md`), security policy (`SECURITY.md`), self-hosted VPS `compose.prod.yml` guide, release notes, and tagged `v1.0.0` release
- **Exit Gate:**
  - [ ] Clean-room license audit (`pip-licenses` / JS license checker), full test suite green, and verified `NOTICE` attributions.
