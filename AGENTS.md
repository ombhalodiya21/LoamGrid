# LoamGrid Engineering & Scientific Governance (`AGENTS.md`)

Every AI coding agent and human contributor working in this repository across Phases 1–20 MUST obey these rules without exception.

---

## 1. Product North Star

- **Map-First Workspace:** LoamGrid is a map-first farm intelligence workspace uniting parcel records, permanent farm features, satellite observations, weather, soil baselines, sensor readings, and farm operations.
- **Mandatory Provenance:** Every scientific, agronomic, or economic output MUST expose its **source, timestamp, method, and uncertainty** conforming to `docs/PROVENANCE_CONTRACT.md`.
- **Decision-Support Boundary:** LoamGrid helps users decide **what to inspect or calculate next**. It MUST NEVER present modeled estimates, satellite indices, or screening rules as field measurements or replace local agronomic advice.

---

## 2. Strict Daylight Light-Mode UI & Anti-AI-Slop Rules

> **Canonical Design & Brand Reference:** All CSS tokens (`--lg-*`), clean-room SVG brand assets ([`docs/brand/`](docs/brand/)), MapLibre cartographic rules, spectral ramps, agronomic microcopy, and the 10-point visual QA checklist are specified in [`docs/BRAND_AND_UI.md`](docs/BRAND_AND_UI.md).

### Light Mode Only
- **LIGHT MODE ONLY.** Never add dark-mode CSS classes (`dark:*`), `prefers-color-scheme: dark` overrides, dark sidebars, dark charts, or dark marketing footers. Every surface is calibrated for outdoor/daylight field readability.

### Daylight Surface & Brand Tokens
- Canvas background: `#F7F8F5` (Warm Alabaster)
- Card / drawer surface: `#FFFFFF` (Crisp White)
- Muted controls / secondary pills: `#F0F2EC`
- Hairline borders: `1px solid #E2E5DD`
- Primary action: `#155734` (Deep Field Pine), hover `#0F4227`
- Active map selection / live stream indicator ONLY: `#1DB954` (Meadow Green)

### 12-Color Living-Map Palette
Parcel polygons and farm features rendered over satellite imagery MUST use a crisp `1.5px` white (`#FFFFFF`) border and `22%` opacity fill from these 12 semantic colors:
1. Wheat Ochre: `#D9A441`
2. Corn Leaf: `#4F9D54`
3. Soy Sage: `#789E7A`
4. Rice Teal: `#2A8C82`
5. Cotton Mist: `#E5EAEF`
6. Orchard Plum: `#8C5D8A`
7. Pulse Terracotta: `#C96D4B`
8. Fallow Clay: `#A88463`
9. Water / Irrigation Cobalt: `#2563EB`
10. Access Track Slate: `#64748B`
11. Structure Charcoal: `#334155`
12. Safety Hazard Red: `#DC2626`

### Typography & Iconography
- Headings: `Plus Jakarta Sans`
- UI body: `Inter`
- Numeric, tabular, coordinate, and ID data: `JetBrains Mono` with `font-variant-numeric: tabular-nums` enforced on **every** area, coordinate, spectral index, weather figure, cost, date, and identifier.
- Icons: Open-licensed `lucide-react` icons only.

### Hard Visual & Copy Bans (Anti-AI-Slop)
- **ZERO** purple, indigo, or cyan gradients.
- **ZERO** glassmorphism blobs, backdrop-blur marketing cards, or glowing neon borders.
- **ZERO** 3D isometric farm art or decorative stock-style SVG illustrations.
- **ZERO** emojis in UI chrome, buttons, badges, navigation, or headers.
- **ZERO** fake testimonials, fabricated farm counts, or `"Trusted by X farms"` blocks.
- **ZERO** uncalibrated percentage gauge rings (e.g., arbitrary "Field Health 87%" dials).
- **ZERO** hype copy (`"Revolutionize"`, `"Seamless AI-powered"`, `"Unlock the future"`, `"Next-gen"`). Write concisely and factually like a field agronomist.

### Human Micro-Craft & Spatial Layout
- Desktop map viewport MUST command `>= 70%` of the screen width/area inside the workspace.
- Enforce protected corner lanes so MapLibre navigation/scale/attribution controls never overlap inspection drawers, toolbars, or legends.
- Support deterministic keyboard shortcuts across workspace views:
  - `D`: Draw parcel polygon
  - `F`: Add permanent farm feature
  - `/`: Focus parcel jump / quick search
  - `[` / `]`: Step backward / forward through satellite acquisition dates
  - `M`: Toggle Methodology & Provenance inspector drawer
  - `Esc`: Close active inspection drawer or cancel active draw mode

---

## 3. Scientific Integrity & Epistemic Rules (Non-Negotiable)

### Strict `data_kind` & Epistemic Badge Separation
Every scientific record and API response MUST classify its origin into one of exactly seven `data_kind` enum values and surface the matching UI epistemic badge:
- `data_kind` values: `observed`, `forecast`, `reanalysis`, `satellite_derived`, `global_model`, `lab_measured`, `simulated`.
- UI `epistemic_badge` values (displayed with verbatim badge labels):
  - `ESTIMATED` (displayed as `ESTIMATED`) — modeled or derived indices (`satellite_derived`, `global_model`, `forecast`, `reanalysis` calculations)
  - `MEASURED` (displayed as `MEASURED`) — direct physical observations (`observed` weather/sensor gauges, `lab_measured` soil assays)
  - `SYNTHETIC` (displayed as `SYNTHETIC`) — virtual/simulated telemetry streams (`simulated`)
  - `PROVISIONAL` (displayed as `PROVISIONAL`) — uncalibrated or preliminary outputs awaiting verification
  - `INSUFFICIENT_INPUTS` (displayed as `INSUFFICIENT INPUTS`) — missing mandatory parameters preventing calculation
  - `UNAVAILABLE` (displayed as `UNAVAILABLE`) — scene or provider failed quality thresholds (e.g., cloud masking)
