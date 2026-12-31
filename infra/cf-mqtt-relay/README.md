# LoamGrid Cloudflare Worker Cold-Wake MQTT Relay (`$0` Production Tier)

This zero-dependency Cloudflare Worker sits between **EMQX Cloud Serverless** and a **$0 Render Free** FastAPI service.
When Render Free sleeps after 15 minutes of inactivity, cold starts take ~45–60 seconds and return `502`/`503`/`504` on initial wake requests. This relay absorbs those transient wake errors and retries (`5s`, `15s`, `25s`) so physical sensor packets are not dropped.

## Architecture

```
Field Hardware / LoRaWAN Gateway
   │  MQTT/TLS over port 8883 (topic: loamgrid/{farm_id}/{device_code}/telemetry)
   ▼
EMQX Cloud Serverless (Spend Limit = $0)
   │  HTTP Server Connector (X-LoamGrid-Webhook-Secret)
   ▼
Cloudflare Worker Relay (worker.js, Free 100k req/day)
   │  Constant-time secret verification -> HMAC-SHA256 re-signing (X-LoamGrid-Signature + X-LoamGrid-Timestamp)
   │  Cold-wake retry loop (5s -> 15s -> 25s) on 502/503/504
   ▼
Render Free FastAPI (POST /api/v1/telemetry/mqtt-webhook)
```

## EMQX Cloud Serverless Setup (`$0` Spend Limit)

1. Create an **EMQX Cloud Serverless** deployment and immediately set the **Spend Limit to `$0`** (Free Tier includes 1M session-minutes/month, max **2 connectors** and **4 rules**).
2. Create **1 HTTP Server Connector** pointing to your deployed Cloudflare Worker URL (`https://loamgrid-cf-mqtt-relay.<subdomain>.workers.dev`) with custom header:
   - `X-LoamGrid-Webhook-Secret`: `<your MQTT_WEBHOOK_SECRET>`
   - `Content-Type`: `application/json`
3. Create **1 Rule** using the SQL copied from LoamGrid's **MQTT Setup** modal:
   ```sql
   SELECT timestamp, clientid, topic, payload FROM "loamgrid/+/+/telemetry"
   ```
   (Or scope per device/farm topic.)
4. Attach the HTTP Server Connector as the rule Action.
5. **Recommended Field Publish Cadence:** Configure hardware nodes to publish every **`15` to `60` minutes** (`min_ingest_interval_seconds = 900..3600`) so Render Free sleep budgets and EMQX free quotas are preserved.

## Deploying the Cloudflare Worker

```bash
cd infra/cf-mqtt-relay
npx wrangler secret put MQTT_WEBHOOK_SECRET
npx wrangler secret put MQTT_HMAC_SECRET
# Edit wrangler.jsonc -> vars.RENDER_API_BASE_URL to your Render API URL
npx wrangler deploy
```

Make sure the same `MQTT_HMAC_SECRET` is configured in Render's environment variables. If you skip the relay and point EMQX directly to Render, set `MQTT_WEBHOOK_SECRET` on Render instead.
