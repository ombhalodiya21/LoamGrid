// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { defineConfig, devices } from "@playwright/test";

const isLiveStackFlow = process.argv.some(
  (arg) =>
    arg.includes("auth-flow") ||
    arg.includes("farms-invite-flow") ||
    arg.includes("parcels-map-flow") ||
    arg.includes("enrichment-flow") ||
    arg.includes("weather-flow") ||
    arg.includes("soil-flow") ||
    arg.includes("satellite-flow") ||
    arg.includes("telemetry-flow") ||
    arg.includes("mqtt-gateway-flow") ||
    arg.includes("research-export-flow") ||
    arg.includes("scouting-offline-flow") ||
    arg.includes("operations-economics-flow") ||
    arg.includes("advisories-digest-flow") ||
    arg.includes("release2-calibration-research-flow") ||
    arg.includes("management-zones-flow") ||
    arg.includes("vra-export-flow") ||
    arg.includes("cooperative-benchmarks-flow"),
);
const baseURL =
  process.env.PLAYWRIGHT_BASE_URL ||
  process.env.WEB_URL ||
  (isLiveStackFlow ? "http://localhost:3000" : "http://localhost:3100");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL,
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer:
    process.env.PLAYWRIGHT_BASE_URL || process.env.WEB_URL || isLiveStackFlow
      ? undefined
      : {
          command: "npm run dev -- --port 3100",
          url: baseURL,
          reuseExistingServer: !process.env.CI,
          timeout: 120_000,
          env: {
            ...process.env,
            ENABLE_DESIGN_SYSTEM: process.env.ENABLE_DESIGN_SYSTEM ?? "true",
          },
        },
});
