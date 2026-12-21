// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { defineConfig, devices } from "@playwright/test";

const isAuthFlow = process.argv.some((arg) => arg.includes("auth-flow"));
const baseURL =
  process.env.PLAYWRIGHT_BASE_URL ||
  process.env.WEB_URL ||
  (isAuthFlow ? "http://localhost:3000" : "http://localhost:3100");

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
    process.env.PLAYWRIGHT_BASE_URL || process.env.WEB_URL || isAuthFlow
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
