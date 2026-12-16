# GitHub Copilot Instructions — LoamGrid

All instructions in [AGENTS.md](../AGENTS.md) are mandatory for every task in this repository. Read `AGENTS.md`, `docs/PROVENANCE_CONTRACT.md`, and `docs/ARCHITECTURE.md` before writing code.

## Non-Negotiable Quick Checks
1. **Light Mode Only:** Warm Alabaster `#F7F8F5`, White `#FFFFFF`, Deep Field Pine `#155734`, `1px solid #E2E5DD`. Zero dark mode, zero purple/cyan gradients, zero emojis in UI chrome, zero hype copy.
2. **Scientific Provenance:** Every scientific endpoint returns the canonical provenance envelope (`data_kind`, `epistemic_badge`, `source_name`, `source_identifier`, `source_citation`, `retrieved_at`, `observed_at`, `method_name`, `method_version`, `spatial_resolution_m`, `resampling_method`, `uncertainty`, `assumptions`, `missing_inputs`, `advisory_boundary_note`).
3. **Soil & Indices:** Never blend `global_model` (SoilGrids 250 m) with `lab_measured` results. Use `NDMI` for canopy water and `NDWI` strictly for open water. Missing inputs return `INSUFFICIENT_INPUTS`, never silent zeros.
4. **Zero-Cost Dual-Target:** Route storage, jobs, raster delivery, and email through the 4 adapters (`StorageAdapter`, `JobDispatcher`, `RasterDeliveryAdapter`, `EmailAdapter`). Never run `rasterio` or proxy images/COGs in the 512 MB FastAPI web process.
5. **Security & Clean-Room:** Enforce centralized BOLA `farm_id` + role checks on REST and WebSocket endpoints, Pydantic `extra="forbid"`, explicit `response_model`, Node 22+ LTS, `server-only` guards, and permitted dependency licenses only (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `MPL-2.0`).