- **NEVER** blend, average, or backfill modeled baselines (`global_model`) with field laboratory measurements (`lab_measured`) in the same database table or summary series.

### NDMI vs. NDWI Terminology
- Use **NDMI** `(B08 - B11) / (B08 + B11)` as the default Sentinel-2 canopy water index.
- Reserve green–NIR **NDWI** `(B03 - B08) / (B03 + B08)` strictly for open water body detection.
- **NEVER** label both indices as NDWI.

### Native Resolution Disclosure
- Sentinel-2 red-edge (`B05`, `B06`, `B07`, `B8A`) and SWIR (`B11`, `B12`) bands have `20 m` native spatial resolution.
- Resampling `20 m` bands to a `10 m` grid does NOT create `10 m` spatial detail.
- All EVI, NDRE, and NDMI outputs MUST store and display `spatial_resolution_m` (native resolution) and `resampling_method` (e.g., `bilinear` or `nearest_neighbor`).

### SCL Cloud Masking
- Mask Sentinel-2 L2A scenes for cloud, cirrus, cloud shadow, snow/ice, and no-data classes using versioned Scene Classification Layer (`SCL`) rules.
- Always compute and retain `valid_pixel_fraction` over the parcel geometry.
- Mark scenes falling below the configured `valid_pixel_fraction` threshold explicitly as `UNAVAILABLE` (`epistemic_badge: "UNAVAILABLE"`), never returning silent `0` or interpolated spectral means.

### ISRIC SoilGrids v2.0 Rules
- Store SoilGrids as `global_model` (`250 m` predicted baseline across 6 standard depth intervals: `0-5`, `5-15`, `15-30`, `30-60`, `60-100`, `100-200` cm) including uncertainty quantiles (`Q0.05`, `Q0.50`, `Q0.95`).
- Rate-limit outbound SoilGrids API calls to `<= 5 calls/min` and cache responses in `provider_cache` keyed by spatial cell, property, and depth.
- **NEVER** trigger SoilGrids requests on casual map clicks or hover events.
- **NEVER** infer live or current soil moisture from SoilGrids static baselines.

### FAO-56 Water Balance & Economics Honesty
- Calculate reference evapotranspiration ($ET_0$), crop evapotranspiration ($ET_c = K_c \times ET_0$), root-zone depletion, Growing Degree Days (GDD), gross margin/ha, cost/kg, and Water Use Efficiency (WUE) strictly when all required inputs exist.
- When required inputs are absent (e.g., missing soil AWC, sowing date, crop coefficient curve, or yield mass), return an explicit `INSUFFICIENT_INPUTS` payload (`"Insufficient inputs"`) listing every missing field in `missing_inputs`.
- **NEVER** substitute silent zeros, `NaN`, or `$0.00` for missing data.

### Disease Screening Rules
- Any disease-risk rule MUST be labeled explicitly as an **uncalibrated regional screening rule** (`epistemic_badge: "PROVISIONAL"`) showing its exact numeric thresholds and contributing weather/scouting inputs.
- **NEVER** present rule triggers as disease-presence forecasts or clinical diagnoses.

---

## 4. Zero-Cost Dual-Target & Security Rules

### Four Swappable Infrastructure Adapters
All external I/O MUST pass through four dependency-injected adapter interfaces so local Docker Compose and the `$0` hosted cloud topology execute identical business logic:
1. `StorageAdapter` (Local MinIO / S3-compatible <-> Cloudflare R2 / Neon Object Storage)
2. `JobDispatcher` (Local Redis/RQ or worker loop <-> GitHub Actions `workflow_dispatch` + DB `jobs` queue)
3. `RasterDeliveryAdapter` (Local TiTiler / local static overlay <-> Presigned Object Storage clipped RGBA WebP / external TiTiler)
4. `EmailAdapter` (Local Mailpit SMTP <-> Resend HTTPS API)

### Compute & Memory Constraints
- **NEVER** import or run `rasterio`, `GDAL`, or heavy NumPy raster tiling inside the `512 MB` FastAPI web process.
- **NEVER** proxy raster images, Cloud Optimized GeoTIFFs (COGs), or user attachments through the FastAPI process. Issue short-lived presigned storage URLs and offload all raster/export processing to the worker.

### Authorization, Validation & Frontend Security
- Enforce centralized BOLA (Broken Object Level Authorization) dependencies verifying `farm_id` membership and role permissions on **every** REST endpoint and **every** WebSocket subscription/channel message.
- Configure Pydantic v2 request models with `model_config = ConfigDict(extra="forbid")` and declare explicit `response_model` schemas on all FastAPI routes.
- Target **Node 22+ LTS** for the web frontend, guard server-only modules with `import "server-only"`, and **NEVER** expose secrets or private keys in `NEXT_PUBLIC_*` environment variables.

---

## 5. Clean-Room IP & Workflow Discipline

- **100% Original Authorship:** Generate original source code, CSS, copy, and documentation. Never copy code, SVGs, stylesheets, or prose from third-party applications, commercial platforms, or design mockups.
- **Permitted Application Dependency Licenses ONLY:** Bundled Python and Node runtime dependencies MUST use `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, or `MPL-2.0` licenses. PostGIS runs strictly as an external database service over TCP and is never linked into application binaries.
- **Branch & Test Discipline:** One phase equals one Git branch. Write deterministic `pytest` scientific accuracy, provenance contract, and BOLA security test fixtures **BEFORE** building UI components for that phase.
