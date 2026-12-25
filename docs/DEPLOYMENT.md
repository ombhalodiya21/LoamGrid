# LoamGrid `$0` Cloud Deployment Guide (Release 1 `v1.0.0`)

This guide covers deploying **LoamGrid** (`ombhalodiya21/LoamGrid`) onto the `$0` dual-target cloud topology without changing application business logic:

| Layer | Cloud Target | Config / Workflow |
|---|---|---|
| **Database** | Neon Postgres (PostGIS + `citext`) | `.github/workflows/migrate-neon.yml` |
| **Object Storage** | Neon Object Storage or Cloudflare R2 | `packages/loamgrid_core/.../adapters/storage.py` |
| **API & WebSockets** | Render Free Web Service (512 MB, `--workers 1`) | `render.yaml`, `apps/api/Dockerfile` |
| **Async Worker** | GitHub Actions Linux Runner | `.github/workflows/worker-drain.yml` |
| **Transactional Email** | Resend HTTPS API | `EMAIL_PROVIDER=resend` + `RESEND_API_KEY` |
| **Web Frontend** | Cloudflare Workers + Static Assets (`@opennextjs/cloudflare`) | `apps/web/open-next.config.ts`, `apps/web/wrangler.jsonc`, `.github/workflows/deploy-web-cloudflare.yml` |

---

## 1. Neon Postgres (Database & Migrations)

1. Create a Neon Postgres project and note both connection strings:
   - **Pooled URL (`DATABASE_URL`):** Use the `-pooler` host for Render API and GitHub Actions worker runtime:
     ```text
     postgresql+psycopg://USER:PASSWORD@ep-xxx-pooler.REGION.aws.neon.tech/neondb?sslmode=require
     ```
   - **Direct URL (`DATABASE_DIRECT_URL`):** Use the non-pooler host for Alembic DDL migrations:
     ```text
     postgresql+psycopg://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/neondb?sslmode=require
     ```
   > Always use the `postgresql+psycopg://` scheme (psycopg v3). Migration `0001` automatically enables `postgis`, `citext`, and `pgcrypto`.
2. Add `DATABASE_DIRECT_URL` to **GitHub Actions Secrets**.
3. Run **Migrate Neon Postgres** (`.github/workflows/migrate-neon.yml`) via **Actions → Run workflow** with confirmation input `MIGRATE`. It installs `packages/loamgrid_core` + `apps/api`, runs `alembic upgrade head`, and verifies `alembic current`. Subsequent pushes to `main` touching migrations also run it automatically when `DATABASE_DIRECT_URL` is set.

---

## 2. Object Storage (Neon Object Storage or Cloudflare R2)

`S3StorageAdapter` enforces S3v4 path-style addressing (`addressing_style: "path"`), never sends `ACL` / `x-amz-acl` headers (preventing `501 NotImplemented` on Neon Object Storage), skips `CreateBucket` when `HeadBucket` succeeds, and logs a warning without failing startup if `PutBucketCors` is restricted on scoped keys.

### Option A: Neon Object Storage
1. Create a bucket (e.g., `loamgrid-prod`) and scoped S3 access key/secret in the Neon Console.
2. Configure bucket CORS in the Neon Console to allow `GET`, `PUT`, and `HEAD` from your Cloudflare Workers origin (e.g. `https://loamgrid-web.<subdomain>.workers.dev`) and expose `ETag`.
3. Set:
   - `S3_INTERNAL_ENDPOINT_URL` & `S3_PUBLIC_ENDPOINT_URL`: your Neon S3 HTTPS endpoint
   - `S3_REGION`: your Neon bucket region (e.g. `us-east-1`)
   - `S3_BUCKET`: `loamgrid-prod`
   - `S3_FORCE_PATH_STYLE`: `true`

### Option B: Cloudflare R2
1. Create an R2 bucket (`loamgrid-prod`) and an R2 API Token with Object Read & Write permissions for that bucket.
2. In R2 Bucket Settings → **CORS Policy**, allow `GET`, `PUT`, and `HEAD` from your web origin (`AllowedOrigins: ["https://loamgrid-web.<subdomain>.workers.dev"]`, `AllowedHeaders: ["*"]`, `ExposeHeaders: ["ETag"]`).
3. Set:
   - `S3_INTERNAL_ENDPOINT_URL`: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `S3_PUBLIC_ENDPOINT_URL`: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `S3_REGION`: `auto`
   - `S3_BUCKET`: `loamgrid-prod`
   - `S3_FORCE_PATH_STYLE`: `true`

---

## 3. Transactional Email (Resend)

