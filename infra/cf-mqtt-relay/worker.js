// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.
// Zero-dependency Cloudflare Worker cold-wake relay for EMQX Cloud Serverless -> Render Free.

const MAX_BODY_BYTES = 65_536;
const RETRY_DELAYS_MS = [5_000, 15_000, 25_000];
const WAKE_RETRY_STATUSES = new Set([502, 503, 504]);

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

async function constantTimeEqual(a, b) {
  const encoder = new TextEncoder();
  const [digestA, digestB] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(a)),
    crypto.subtle.digest("SHA-256", encoder.encode(b)),
  ]);
  const bytesA = new Uint8Array(digestA);
  const bytesB = new Uint8Array(digestB);
  let diff = a.length === b.length ? 0 : 1;
  for (let i = 0; i < bytesA.length; i += 1) {
    diff |= bytesA[i] ^ bytesB[i];
  }
  return diff === 0;
}

async function computeHmacHex(secret, messageBytes) {
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sigBuffer = await crypto.subtle.sign("HMAC", key, messageBytes);
  return Array.from(new Uint8Array(sigBuffer))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") {
      return jsonResponse({ error: "method_not_allowed" }, 405);
    }

    const expectedWebhookSecret = (env.MQTT_WEBHOOK_SECRET || "").trim();
    const hmacSecret = (env.MQTT_HMAC_SECRET || "").trim();
    const renderBaseUrl = (env.RENDER_API_BASE_URL || "").trim().replace(/\/+$/, "");

    if (!expectedWebhookSecret || !hmacSecret || !renderBaseUrl) {
      return jsonResponse({ error: "relay_not_configured" }, 503);
    }

    const incomingSecret = (request.headers.get("X-LoamGrid-Webhook-Secret") || "").trim();
    if (!incomingSecret || !(await constantTimeEqual(expectedWebhookSecret, incomingSecret))) {
      return jsonResponse({ error: "unauthorized" }, 401);
    }

    const rawBytes = new Uint8Array(await request.arrayBuffer());
    if (rawBytes.byteLength > MAX_BODY_BYTES) {
      return jsonResponse({ error: "payload_too_large" }, 413);
    }

    let outgoingBodyBytes = rawBytes;
    try {
      const parsed = JSON.parse(new TextDecoder().decode(rawBytes));
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        parsed.broker_source = "cf_relay";
        outgoingBodyBytes = new TextEncoder().encode(JSON.stringify(parsed));
      }
    } catch {
      return jsonResponse({ error: "invalid_json" }, 422);
    }

    const timestampSec = Math.floor(Date.now() / 1000);
    const prefixBytes = new TextEncoder().encode(`${timestampSec}.`);
    const signingInput = new Uint8Array(prefixBytes.length + outgoingBodyBytes.length);
    signingInput.set(prefixBytes, 0);
    signingInput.set(outgoingBodyBytes, prefixBytes.length);
    const signatureHex = await computeHmacHex(hmacSecret, signingInput);

    const targetUrl = `${renderBaseUrl}/api/v1/telemetry/mqtt-webhook`;
    const forwardHeaders = new Headers({
      "Content-Type": "application/json",
      "X-LoamGrid-Timestamp": String(timestampSec),
      "X-LoamGrid-Signature": `sha256=${signatureHex}`,
    });
    const mqttTopicHeader = request.headers.get("X-MQTT-Topic");
    if (mqttTopicHeader) {
      forwardHeaders.set("X-MQTT-Topic", mqttTopicHeader);
    }
    const deviceSecretHeader = request.headers.get("X-Device-Secret");
    if (deviceSecretHeader) {
      forwardHeaders.set("X-Device-Secret", deviceSecretHeader);
    }

    let lastResponse = null;
    for (let attempt = 0; attempt <= RETRY_DELAYS_MS.length; attempt += 1) {
      try {
        const resp = await fetch(targetUrl, {
          method: "POST",
          headers: forwardHeaders,
          body: outgoingBodyBytes,
        });
        if (!WAKE_RETRY_STATUSES.has(resp.status)) {
          const respText = await resp.text();
          return new Response(respText, {
            status: resp.status,
            headers: {
              "Content-Type": resp.headers.get("Content-Type") || "application/json",
            },
          });
        }
        lastResponse = resp;
      } catch {
        lastResponse = null;
      }

      if (attempt < RETRY_DELAYS_MS.length) {
        await sleep(RETRY_DELAYS_MS[attempt]);
      }
    }

    const finalStatus = lastResponse ? lastResponse.status : 503;
    return jsonResponse({ error: "upstream_sleep_timeout", upstream_status: finalStatus }, finalStatus);
  },
};
