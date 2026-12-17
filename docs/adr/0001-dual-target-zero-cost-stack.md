# ADR 0001: Dual-Target Zero-Cost Stack, Worker Offloading, Apache-2.0 License, and Strict Daylight UI

- **Status:** Accepted  
- **Date:** 2026-12-16  
- **Decision Makers:** Om Bhalodiya (`@ombhalodiya21`, `https://github.com/ombhalodiya21`)  

---

## 1. Context

LoamGrid is an open-source, map-first farm intelligence platform designed for farmers, cooperative agronomists, and researchers. The architecture must satisfy four demanding constraints simultaneously:
1. Run identically on a contributor's local laptop (`docker compose up`) and on a **$0/month public hosted cloud topology** for open community demos and early adopters, while preserving a trivial upgrade path to a self-hosted VPS.
2. Process heavy Sentinel-2 L2A satellite imagery (`rasterio`, NumPy arrays, SCL masking, clipped WebP generation) without crashing a `512 MB` RAM web server or exhausting small hosted bandwidth caps.
3. Maximize open-science, academic, and cooperative adoption without copyleft friction.
4. Remain legible outdoors on tablets and phones under direct sunlight.

---

## 2. Decisions

### Decision A: Neon Postgres (PostGIS) for Cloud Database
We select **Neon Serverless Postgres with PostGIS** for the `$0` cloud database target, paired with local PostGIS 16 in Docker Compose.

- **Alternatives Rejected:**
  - *Supabase Free:* Automatically pauses databases after 7 days of inactivity and enforces a strict 500 MB storage cap, risking unexpected cold-outage failures for active farm demos and raster/weather metadata.
  - *Render Free Postgres:* Databases expire and are deleted after 30 days on the free tier, making persistent multi-season farm records impossible without paid upgrades.
- **Consequences:** Neon provides persistent PostGIS support without 30-day deletion or 7-day hard sleep lockouts, and connects over standard `DATABASE_URL` TCP so switching to local or VPS Postgres requires zero application code changes.

### Decision B: Render 512 MB FastAPI Control Plane + GitHub Actions Worker + Presigned Object Storage + Clipped RGBA WebP Overlays
We strictly forbid `rasterio`, GDAL, and binary file proxying inside the `512 MB` FastAPI web process. Instead:
- FastAPI acts purely as an async JSON/PostGIS control plane.
- Heavy geospatial, STAC, SoilGrids, FAO-56, and export jobs are dispatched via `JobDispatcher` to an out-of-band Python worker (**GitHub Actions `workflow_dispatch`** in cloud mode; Docker worker container in local mode).
- The worker clips Sentinel-2 index rasters to the exact parcel polygon, encodes lightweight **RGBA WebP overlays** (`< 100 KB` typical per parcel), and writes them to Object Storage (**Cloudflare R2 / Neon Object Storage** in cloud mode; **SeaweedFS (`chrislusf/seaweedfs`, Apache-2.0)** locally).
  > *2026 Infrastructure Note:* Because MinIO Community was archived in April 2026, local development uses **SeaweedFS** as the Apache-2.0 S3-compatible object store instead of MinIO.
- Clients fetch overlays, attachments, and exports via short-lived **presigned storage URLs** directly from Object Storage, never passing raster bytes through the API server.

- **Alternatives Rejected:**
  - *In-process `rasterio` tiling inside FastAPI:* Causes immediate OOM crashes at `512 MB` RAM when reading multi-band Sentinel-2 GeoTIFF windows.
  - *Proxying raw COGs or TiTiler streams through Render API:* Exhausts Render's limited monthly free egress (5 GB/month) and adds unnecessary latency.
- **Consequences:** API memory stays predictable (`< 250 MB` RSS), free egress stays minimal, and the `RasterDeliveryAdapter` cleanly allows optional external TiTiler mounting on VPS deployments.

### Decision C: Apache License, Version 2.0
We license LoamGrid's original codebase under **Apache-2.0** (`LICENSE`), accompanied by a `NOTICE` file documenting upstream scientific dataset terms.

- **Alternatives Rejected:**
  - *MIT:* Lacks an explicit patent grant and lacks a standardized `NOTICE` mechanism to preserve mandatory scientific attributions (Copernicus Sentinel-2, ISRIC SoilGrids, Open-Meteo, NASA POWER, OSM) across redistributions.
  - *AGPL-3.0:* Creates adoption friction for agricultural cooperatives, university extensions, and regional SaaS integrators that embed or host custom workflows.
- **Consequences:** Apache-2.0 encourages broad academic, cooperative, and industry adoption while protecting contributors via explicit patent clauses and preserving dataset attribution integrity via `NOTICE`. All bundled application dependencies are restricted to compatible permissive licenses (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `MPL-2.0`), with PostGIS accessed strictly over TCP.

### Decision D: Strict Daylight Light-Mode UI
We enforce **Light Mode Only** (`#F7F8F5` Warm Alabaster canvas, `#FFFFFF` surfaces, `#155734` Deep Field Pine primary, `1px solid #E2E5DD` hairlines, tabular monospace numerals, zero dark-mode overrides) inspired by field-tested daylight GIS workspaces.

- **Alternatives Rejected:**
  - *Dual Light/Dark Theme or Dark-First SaaS Aesthetic:* Dark dashboards wash out under outdoor sunlight on field tablets/phones and double UI QA surface area without improving agronomic readability.
- **Consequences:** Faster visual verification, consistent contrast over satellite imagery using our 12-color `1.5px` white-bordered polygon palette, and high outdoor legibility.

---

## 3. Upgrade Path

Moving off `$0` hosted tiers to dedicated infrastructure (e.g., a single `€5–€15/month` ARM/x86 VPS or managed Kubernetes cluster) requires **zero application refactoring**:
1. Provision PostGIS, SeaweedFS (or S3-compatible object storage), Redis, and TiTiler via `compose.prod.yml`.
2. Switch the four environment adapter selectors (`STORAGE_ADAPTER`, `JOB_DISPATCHER`, `RASTER_DELIVERY_ADAPTER`, `EMAIL_ADAPTER`) from cloud-free implementations to local/VPS implementations.
3. For commercial deployments using weather forecasts, replace the non-commercial Open-Meteo free endpoint with a commercial Open-Meteo API key or self-hosted Open-Meteo instance.