1. Verify a sending domain in Resend (or use Resend's sandbox sender for initial testing).
2. Create an API key (`RESEND_API_KEY`) and set `EMAIL_FROM` (e.g. `LoamGrid <noreply@yourdomain.com>`).
3. Ensure `EMAIL_PROVIDER=resend` (and `EMAIL_ADAPTER=resend`) is set on Render; never use `smtp`/`mailpit` in cloud deployments.

---

## 4. Backend API & WebSockets (Render Free Web Service)

`render.yaml` defines `loamgrid-api` (`runtime: docker`, `plan: free`, `dockerfilePath: ./apps/api/Dockerfile`, `healthCheckPath: /api/v1/health`).

- `apps/api/Dockerfile` installs **only** `packages/loamgrid_core` and `apps/api` (zero `rasterio`, `numpy`, `pillow`, `pyproj`, or `pandas`) and starts Uvicorn with `--workers 1 --proxy-headers --forwarded-allow-ips='*'`, keeping memory safely inside Render's 512 MB limit and keeping Phase 11's in-memory `WebSocketBroker` consistent.
- Non-secret defaults in `render.yaml`:
  - `APP_ENV=production`, `TRUST_PROXY_HEADERS=true`, `AUTH_COOKIE_SAMESITE=none`, `AUTH_COOKIE_SECURE=true`, `EMAIL_PROVIDER=resend`, `EMAIL_ADAPTER=resend`, `JOB_DISPATCH_MODE=github_dispatch`, `SKIP_MIGRATIONS=true`.
- Fill all `sync: false` environment variables in Render after importing `render.yaml`:
  - `DATABASE_URL` (Neon pooled URL)
  - `S3_INTERNAL_ENDPOINT_URL`, `S3_PUBLIC_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`
  - `GITHUB_DISPATCH_TOKEN` (fine-grained GitHub PAT with `Contents: Read and write` or `Actions: Read and write` on `ombhalodiya21/LoamGrid` so `repository_dispatch` triggers `worker-drain.yml`)
  - `EMAIL_FROM`, `RESEND_API_KEY`
  - `JWT_SECRET_KEY` (`>= 32` random chars, e.g. `openssl rand -hex 32`)
  - `WEB_BASE_URL` (exact origin without trailing slash, e.g. `https://loamgrid-web.<subdomain>.workers.dev`)
  - `CORS_ALLOW_ORIGINS` (JSON list matching `WEB_BASE_URL`, e.g. `["https://loamgrid-web.<subdomain>.workers.dev"]`)

---

## 5. Async Scientific Worker (GitHub Actions)

`.github/workflows/worker-drain.yml` runs on `repository_dispatch` (`loamgrid-job-queued`), every 15 minutes (`*/15 * * * *`), or via manual `workflow_dispatch`.

Configure these **GitHub Repository Secrets**:
- `DATABASE_URL` (Neon pooled URL)
- `DATABASE_DIRECT_URL` (optional)
- `S3_ENDPOINT_URL` (or `S3_INTERNAL_ENDPOINT_URL`) and `S3_PUBLIC_ENDPOINT_URL`
- `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`
- `S3_FORCE_PATH_STYLE` (`true`)

---

## 6. Frontend Web App (Cloudflare Workers via `@opennextjs/cloudflare`)

`apps/web` is configured with `open-next.config.ts`, `wrangler.jsonc` (`nodejs_compat`, `ASSETS` static binding), and `images: { unoptimized: true }` in `next.config.ts`.

1. Add **GitHub Repository Secrets**:
   - `CLOUDFLARE_API_TOKEN` (Cloudflare API token with **Workers Scripts: Edit** permission)
   - `CLOUDFLARE_ACCOUNT_ID`
2. Add **GitHub Repository Variables** (**Settings → Secrets and variables → Actions → Variables**):
   - `NEXT_PUBLIC_API_BASE_URL` (required, e.g. `https://loamgrid-api.onrender.com`)
   - `NEXT_PUBLIC_VECTOR_STYLE_URL` (optional; defaults to OpenFreeMap Positron)
   - `NEXT_PUBLIC_SATELLITE_TILES_URL` (optional; defaults to EOxCloudless 2025)
   - `NEXT_PUBLIC_PMTILES_URL` (optional self-hosted PMTiles archive)
3. `.github/workflows/deploy-web-cloudflare.yml` builds on `ubuntu-latest` (`npm run build:cf`) and deploys (`npx wrangler deploy`) on `workflow_dispatch` or pushes to `main` touching `apps/web/**`. When Cloudflare secrets are absent (such as on forks), the workflow skips cleanly with a notice.

---

## 7. Verification & Preflight

Before cutting over production traffic:
```bash
python scripts/preflight_release1.py --mode repo-audit
python scripts/preflight_release1.py --mode strict-cloud --env-file .env.prod
```
Verify `/api/v1/health` returns `200` with `database.healthy: true` and `storage.healthy: true`.
