# LoamGrid

LoamGrid is an open-source, map-first farm intelligence workspace uniting parcel records, permanent farm features, satellite observations, weather, soil baselines, sensor telemetry, and field operations. Every scientific estimate and operational calculation is paired with explicit source attribution, timestamps, methodology, and uncertainty so users can decide what to inspect or verify in the field next.

---

## Core Capabilities & Provenance Guarantees

- **Map-First Parcel & Feature Workspace:** Manage PostGIS-validated parcel polygons (`ha`/`acres`) alongside permanent farm infrastructure (borewells, ponds, pump houses, access tracks, hazards) in a daylight-readable MapLibre workspace.
- **Transparent Remote Sensing (Sentinel-2 L2A):** Compute `NDVI`, `NDMI` (canopy water), `EVI`, `NDRE`, and open-water `NDWI` via Planetary Computer STAC with versioned SCL cloud/shadow masking, `valid_pixel_fraction` gating, and explicit native `20 m` vs. `10 m` resolution disclosure.
- **Agro-Weather & Hourly Workability:** Combine Open-Meteo 7-day hourly forecasts and NASA POWER historical reanalysis to evaluate rainfall, $ET_0$, and hourly spray/field-workability windows.
- **Honest FAO-56 Water Balance & Economics:** Compute crop evapotranspiration ($ET_c = K_c \times ET_0$), root-zone depletion, Growing Degree Days (GDD), gross margin/ha, cost/kg, and Water Use Efficiency strictly when required inputs exist—returning explicit `INSUFFICIENT INPUTS` diagnostics rather than silent zeros.
- **Strict Soil Separation:** Keep ISRIC SoilGrids v2.0 `250 m` modeled baselines (`global_model`) strictly separated from physical laboratory soil assays (`lab_measured`) in both database tables and UI badges.
- **Telemetry & Field Operations:** Ingest real or simulated (`SYNTHETIC`) sensor streams over REST/WebSocket, log offline-capable scouting events with EXIF-stripped photos, track controlled inputs and inventory lots, and delegate field tasks.

---

## Who It Serves

- **Farmers & Farm Operators:** Track parcel conditions, daily workability windows, irrigation balance, input compliance intervals (PHI/REI), and seasonal parcel margins from desktop or mobile.
- **Agronomists & Cooperatives:** Review multi-farm satellite anomalies, import laboratory soil test CSVs alongside regional baselines, assign scouting tasks, and evaluate local parcel calibration residuals.
- **Researchers & Students:** Inspect exact formulas, SCL valid-pixel fractions, provenance envelopes, and reproducible GeoJSON/CSV/JSON export bundles.

---

## Architecture & Documentation

LoamGrid uses a **dual-target architecture**: the exact same FastAPI control plane, Next.js frontend, and Python geospatial worker run locally via Docker Compose or on a `$0` cloud topology via four swappable infrastructure adapters (`StorageAdapter`, `JobDispatcher`, `RasterDeliveryAdapter`, `EmailAdapter`).

- [Master Architecture Specification](docs/ARCHITECTURE.md) — System topology, 36-table PostGIS schema, REST/WebSocket contracts, error codes, and UI sitemap.
- [Canonical Provenance Contract](docs/PROVENANCE_CONTRACT.md) — Mandatory JSON/Pydantic/TypeScript provenance envelope and concrete response examples.
- [Brand Identity, Cartography & UI/UX Specification](docs/BRAND_AND_UI.md) — Daylight CSS tokens, MapLibre cartography, spectral ramps, agronomic microcopy, and clean-room SVG assets in [`docs/brand/`](docs/brand/).
- [20-Phase Delivery Tracker](docs/PHASE_TRACKER.md) — Milestone roadmap across Release 1 (Scientific MVP), Release 2 (Field Operations), and Release 3 (Production Hardening).
- [ADR 0001: Dual-Target Zero-Cost Stack](docs/adr/0001-dual-target-zero-cost-stack.md) — Technical rationale for Neon PostGIS, offloaded workers, Apache-2.0, and daylight UI.
- [Agent & Engineering Rules](AGENTS.md) — Mandatory coding, scientific integrity, daylight UI, and clean-room IP standards.

---

## Current Status

**Phase 1 — Governance & Architecture Locked; Phase 2 Monorepo Scaffolding Next.**

No application source code (`apps/web`, `apps/api`, `apps/worker`) is created in Phase 1. Phase 2 will scaffold the monorepo, PostGIS/MinIO/Mailpit local stack, and CI verification pipelines.

---

## Licensing & Open-Data Attributions

- **Author & Sole Maintainer:** Om Bhalodiya ([@ombhalodiya21](https://github.com/ombhalodiya21))
- **Software License:** [Apache License, Version 2.0](LICENSE) (`Copyright 2026 Om Bhalodiya`).
- **External Data Attributions:** See [NOTICE](NOTICE) for full legal notices, including:
  - **Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC):** *"Contains modified Copernicus Sentinel data [2026]"* (non-endorsed by EU/ESA/Copernicus).
  - **Open-Meteo:** CC BY 4.0 (hosted free API is strictly non-commercial).
  - **NASA POWER:** NASA Langley Research Center POWER Project.
  - **ISRIC SoilGrids v2.0:** CC BY 4.0 (250 m modeled predictions, not field lab measurements).
  - **OpenStreetMap:** `© OpenStreetMap contributors` (ODbL v1.0).
