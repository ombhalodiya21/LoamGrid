// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.
// @vitest-environment node

import crypto from "node:crypto";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

interface RelayWorker {
  fetch(
    request: Request,
    env: {
      MQTT_WEBHOOK_SECRET?: string;
      MQTT_HMAC_SECRET?: string;
      RENDER_API_BASE_URL?: string;
    },
  ): Promise<Response>;
}

let worker: RelayWorker;

const ENV = {
  MQTT_WEBHOOK_SECRET: "emqx-relay-secret-2026",
  MQTT_HMAC_SECRET: "loamgrid-hmac-secret-2026",
  RENDER_API_BASE_URL: "https://loamgrid-api.onrender.com/",
};

describe("Cloudflare Worker MQTT cold-wake relay", () => {
  beforeAll(async () => {
    const workerUrl = pathToFileURL(
      path.resolve(__dirname, "../../../../infra/cf-mqtt-relay/worker.js"),
    ).href;
    const mod = (await import(/* @vite-ignore */ workerUrl)) as { default: RelayWorker };
    worker = mod.default;
  });

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("rejects invalid X-LoamGrid-Webhook-Secret with 401 without calling Render", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    const req = new Request("https://relay.loamgrid.workers.dev/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-LoamGrid-Webhook-Secret": "wrong-secret",
      },
      body: '{"topic":"loamgrid/11111111-1111-4111-8111-111111111111/SENS-1/telemetry"}',
    });

    const resp = await worker.fetch(req, ENV);
    expect(resp.status).toBe(401);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("rejects oversized payloads (> 65536 bytes) with 413 without calling Render", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const bigBody = "x".repeat(65_537);

    const req = new Request("https://relay.loamgrid.workers.dev/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-LoamGrid-Webhook-Secret": ENV.MQTT_WEBHOOK_SECRET,
      },
      body: bigBody,
    });

    const resp = await worker.fetch(req, ENV);
    expect(resp.status).toBe(413);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("strips X-LoamGrid-Webhook-Secret, sets X-LoamGrid-Broker-Source, and signs exact raw bytes without JSON mutation", async () => {
    // Deliberate irregular spacing/key order to verify raw bytes are NEVER re-stringified
    const rawJson = '{ "b" : 2,   "a": 1, "topic": "loamgrid/11111111-1111-4111-8111-111111111111/SENS-1/telemetry" }';
    let capturedHeaders: Headers | null = null;
    let capturedBodyBytes: Uint8Array | null = null;
    let capturedUrl = "";

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      capturedUrl = String(input);
      capturedHeaders = new Headers(init?.headers);
      capturedBodyBytes =
        init?.body instanceof Uint8Array
          ? init.body
          : new Uint8Array(await new Response(init?.body).arrayBuffer());
      return new Response(JSON.stringify({ status: "accepted", ingested_count: 1 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const req = new Request("https://relay.loamgrid.workers.dev/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-LoamGrid-Webhook-Secret": ENV.MQTT_WEBHOOK_SECRET,
        "X-MQTT-Topic": "loamgrid/11111111-1111-4111-8111-111111111111/SENS-1/telemetry",
        "X-Device-Secret": "lgd_dev_secret_123",
      },
      body: rawJson,
    });

    const resp = await worker.fetch(req, ENV);
    expect(resp.status).toBe(200);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(capturedUrl).toBe("https://loamgrid-api.onrender.com/api/v1/telemetry/mqtt-webhook");

    expect(capturedHeaders).not.toBeNull();
    expect(capturedHeaders!.get("X-LoamGrid-Webhook-Secret")).toBeNull();
    expect(capturedHeaders!.get("X-LoamGrid-Broker-Source")).toBe("cf_relay");
    expect(capturedHeaders!.get("X-MQTT-Topic")).toBe(
      "loamgrid/11111111-1111-4111-8111-111111111111/SENS-1/telemetry",
    );
    expect(capturedHeaders!.get("X-Device-Secret")).toBe("lgd_dev_secret_123");

    const forwardedText = new TextDecoder().decode(capturedBodyBytes!);
    expect(forwardedText).toBe(rawJson);

    const ts = capturedHeaders!.get("X-LoamGrid-Timestamp");
    const sig = capturedHeaders!.get("X-LoamGrid-Signature");
    expect(ts).toMatch(/^\d+$/);
    expect(sig).toMatch(/^sha256=[0-9a-f]{64}$/);

    const expectedHex = crypto
      .createHmac("sha256", ENV.MQTT_HMAC_SECRET)
      .update(Buffer.concat([Buffer.from(`${ts}.`, "utf8"), Buffer.from(rawJson, "utf8")]))
      .digest("hex");
    expect(sig).toBe(`sha256=${expectedHex}`);
  });

  it("retries upstream 503 -> 503 -> 200 with fresh timestamps and succeeds", async () => {
    let fakeNowMs = Date.parse("2026-12-31T10:00:00Z");
    vi.spyOn(Date, "now").mockImplementation(() => fakeNowMs);

    const delaysSeen: number[] = [];
    const origSetTimeout = globalThis.setTimeout;
    vi.spyOn(globalThis, "setTimeout").mockImplementation(((
      fn: (...args: unknown[]) => void,
      ms?: number,
      ...args: unknown[]
    ) => {
      if (ms === 5_000 || ms === 15_000 || ms === 25_000) {
        delaysSeen.push(ms);
        fakeNowMs += ms;
        return origSetTimeout(fn, 0, ...args);
      }
      return origSetTimeout(fn, ms, ...args);
    }) as typeof setTimeout);

    const timestampsSeen: string[] = [];
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (_input, init) => {
        const hdrs = new Headers(init?.headers);
        timestampsSeen.push(hdrs.get("X-LoamGrid-Timestamp") ?? "");
        if (timestampsSeen.length < 3) {
          return new Response("waking", { status: 503 });
        }
        return new Response(JSON.stringify({ status: "accepted", ingested_count: 1 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      });

    const req = new Request("https://relay.loamgrid.workers.dev/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-LoamGrid-Webhook-Secret": ENV.MQTT_WEBHOOK_SECRET,
      },
      body: '{"ok":true}',
    });

    const resp = await worker.fetch(req, ENV);

    expect(resp.status).toBe(200);
    expect(fetchSpy).toHaveBeenCalledTimes(3);
    expect(delaysSeen).toEqual([5_000, 15_000]);
    expect(Number(timestampsSeen[1])).toBe(Number(timestampsSeen[0]) + 5);
    expect(Number(timestampsSeen[2])).toBe(Number(timestampsSeen[1]) + 15);
  });

  it.each([400, 401, 403, 422, 429])(
    "fails fast with zero retries on upstream HTTP %s",
    async (status) => {
      const fetchSpy = vi
        .spyOn(globalThis, "fetch")
        .mockResolvedValue(new Response(JSON.stringify({ error: "rejected" }), { status }));

      const req = new Request("https://relay.loamgrid.workers.dev/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-LoamGrid-Webhook-Secret": ENV.MQTT_WEBHOOK_SECRET,
        },
        body: '{"ok":true}',
      });

      const resp = await worker.fetch(req, ENV);
      expect(resp.status).toBe(status);
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    },
  );
});
