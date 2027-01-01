// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { expect, test, type Page } from "@playwright/test";

const VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "laptop-1280", width: 1280, height: 800 },
  { name: "tablet-768", width: 768, height: 1024 },
  { name: "mobile-390", width: 390, height: 844 },
] as const;

const MOCK_HEALTH_PAYLOAD = {
  status: "healthy",
  version: "0.2.0",
  environment: "test",
  request_id: "req-e2e-health-001",
  timestamp_utc: "2026-12-20T04:00:00Z",
  database: {
    healthy: true,
    detail: "ok",
    postgis_version: "3.5 USE_GEOS=1",
    alembic_revision: "0002_auth_identity_and_audit",
  },
  storage: {
    healthy: true,
    detail: "ok",
    bucket: "loamgrid-dev",
    internal_endpoint: "http://seaweedfs:8333",
    public_endpoint: "http://localhost:8333",
  },
  worker_queue: {
    queued: 0,
    running: 0,
    dead_letter: 0,
    detail: "ok",
  },
  adapters: {
    storage: "s3_seaweedfs",
    jobs: "postgres_worker_loop",
    raster: "presigned_s3_overlay",
    email: "smtp_mailpit",
  },
};

const MOCK_METHODOLOGY_PAYLOAD = {
  version: "0.2.0",
  request_id: "req-e2e-meth-001",
  timestamp_utc: "2026-12-20T04:00:00Z",
  formulas: [
    {
      id: "ndmi",
      name: "Normalized Difference Moisture Index (NDMI)",
      category: "remote_sensing",
      formula: "(B08 - B11) / (B08 + B11)",
      method_version: "ndmi-scl-v1.0.0",
      data_kind: "satellite_derived",
      native_resolution_m: 20,
      resampling_note: "B11 SWIR band has 20 m native resolution.",
      assumptions: ["Excluded SCL classes: 0, 1, 3, 8, 9, 10, 11."],
      limitations: ["Canopy water indicator only; verify anomalies in-field."],
    },
  ],
  attributions: [
    {
      provider: "Copernicus Sentinel-2 L2A",
      attribution: "Contains modified Copernicus Sentinel data [2026].",
      license: "Open Access",
      terms_note: "ESA/Copernicus do not endorse derivative outputs.",
    },
  ],
  advisory_boundary:
    "Decision-support estimates only; never replace physical field inspection.",
};

const MOCK_DEMO_PAYLOAD = {
  workspace_id: "demo-valley-view-001",
  farm_name: "Valley View Demonstration Farm",
  region_label: "Semi-Arid Loam Bench · 22.30° N, 70.80° E",
  is_read_only: true,
  seed_notice: "Seeded read-only demonstration dataset.",
  generated_at: "2026-12-18T06:15:00Z",
  request_id: "req-e2e-demo-001",
  parcels: [
    {
      parcel_id: "demo-north-block",
      name: "North Block",
      code: "VV-NB-01",
      area_ha: 18.4,
      perimeter_m: 1742,
      crop_name: "Winter Wheat",
      growth_stage: "Heading (Zadoks 55)",
      previous_crop: "Soybean",
      crop_color_hex: "#D9A441",
      status_tone: "inspect",
      centroid: { lat: 22.3048, lon: 70.8024 },
      geometry: {
        type: "Polygon",
        coordinates: [[[70.8, 22.3], [70.81, 22.3], [70.81, 22.31], [70.8, 22.3]]],
        svg_preview_points: [
          { x: 24, y: 28 },
          { x: 184, y: 20 },
          { x: 196, y: 132 },
          { x: 16, y: 140 },
        ],
      },
      satellite_passes: [
        {
          data: {
            scene_id: "S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112",
            index_code: "NDMI",
            formula: "(B08 - B11) / (B08 + B11)",
            status: "ready",
            mean: 0.241,
            p10: 0.149,
            p90: 0.338,
            cloud_cover_pct: 8.0,
            valid_pixel_fraction: 0.92,
            pixel_count_total: 1840,
            pixel_count_valid: 1693,
            scl_rule_version: "scl-v1.0.0",
          },
          provenance: {
            data_kind: "satellite_derived",
            epistemic_badge: "ESTIMATED",
            source_name: "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
            source_identifier: "S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112",
            source_citation: "Contains modified Copernicus Sentinel data [2026].",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-14T05:32:11Z",
            method_name: "Sentinel-2 L2A NDMI with SCL cloud/shadow masking",
            method_version: "ndmi-scl-v1.0.0",
            spatial_resolution_m: 20,
            resampling_method: "bilinear",
            uncertainty: {
              metric: "iqr",
              value: 0.189,
              unit: "index_units",
              valid_pixel_fraction: 0.92,
              missing_days: null,
              notes: "B11 SWIR band has 20 m native resolution.",
            },
            assumptions: ["Excluded SCL classes: 0, 1, 3, 8, 9, 10, 11."],
            missing_inputs: [],
            advisory_boundary_note: "Canopy water indicator only.",
          },
        },
      ],
      weather_summary: {
        data: {
          window_label: "2026-12-12 to 2026-12-18",
          total_precip_mm: 5.4,
          mean_et0_mm_day: 3.47,
          spray_window_note: "4 favorable days",
          days: [
            {
              date: "2026-12-18",
              temp_min_c: 10.8,
              temp_max_c: 22.1,
              precip_mm: 0.0,
              wind_max_ms: 2.6,
              et0_mm: 3.2,
              spray_window: "favorable",
            },
          ],
        },
        provenance: {
          data_kind: "forecast",
          epistemic_badge: "ESTIMATED",
          source_name: "Open-Meteo",
          source_identifier: "om-north",
          source_citation: "Weather data by Open-Meteo.com",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-12-18T00:00:00Z",
          method_name: "NWP forecast",
          method_version: "weather-v1.0.0",
          spatial_resolution_m: 11000,
          resampling_method: "nearest_grid_cell",
          uncertainty: {
            metric: "missing_days",
            value: 0,
            unit: "days",
            valid_pixel_fraction: null,
            missing_days: 0,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Verify wind on-site.",
        },
      },
      water_balance: {
        data: {
          status: "ready",
          crop_kc_mid: 1.15,
          soil_awc_mm_per_m: 150,
          latest_et0_mm: 3.2,
          latest_etc_mm: 3.68,
          latest_depletion_mm: 34.2,
          latest_gdd_cumulative: 486.5,
          daily_series: [],
        },
        provenance: {
          data_kind: "reanalysis",
          epistemic_badge: "ESTIMATED",
          source_name: "NASA POWER",
          source_identifier: "wb-north",
          source_citation: "NASA LaRC POWER",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-12-18T00:00:00Z",
          method_name: "FAO-56",
          method_version: "fao56-wb-v1.0.0",
          spatial_resolution_m: 50000,
          resampling_method: "nearest_grid_cell",
          uncertainty: {
            metric: "rmse",
            value: 3.2,
            unit: "mm",
            valid_pixel_fraction: null,
            missing_days: 0,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Estimate only.",
        },
      },
      soil_baseline: {
        data: {
          source_scale_m: 250,
          horizons: [
            {
              depth_interval_cm: "0-5",
              soc_q05_g_kg: 5.4,
              soc_q50_g_kg: 8.9,
              soc_q95_g_kg: 14.2,
              ph_q50: 7.4,
              clay_pct_q50: 32.5,
            },
          ],
        },
        provenance: {
          data_kind: "global_model",
          epistemic_badge: "ESTIMATED",
          source_name: "ISRIC SoilGrids v2.0",
          source_identifier: "sg-north",
          source_citation: "SoilGrids v2.0 CC BY 4.0",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2021-01-01T00:00:00Z",
          method_name: "QRF 250 m",
          method_version: "soilgrids-v2.0",
          spatial_resolution_m: 250,
          resampling_method: "bilinear",
          uncertainty: {
            metric: "q05_q95_interval",
            value: { lower: 5.4, upper: 14.2 },
            unit: "g/kg",
            valid_pixel_fraction: null,
            missing_days: null,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Not a lab assay.",
        },
      },
      soil_lab_assay: {
        data: {
          sample_code: "VV-LAB-2026-014",
          sampled_on: "2026-11-24",
          depth_interval_cm: "0-15 cm",
          lab_name: "Regional Soil Lab",
          analytical_method: "Walkley-Black",
          soc_g_kg: 11.8,
          ph_h2o: 7.2,
          available_p_mg_kg: 24.6,
        },
        provenance: {
          data_kind: "lab_measured",
          epistemic_badge: "MEASURED",
          source_name: "Field Soil Laboratory Assay",
          source_identifier: "VV-LAB-2026-014",
          source_citation: "Certificate VV-LAB-2026-014",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-11-24T08:30:00Z",
          method_name: "Walkley-Black",
          method_version: "lab-assay-v1.0.0",
          spatial_resolution_m: null,
          resampling_method: null,
          uncertainty: {
            metric: "std_dev",
            value: 0.35,
            unit: "g/kg",
            valid_pixel_fraction: null,
            missing_days: null,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Measured sample.",
        },
      },
      soil_moisture_comparison: {
        dates: ["Dec 08", "Dec 10", "Dec 12", "Dec 14", "Dec 16", "Dec 18"],
        modeled_vwc_pct: [27.5, 26.2, 25.0, 23.8, 22.4, 24.9],
        measured_vwc_pct: [28.1, 26.9, 25.4, 23.2, 21.8, 26.4],
        modeled_provenance: {
          data: "FAO-56",
          provenance: {
            data_kind: "reanalysis",
            epistemic_badge: "ESTIMATED",
            source_name: "FAO-56",
            source_identifier: "fao56-nb",
            source_citation: "NASA POWER",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "FAO-56",
            method_version: "fao56-wb-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: "rmse",
              value: 1.8,
              unit: "%",
              valid_pixel_fraction: null,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "Modeled.",
          },
        },
        measured_provenance: {
          data: "Probe",
          provenance: {
            data_kind: "observed",
            epistemic_badge: "MEASURED",
            source_name: "Field Probe",
            source_identifier: "probe-nb",
            source_citation: "Demo instrumentation",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "Capacitance probe",
            method_version: "field-probe-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: "sensor_accuracy",
              value: 0.9,
              unit: "%",
              valid_pixel_fraction: null,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "Measured.",
          },
        },
      },
      advisories: [
        {
          data: {
            advisory_id: "adv-north-ndmi-01",
            severity: "inspect",
            title: "Inspect irrigation line on North Block",
            summary: "NDMI declined along eastern lateral.",
            rule_code: "ndmi_drop_plus_depletion_v1",
            thresholds: ["NDMI delta <= -0.050"],
            linked_scene_id: "S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112",
            linked_metric_delta: "NDMI -0.068",
          },
          provenance: {
            data_kind: "satellite_derived",
            epistemic_badge: "PROVISIONAL",
            source_name: "LoamGrid Uncalibrated Screening Rule Engine",
            source_identifier: "S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112",
            source_citation: "Contains modified Copernicus Sentinel data [2026].",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-14T05:32:11Z",
            method_name: "Uncalibrated NDMI screening",
            method_version: "advisory-screen-v1.0.0",
            spatial_resolution_m: 20,
            resampling_method: "bilinear",
            uncertainty: {
              metric: "valid_pixel_fraction",
              value: 0.92,
              unit: "fraction",
              valid_pixel_fraction: 0.92,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "PROVISIONAL uncalibrated regional screening rule.",
          },
        },
      ],
      scouting_logs: [],
    },
  ],
};

async function installApiMocks(page: Page) {
  await page.route("**/api/v1/health", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_HEALTH_PAYLOAD),
    });
  });
  await page.route("**/api/v1/methodology", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_METHODOLOGY_PAYLOAD),
    });
  });
  await page.route("**/api/v1/providers/status", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            provider: "open_meteo",
            state: "closed",
            consecutive_failures: 0,
            failure_threshold: 4,
            cooldown_until: null,
            last_success_at: "2026-12-22T10:00:00Z",
            last_failure_at: null,
            last_error_code: null,
          },
          {
            provider: "nasa_power",
            state: "closed",
            consecutive_failures: 0,
            failure_threshold: 4,
            cooldown_until: null,
            last_success_at: "2026-12-22T10:00:00Z",
            last_failure_at: null,
            last_error_code: null,
          },
          {
            provider: "soilgrids",
            state: "closed",
            consecutive_failures: 0,
            failure_threshold: 4,
            cooldown_until: null,
            last_success_at: "2026-12-22T10:00:00Z",
            last_failure_at: null,
            last_error_code: null,
          },
          {
            provider: "planetary_computer",
            state: "closed",
            consecutive_failures: 0,
            failure_threshold: 4,
            cooldown_until: null,
            last_success_at: "2026-12-22T10:00:00Z",
            last_failure_at: null,
            last_error_code: null,
          },
        ],
        open_count: 0,
        checked_at_utc: "2026-12-22T10:00:00Z",
      }),
    });
  });
  await page.route("**/api/v1/demo/workspace", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_DEMO_PAYLOAD),
    });
  });
}

async function assertZeroHorizontalOverflow(page: Page, contextLabel: string) {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(
    overflow.scrollWidth,
    `${contextLabel}: horizontal overflow (${overflow.scrollWidth} > ${overflow.innerWidth})`,
  ).toBeLessThanOrEqual(overflow.innerWidth);
}

async function assertZeroSiblingOverlaps(page: Page, contextLabel: string) {
  const collisions = await page.evaluate(() => {
    const groups: Element[][] = [];

    document
      .querySelectorAll("header, header > div, section.grid, .grid")
      .forEach((container) => {
        const children = Array.from(container.children).filter((el) => {
          const style = window.getComputedStyle(el);
          if (
            style.display === "none" ||
            style.visibility === "hidden" ||
            style.position === "fixed" ||
            style.position === "absolute"
          ) {
            return false;
          }
          const rect = el.getBoundingClientRect();
          return rect.width > 1 && rect.height > 1;
        });
        if (children.length > 1) {
          groups.push(children);
        }
      });

    const headerActions = Array.from(
      document.querySelectorAll("header a, header button"),
    ).filter((el) => {
      const rect = el.getBoundingClientRect();
      return rect.width > 1 && rect.height > 1;
    });
    if (headerActions.length > 1) {
      groups.push(headerActions);
    }

    const found: string[] = [];
    const tolerance = 1;

    for (const siblings of groups) {
      for (let i = 0; i < siblings.length; i += 1) {
        const a = siblings[i]!;
        const ra = a.getBoundingClientRect();
        for (let j = i + 1; j < siblings.length; j += 1) {
          const b = siblings[j]!;
          if (a.contains(b) || b.contains(a)) continue;
          const rb = b.getBoundingClientRect();
          const overlapW = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
          const overlapH = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
          if (overlapW > tolerance && overlapH > tolerance) {
            found.push(
              `${a.tagName}.${a.className.toString().slice(0, 30)} overlaps ${b.tagName}.${b.className.toString().slice(0, 30)} by ${Math.round(overlapW)}x${Math.round(overlapH)}px`,
            );
          }
        }
      }
    }

    return found;
  });

  expect(collisions, `${contextLabel}: sibling collisions detected`).toEqual([]);
}

function attachConsoleGuards(page: Page) {
  const pageErrors: string[] = [];
  const consoleErrors: string[] = [];
  const hydrationWarnings: string[] = [];

  page.on("pageerror", (err) => pageErrors.push(err.message));
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    } else if (
      msg.type() === "warning" &&
      /hydrat|did not match|mismatch/i.test(msg.text())
    ) {
      hydrationWarnings.push(msg.text());
    }
  });

  return {
    assertClean() {
      expect(pageErrors, "uncaught page errors").toEqual([]);
      expect(consoleErrors, "console.error calls").toEqual([]);
      expect(hydrationWarnings, "hydration warnings").toEqual([]);
    },
  };
}

for (const vp of VIEWPORTS) {
  test.describe(`Layout smoke @ ${vp.name} (${vp.width}x${vp.height})`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } });

    test("renders light editorial / cleanly and toggles MethodologyDrawer", async ({ page }) => {
      const guard = attachConsoleGuards(page);
      await installApiMocks(page);
      await page.goto("/", { waitUntil: "networkidle" });

      await expect(
        page.getByRole("heading", {
          name: /Know what to inspect next/i,
        }),
      ).toBeVisible();
      await assertZeroHorizontalOverflow(page, `/ @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/ @ ${vp.name}`);

      await page.keyboard.press("m");
      const drawer = page.getByRole("dialog");
      await expect(drawer).toBeVisible();
      await expect(drawer.getByText("Methodology & Provenance Registry")).toBeVisible();
      await assertZeroHorizontalOverflow(page, `/ drawer @ ${vp.name}`);

      await page.keyboard.press("Escape");
      await expect(drawer).toBeHidden();
      guard.assertClean();
    });

    test("renders /demo without login redirect and opens ProvenancePopover cleanly", async ({
      page,
    }) => {
      const guard = attachConsoleGuards(page);
      await installApiMocks(page);
      await page.goto("/demo", { waitUntil: "networkidle" });

      expect(page.url()).toContain("/demo");
      await expect(
        page.getByText("Public Demo Workspace · Seeded Read-Only Data").first(),
      ).toBeVisible();
      await expect(
        page.getByText("Inspect irrigation line on North Block"),
      ).toBeVisible();
      await assertZeroHorizontalOverflow(page, `/demo @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/demo @ ${vp.name}`);

      const methodButtons = page.getByRole("button", { name: "Method", exact: true });
      await methodButtons.first().click();

      const popover = page.getByRole("dialog");
      await expect(popover).toBeVisible();
      await expect(
        popover.getByText(
          /S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112/,
        ),
      ).toBeVisible();

      const popoverBox = await popover.boundingBox();
      expect(popoverBox).not.toBeNull();
      expect(popoverBox!.x).toBeGreaterThanOrEqual(0);
      expect(popoverBox!.x + popoverBox!.width).toBeLessThanOrEqual(vp.width);
      await assertZeroHorizontalOverflow(page, `/demo popover @ ${vp.name}`);

      await page.keyboard.press("Escape");
      await expect(popover).toBeHidden();
      guard.assertClean();
    });

    for (const authRoute of ["/login", "/signup", "/forgot-password"] as const) {
      test(`renders ${authRoute} without overflow or sibling overlaps`, async ({ page }) => {
        const guard = attachConsoleGuards(page);
        await installApiMocks(page);
        await page.goto(authRoute, { waitUntil: "networkidle" });

        await assertZeroHorizontalOverflow(page, `${authRoute} @ ${vp.name}`);
        await assertZeroSiblingOverlaps(page, `${authRoute} @ ${vp.name}`);
        guard.assertClean();
      });
    }

    test("renders /status diagnostics cleanly without unauthenticated 401 noise and toggles MethodologyDrawer", async ({ page }) => {
      const guard = attachConsoleGuards(page);
      await installApiMocks(page);
      let providerStatusCalls = 0;
      await page.route("**/api/v1/providers/status", async (route) => {
        providerStatusCalls += 1;
        await route.fulfill({ status: 401, body: "{}" });
      });

      await page.goto("/status", { waitUntil: "networkidle" });

      await expect(page.getByText("Control Plane Health")).toBeVisible();
      await expect(page.getByText("Sign in required for live circuit telemetry")).toBeVisible();
      expect(providerStatusCalls).toBe(0);
      await assertZeroHorizontalOverflow(page, `/status @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/status @ ${vp.name}`);

      await page.keyboard.press("m");
      const drawer = page.getByRole("dialog");
      await expect(drawer).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(drawer).toBeHidden();
      guard.assertClean();
    });

    test("renders public /methodology documentation page cleanly without auth or 401 noise", async ({
      page,
    }) => {
      const guard = attachConsoleGuards(page);
      const unauthorizedUrls: string[] = [];
      page.on("response", (res) => {
        if (res.status() === 401) {
          unauthorizedUrls.push(res.url());
        }
      });
      await installApiMocks(page);
      await page.goto("/methodology", { waitUntil: "networkidle" });

      await expect(
        page.getByRole("heading", {
          name: /LoamGrid Methodology & Provenance Specification/i,
        }),
      ).toBeVisible();
      await expect(page.getByText(/Copernicus Sentinel-2 L2A/i).first()).toBeVisible();
      expect(unauthorizedUrls, "unexpected 401 responses on /methodology").toEqual([]);
      await assertZeroHorizontalOverflow(page, `/methodology @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/methodology @ ${vp.name}`);
      guard.assertClean();
    });

    test("renders /design-system cleanly and opens ProvenancePopover without clipping", async ({
      page,
    }) => {
      const guard = attachConsoleGuards(page);
      await installApiMocks(page);
      await page.goto("/design-system", { waitUntil: "networkidle" });

      await expect(
        page.getByText("4. Canonical Provenance Contracts (PROVENANCE_CONTRACT.md)"),
      ).toBeVisible();
      await assertZeroHorizontalOverflow(page, `/design-system @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/design-system @ ${vp.name}`);

      const methodButtons = page.getByRole("button", { name: "Method", exact: true });
      await methodButtons.first().click();

      const popover = page.getByRole("dialog");
      await expect(popover).toBeVisible();
      const popoverBox = await popover.boundingBox();
      expect(popoverBox).not.toBeNull();
      expect(popoverBox!.x).toBeGreaterThanOrEqual(0);
      expect(popoverBox!.x + popoverBox!.width).toBeLessThanOrEqual(vp.width);

      await page.keyboard.press("Escape");
      await expect(popover).toBeHidden();
      guard.assertClean();
    });

    test("renders /invitations/accept missing/invalid token states cleanly", async ({ page }) => {
      const guard = attachConsoleGuards(page);
      await installApiMocks(page);
      await page.route("**/api/v1/invitations/preview*", async (route) => {
        const url = new URL(route.request().url());
        const tok = url.searchParams.get("token");
        if (tok === "expired-smoke-token-1234") {
          await route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              farm_id: "11111111-1111-4111-8111-111111111111",
              farm_name: "Valley View Cooperative",
              role: "agronomist",
              inviter_display_name: "Farm Admin",
              invited_email_masked: "a***@example.org",
              expires_at: "2026-12-01T00:00:00Z",
              status: "expired",
              email_matches: null,
            }),
          });
          return;
        }
        await route.fulfill({
          status: 404,
          contentType: "application/json",
          body: JSON.stringify({
            error: {
              code: "not_found",
              message: "Invitation not found.",
              request_id: "req-e2e-inv-404",
              details: {},
            },
          }),
        });
      });

      await page.goto("/invitations/accept", { waitUntil: "load" });
      await expect(page.getByText("Invitation token missing")).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/invitations/accept missing @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/invitations/accept missing @ ${vp.name}`);

      await page.goto("/invitations/accept?token=expired-smoke-token-1234", {
        waitUntil: "load",
      });
      await expect(page.getByText(/This invitation expired on/i)).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/invitations/accept expired @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/invitations/accept expired @ ${vp.name}`);
      guard.assertClean();

      await page.goto("/invitations/accept?token=invalid-smoke-token-1234", {
        waitUntil: "load",
      });
      await expect(page.getByText("Invitation not found")).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/invitations/accept invalid @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/invitations/accept invalid @ ${vp.name}`);
    });

    test("renders /app and /app/farms/[farmId] with AppLeftRail and zero overlaps", async ({
      page,
    }) => {
      test.setTimeout(180_000);
      const guard = attachConsoleGuards(page);
      await installApiMocks(page);

      const smokeFarmId = "11111111-1111-4111-8111-111111111111";
      const smokeUserId = "22222222-2222-4222-8222-222222222222";
      const smokeFarm = {
        id: smokeFarmId,
        name: "Smoke Test Cooperative",
        country_code: "US",
        timezone: "America/Chicago",
        default_location: { lon: -93.625, lat: 41.5868 },
        owner_user_id: smokeUserId,
        my_role: "admin",
        member_count: 1,
        quotas: {
          max_parcels: 25,
          max_parcel_area_ha: 2500,
          max_total_area_ha: 10000,
          max_daily_stac_jobs: 20,
          max_storage_mb: 250,
        },
        created_at: "2026-12-20T04:00:00Z",
        updated_at: "2026-12-20T04:00:00Z",
      };

      await page.route("**/api/v1/auth/refresh", async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            access_token: "e2e-smoke-access-token",
            token_type: "bearer",
            expires_in: 900,
            user: {
              id: smokeUserId,
              email: "smoke@example.org",
              display_name: "Smoke Agronomist",
              email_verified_at: "2026-12-20T04:00:00Z",
              preferred_units: "metric",
              currency_code: "USD",
              locale: "en",
              created_at: "2026-12-20T04:00:00Z",
            },
          }),
        });
      });
      await page.route("**/api/v1/farms?*", async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ items: [smokeFarm], total: 1, limit: 100, offset: 0 }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(smokeFarm),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/quotas`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            limits: smokeFarm.quotas,
            parcels_used: 1,
            total_area_ha_used: 10.0,
            daily_stac_jobs_used: 2,
            storage_mb_used: 0,
          }),
        });
      });

      const smokeParcelId = "33333333-3333-4333-8333-333333333333";
      const smokeParcel = {
        id: smokeParcelId,
        farm_id: smokeFarmId,
        parcel_code: "P-001",
        name: "Smoke North Block",
        boundary: {
          type: "Polygon",
          coordinates: [
            [
              [-93.626, 41.586],
              [-93.624, 41.586],
              [-93.624, 41.588],
              [-93.626, 41.588],
              [-93.626, 41.586],
            ],
          ],
        },
        area_ha: 10.0,
        perimeter_m: 1200.0,
        perimeter_crs_epsg: 32615,
        centroid: { lon: -93.625, lat: 41.587 },
        bbox: [-93.626, 41.586, -93.624, 41.588],
        label_point: { longitude: -93.625, latitude: 41.587 },
        status: "active",
        notes: null,
        active_season: {
          id: "44444444-4444-4444-8444-444444444444",
          season_year: 2026,
          crop_name: "Winter Wheat",
          variety: null,
          crop_preset_id: null,
          color_key: "wheat",
          sowing_date: "2025-10-15",
          expected_harvest_date: "2026-06-20",
          irrigation_method: "rainfed",
          status: "active",
        },
        previous_season: {
          id: "55555555-5555-4555-8555-555555555555",
          season_year: 2025,
          crop_name: "Soybean",
          variety: null,
          crop_preset_id: null,
          color_key: "soy",
          sowing_date: "2025-05-10",
          expected_harvest_date: "2025-09-25",
          irrigation_method: "rainfed",
          status: "harvested",
        },
        created_at: "2026-12-20T04:00:00Z",
        updated_at: "2026-12-20T04:00:00Z",
      };

      await page.route(`**/api/v1/farms/${smokeFarmId}/advisories*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            items: [
              {
                id: "77777777-7777-4777-8777-777777777777",
                farm_id: smokeFarmId,
                parcel_id: smokeParcelId,
                parcel_name: "Smoke North Block",
                rule_code: "water_deficit_inspect",
                fingerprint: `water_deficit:${smokeParcelId}:season`,
                severity: "high",
                status: "open",
                epistemic_badge: "ESTIMATED",
                data_kind: "reanalysis",
                title: "Root-zone water deficit elevated on Smoke North Block",
                summary: "Cumulative deficit reached 80.0 mm.",
                recommended_action: "Inspect soil moisture in field.",
                method_version: "advisory-rules-v1.0",
                thresholds_json: { high_deficit_mm: 75.0 },
                evidence_json: { cumulative_deficit_mm: 80.0 },
                advisory_boundary_note: "Model estimate only.",
                first_detected_at: "2026-12-20T04:00:00Z",
                last_evaluated_at: "2026-12-20T04:00:00Z",
                snoozed_until: null,
                acknowledged_by_user_id: null,
                acknowledged_at: null,
                resolved_at: null,
                dismissed_reason: null,
                task_count: 0,
                created_at: "2026-12-20T04:00:00Z",
                updated_at: "2026-12-20T04:00:00Z",
              },
            ],
            total: 1,
            limit: 25,
            offset: 0,
            open_high: 1,
            open_moderate: 0,
            open_info: 0,
            open_total: 1,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/tasks*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            items: [],
            total: 0,
            limit: 25,
            offset: 0,
            todo_count: 0,
            in_progress_count: 0,
            overdue_count: 0,
            done_count: 0,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/members*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            items: [],
            total: 0,
            limit: 100,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/notification-preferences*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            user_id: smokeUserId,
            farm_id: smokeFarmId,
            farm_timezone: "America/Chicago",
            digest_frequency: "off",
            digest_hour_local: 7,
            digest_weekday: 0,
            include_open_advisories: true,
            include_due_tasks: true,
            include_low_stock: true,
            send_when_empty: false,
            last_digest_sent_at: null,
          }),
        });
      });
      await page.route("**/api/v1/me", async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: smokeUserId,
            email: "smoke@example.org",
            display_name: "Smoke Agronomist",
            email_verified_at: "2026-12-20T04:00:00Z",
            preferred_units: "metric",
            currency_code: "USD",
            locale: "en",
            created_at: "2026-12-20T04:00:00Z",
          }),
        });
      });

      await page.route(`**/api/v1/farms/${smokeFarmId}/exports*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [
              {
                id: "99999999-9999-4999-8999-999999999999",
                farm_id: smokeFarmId,
                requested_by_user_id: smokeUserId,
                job_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                job_status: "succeeded",
                job_progress_pct: 100,
                job_stage_label: "ready",
                format: "csv",
                status: "succeeded",
                title: "Smoke Benchmark Bundle",
                domains: ["parcels", "soil_estimates", "soil_lab"],
                filters: {
                  parcel_ids: [smokeParcelId],
                  start_date: null,
                  end_date: null,
                  include_farm_features: true,
                  include_simulated_telemetry: false,
                },
                filename: "loamgrid-research-smoke.zip",
                mime_type: "application/zip",
                byte_size: 4096,
                sha256_checksum: "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
                row_counts: { parcels: 1, soil_estimates: 12, soil_lab: 1 },
                provenance_summary: { schema_version: "1.0", method_version: "research-export-v1.0" },
                error_code: null,
                error_message: null,
                expires_at: "2027-01-01T00:00:00Z",
                completed_at: "2026-12-25T14:00:00Z",
                created_at: "2026-12-25T13:59:00Z",
                updated_at: "2026-12-25T14:00:00Z",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
        });
      });

      await page.route(`**/api/v1/farms/${smokeFarmId}/research/experiments*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [],
            total: 0,
          }),
        });
      });

      await page.route(`**/api/v1/farms/${smokeFarmId}/parcels*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [smokeParcel],
            total: 1,
            limit: 100,
            offset: 0,
            season_year: 2026,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/features*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ items: [], total: 0, limit: 100, offset: 0 }),
        });
      });
      await page.route("**/api/v1/crop-presets", async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ items: [], total: 0 }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/seasons*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ items: [], total: 0 }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/jobs*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            parcel_id: smokeParcelId,
            latest_by_type: {},
            items: [],
            total: 0,
            limit: 20,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/analytics/multi-season*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              farm_id: smokeFarmId,
              parcel_id: smokeParcelId,
              selected_currency_code: null,
              available_years: [],
              available_crops: [],
              available_currencies: [],
              parcel_rollups: [],
              yearly_farm_series: [],
              rotation_summary: null,
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "observed",
              epistemic_badge: "INSUFFICIENT_INPUTS",
              method_version: "multi-season-analytics-v1.0",
            },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            parcel: smokeParcel,
            seasons: [],
            geometry_provenance: {
              area_method: "PostGIS GEOGRAPHY geodesic",
              perimeter_crs: "EPSG:32615",
              centroid_srid: 4326,
            },
          }),
        });
      });

      const smokeWeatherProv = {
        data_kind: "forecast",
        epistemic_badge: "ESTIMATED",
        source_name: "Open-Meteo Forecast",
        source_identifier: "open-meteo-smoke",
        source_citation: "Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0.",
        retrieved_at: "2026-12-23T06:00:00Z",
        observed_at: { start: "2026-12-23T00:00:00Z", end: "2026-12-25T00:00:00Z" },
        method_name: "FAO-56 & Stull Delta-T",
        method_version: "fao56-pm-v1.0",
        spatial_resolution_m: 11000,
        resampling_method: "nearest_grid_cell",
        uncertainty: {
          metric: "missing_days",
          value: 0,
          unit: "days",
          valid_pixel_fraction: null,
          missing_days: 0,
          notes: "Smoke fixture",
        },
        assumptions: ["Smoke test fixture"],
        missing_inputs: [],
        advisory_boundary_note: "Decision-support estimate only.",
      };

      await page.route(`**/api/v1/parcels/${smokeParcelId}/weather*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              timezone: "America/Chicago",
              elevation_m: 280,
              is_stale_cache: false,
              latest_job_status: "succeeded",
              latest_job_error_code: null,
              forecast_days: [],
              reanalysis_days: [],
              observed_days: [],
            },
            provenance: smokeWeatherProv,
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/spray-windows*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              timezone: "America/Chicago",
              status: "ready",
              is_stale_cache: false,
              go_hours: 48,
              caution_hours: 0,
              avoid_hours: 0,
              unavailable_hours: 0,
              thresholds: { wind_go_max_kmh: 15, wind_avoid_kmh: 22, gust_go_max_kmh: 22, gust_avoid_kmh: 28 },
              hours: Array.from({ length: 48 }, (_, i) => {
                const dt = new Date(Date.UTC(2026, 11, 23, 12 + i, 0, 0));
                const localDt = new Date(dt.getTime() - 6 * 3600_000);
                const label = localDt.toISOString().slice(0, 16).replace("T", " ");
                return {
                  observed_at: dt.toISOString(),
                  local_time_label: label,
                  status: "go",
                  temp_c: 18,
                  rh_pct: 62,
                  wet_bulb_c: 13.5,
                  delta_t_c: 4.5,
                  wind_10m_kmh: 9,
                  wind_gust_10m_kmh: 14,
                  precip_mm: 0,
                  precip_prob_pct: 5,
                  reasons: ["all_thresholds_within_go_bounds"],
                };
              }),
            },
            provenance: { ...smokeWeatherProv, method_version: "spray-delta-t-v1.0" },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/water-balance*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              season_id: null,
              season_year: null,
              crop_name: null,
              sowing_date: null,
              status: "insufficient_inputs",
              is_stale_cache: false,
              total_et0_mm: 14.2,
              total_etc_mm: null,
              total_precip_mm: null,
              total_effective_precip_mm: null,
              latest_cumulative_deficit_mm: null,
              current_crop_stage: null,
              missing_inputs: ["season.sowing_date", "season.crop_preset"],
              days: [],
            },
            provenance: {
              ...smokeWeatherProv,
              epistemic_badge: "INSUFFICIENT_INPUTS",
              missing_inputs: ["season.sowing_date", "season.crop_preset"],
            },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/gdd*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              season_id: null,
              crop_name: null,
              sowing_date: null,
              status: "insufficient_inputs",
              is_stale_cache: false,
              total_gdd: null,
              base_temp_c: null,
              upper_temp_c: null,
              current_crop_stage: null,
              observed_days: 0,
              missing_days: 0,
              missing_inputs: ["season.sowing_date"],
              days: [],
            },
            provenance: {
              ...smokeWeatherProv,
              epistemic_badge: "INSUFFICIENT_INPUTS",
              method_version: "gdd-capped-v1.0",
              missing_inputs: ["season.sowing_date"],
            },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/calibrations*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              effective: {
                is_calibrated: false,
                calibration_id: null,
                calibration_source: "default_uncalibrated",
                taw_mm: 100.0,
                root_depth_m: null,
                kc_ini_override: null,
                kc_mid_override: null,
                kc_end_override: null,
                soil_sample_id: null,
                season_id: null,
              },
              active_calibration: null,
              history: [],
            },
            provenance: {
              ...smokeWeatherProv,
              epistemic_badge: "ESTIMATED",
              method_version: "calibration-override-v1.0",
              missing_inputs: [],
            },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/soil/samples*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              items: [],
              total: 0,
              limit: 100,
              offset: 0,
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "lab_measured",
              epistemic_badge: "UNAVAILABLE",
              spatial_resolution_m: null,
              resampling_method: null,
            },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/soil/comparison*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            modeled_baseline: {
              data: {
                parcel_id: smokeParcelId,
                provider: "soilgrids",
                provider_version: "v2.0",
                spatial_cell_key: null,
                query_lon: null,
                query_lat: null,
                spatial_resolution_m: 250,
                status: "not_synced",
                inferred_topsoil_texture: null,
                is_stale_cache: false,
                latest_job_status: null,
                latest_job_error_code: null,
                properties: [],
              },
              provenance: {
                ...smokeWeatherProv,
                data_kind: "global_model",
                epistemic_badge: "UNAVAILABLE",
                spatial_resolution_m: 250,
                resampling_method: null,
              },
            },
            measured_lab_samples: {
              data: {
                parcel_id: smokeParcelId,
                items: [],
                total: 0,
                limit: 100,
                offset: 0,
              },
              provenance: {
                ...smokeWeatherProv,
                data_kind: "lab_measured",
                epistemic_badge: "UNAVAILABLE",
                spatial_resolution_m: null,
                resampling_method: null,
              },
            },
            depth_aligned_deltas: [],
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/disease-screening*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              risk_level: "low",
              matched_hours: 0,
              evaluated_hours: 24,
              precip_48h_mm: 0,
              thresholds_used: { fungal_rh_min_pct: 85 },
              rules: [],
              disclaimer:
                "Uncalibrated regional weather screening rule — indicates conditions worth scouting, not a validated disease forecast or diagnosis.",
              is_stale_cache: false,
            },
            provenance: {
              ...smokeWeatherProv,
              epistemic_badge: "PROVISIONAL",
              method_version: "disease-screen-v1.0",
            },
          }),
        });
      });

      const smokeSatSceneId = "66666666-6666-4666-8666-666666666666";
      const smokeSatProv = {
        ...smokeWeatherProv,
        data_kind: "satellite_derived",
        source_name: "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
        source_identifier: "S2A_MSIL2A_20261220T053000_N0511_R105_T15TVG_20261220T080000",
        source_citation:
          "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
        method_name: "Sentinel-2 L2A Parcel Zonal Indices with SCL Cloud Masking",
        method_version: "scl-mask-v1.0",
        spatial_resolution_m: 10,
        resampling_method: "bilinear_20m_to_10m_for_ndmi_ndre",
        uncertainty: {
          metric: "valid_pixel_fraction",
          value: 0.94,
          unit: "fraction",
          valid_pixel_fraction: 0.94,
          missing_days: null,
          notes: "SCL masked.",
        },
      };
      const smokeSatScene = {
        id: smokeSatSceneId,
        parcel_id: smokeParcelId,
        farm_id: smokeFarmId,
        provider: "planetary_computer",
        collection: "sentinel-2-l2a",
        stac_item_id: "S2A_MSIL2A_20261220T053000_N0511_R105_T15TVG_20261220T080000",
        acquired_at: "2026-12-20T05:30:00Z",
        processing_baseline: "05.11",
        stac_cloud_cover_pct: 5.0,
        scl_mask_version: "scl-mask-v1.0",
        scl_excluded_classes: [0, 1, 3, 8, 9, 10, 11],
        total_parcel_pixels: 400,
        valid_parcel_pixels: 376,
        valid_pixel_fraction: 0.94,
        cloud_shadow_fraction: 0.06,
        nodata_fraction: 0.0,
        min_valid_fraction_threshold: 0.5,
        status: "ready",
        epistemic_badge: "ESTIMATED",
        unavailable_reason: null,
        retrieved_at: "2026-12-20T09:00:00Z",
        is_stale_cache: false,
        summaries: [
          {
            index_code: "ndvi",
            native_resolution_m: 10,
            resampling_method: "native_10m",
            method_version: "ndvi-scl-v1.0.0",
            valid_pixel_count: 376,
            valid_pixel_fraction: 0.94,
            mean_value: 0.62,
            median_value: 0.63,
            std_value: 0.03,
            min_value: 0.52,
            max_value: 0.71,
            p10_value: 0.57,
            p25_value: 0.6,
            p75_value: 0.65,
            p90_value: 0.68,
          },
          {
            index_code: "ndmi",
            native_resolution_m: 20,
            resampling_method: "bilinear",
            method_version: "ndmi-scl-v1.0.0",
            valid_pixel_count: 376,
            valid_pixel_fraction: 0.94,
            mean_value: 0.29,
            median_value: 0.3,
            std_value: 0.03,
            min_value: 0.2,
            max_value: 0.37,
            p10_value: 0.24,
            p25_value: 0.27,
            p75_value: 0.32,
            p90_value: 0.34,
          },
        ],
      };

      await page.route(`**/api/v1/parcels/${smokeParcelId}/satellite/scenes/${smokeSatSceneId}*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              scene: smokeSatScene,
              delivery: {
                ndvi: {
                  index_code: "ndvi",
                  mode: "webp_overlay",
                  overlay_url:
                    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
                  bounds_wgs84: [-93.626, 41.586, -93.624, 41.588],
                  image_coordinates: [
                    [-93.626, 41.588],
                    [-93.624, 41.588],
                    [-93.624, 41.586],
                    [-93.626, 41.586],
                  ],
                  mime_type: "image/png",
                  native_resolution_m: 10,
                  resampling_method: "native_10m",
                  cog_download_url: null,
                  cog_byte_size: null,
                  color_ramp_version: "daylight-ramp-v1.0",
                },
              },
            },
            provenance: smokeSatProv,
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/satellite/scenes*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              items: [smokeSatScene],
              total: 1,
              limit: 30,
              offset: 0,
              latest_job_status: "succeeded",
              latest_job_error_code: null,
            },
            provenance: smokeSatProv,
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/satellite/timeseries*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              index_code: "ndvi",
              native_resolution_m: 10,
              resampling_method: "native_10m",
              method_version: "ndvi-scl-v1.0.0",
              points: [
                {
                  scene_id: smokeSatSceneId,
                  stac_item_id: smokeSatScene.stac_item_id,
                  acquired_at: "2026-12-20T05:30:00Z",
                  status: "ready",
                  epistemic_badge: "ESTIMATED",
                  valid_pixel_fraction: 0.94,
                  cloud_shadow_fraction: 0.06,
                  mean_value: 0.62,
                  median_value: 0.63,
                  p10_value: 0.57,
                  p90_value: 0.68,
                  unavailable_reason: null,
                },
              ],
            },
            provenance: smokeSatProv,
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/satellite/anomalies*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              evaluated_ready_scenes: 1,
              alerts: [],
            },
            provenance: { ...smokeSatProv, epistemic_badge: "PROVISIONAL" },
          }),
        });
      });

      const smokeVsimId = "77777777-7777-4777-8777-777777777777";
      const smokeVsimDevice = {
        id: smokeVsimId,
        farm_id: smokeFarmId,
        parcel_id: smokeParcelId,
        device_code: "VSIM-SMOKE-01",
        name: "Smoke Virtual Node",
        device_type: "virtual_node",
        longitude: -93.625,
        latitude: 41.587,
        within_parcel_boundary: true,
        is_virtual: true,
        status: "active",
        credential_prefix: null,
        last_seen_at: "2026-12-20T09:00:00Z",
        notes: null,
        created_at: "2026-12-20T04:00:00Z",
        updated_at: "2026-12-20T09:00:00Z",
      };
      await page.route(`**/api/v1/farms/${smokeFarmId}/devices*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [smokeVsimDevice],
            total: 1,
            limit: 100,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/sensors*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            parcel_id: smokeParcelId,
            farm_id: smokeFarmId,
            hours: 72,
            metric_code: null,
            devices: [smokeVsimDevice],
            observed_series: {
              data: {
                parcel_id: smokeParcelId,
                metric_code: null,
                hours: 72,
                readings: [],
              },
              provenance: {
                ...smokeWeatherProv,
                data_kind: "observed",
                epistemic_badge: "MEASURED",
                method_version: "telemetry-ingest-v1.0",
                spatial_resolution_m: null,
                resampling_method: null,
              },
            },
            simulated_series: {
              data: {
                parcel_id: smokeParcelId,
                metric_code: null,
                hours: 72,
                readings: [
                  {
                    id: "88888888-8888-4888-8888-888888888888",
                    device_id: smokeVsimId,
                    farm_id: smokeFarmId,
                    parcel_id: smokeParcelId,
                    data_kind: "simulated",
                    metric_code: "soil_moisture_pct",
                    value: 24.5,
                    unit: "%",
                    observed_at: "2026-12-20T09:00:00Z",
                    ingested_at: "2026-12-20T09:00:01Z",
                    source_tag: "virtual_simulator",
                    scenario_name: "drought",
                    quality_flag: "ok",
                  },
                ],
              },
              provenance: {
                ...smokeWeatherProv,
                data_kind: "simulated",
                epistemic_badge: "SYNTHETIC",
                method_version: "virtual-sensor-sim-v1.0",
                spatial_resolution_m: null,
                resampling_method: null,
              },
            },
          }),
        });
      });
      await page.route(`**/api/v1/parcels/${smokeParcelId}/field-events*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              parcel_id: smokeParcelId,
              items: [
                {
                  id: "99999999-9999-4999-8999-999999999999",
                  farm_id: smokeFarmId,
                  parcel_id: smokeParcelId,
                  season_id: null,
                  client_event_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                  version: 1,
                  category: "scouting",
                  severity: "moderate",
                  title: "Smoke Field Rust Check",
                  notes: "Verified at headland.",
                  tags: ["rust"],
                  longitude: -93.625,
                  latitude: 41.587,
                  within_parcel_boundary: true,
                  gps_accuracy_m: 7,
                  location_source: "gps_live",
                  observed_at: "2026-12-25T09:00:00Z",
                  synced_at: "2026-12-25T09:00:01Z",
                  created_by_user_id: smokeUserId,
                  updated_by_user_id: smokeUserId,
                  attachments: [],
                  created_at: "2026-12-25T09:00:01Z",
                  updated_at: "2026-12-25T09:00:01Z",
                },
              ],
              total: 1,
              limit: 100,
              offset: 0,
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "observed",
              epistemic_badge: "MEASURED",
              source_name: "LoamGrid Field Scouting Log",
              method_version: "field-scouting-v1.0",
              spatial_resolution_m: null,
              resampling_method: null,
            },
          }),
        });
      });
      await page.route("**/api/v1/ws/ticket", async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ ticket: "smoke-ws-ticket", expires_in_seconds: 60 }),
        });
      });
      await page.routeWebSocket("**/api/v1/ws*", (ws) => {
        ws.send(JSON.stringify({ type: "connected", user_id: smokeUserId, max_topics: 20 }));
        ws.onMessage((raw) => {
          try {
            const frame = JSON.parse(String(raw)) as { type?: string; topic?: string };
            if (frame.type === "subscribe" && frame.topic) {
              ws.send(JSON.stringify({ type: "subscribed", topic: frame.topic }));
            }
          } catch {
            // Ignore malformed test frame.
          }
        });
      });
      await page.route("https://tiles.openfreemap.org/**", async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            version: 8,
            sources: {},
            layers: [
              {
                id: "bg",
                type: "background",
                paint: { "background-color": "#F7F8F5" },
              },
            ],
          }),
        });
      });

      await page.route("https://tiles.maps.eox.at/**", async (route) => {
        await route.fulfill({ status: 204, body: "" });
      });

      await page.context().addCookies([
        {
          name: "loamgrid_session_hint",
          value: "1",
          url: new URL(page.url() === "about:blank" ? "http://localhost:3100" : page.url()).origin,
        },
      ]);

      await page.goto("/app", { waitUntil: "load" });
      await expect(page.getByRole("heading", { name: "Farm Workspaces" })).toBeVisible({
        timeout: 15_000,
      });
      await expect(
        page.getByLabel("Workspace sections").filter({ visible: true }).first(),
      ).toBeVisible();
      await assertZeroHorizontalOverflow(page, `/app @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app @ ${vp.name}`);

      await page.goto(`/app/farms/${smokeFarmId}`, { waitUntil: "load" });
      await expect(
        page.getByText("Smoke Test Cooperative").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        page.getByLabel("Workspace sections").filter({ visible: true }).first(),
      ).toBeVisible();
      if (vp.width >= 1024) {
        const mapEl = page
          .locator('[data-testid="farm-living-map-canvas"], [data-testid="map-webgl-fallback"]')
          .first();
        const box = await mapEl.boundingBox();
        expect(box).not.toBeNull();
        expect(box!.width).toBeGreaterThanOrEqual(vp.width * 0.7);
      }
      await assertZeroHorizontalOverflow(page, `/app/farms/[id] @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/farms/[id] @ ${vp.name}`);

      await page.goto(`/app/parcels/${smokeParcelId}`, { waitUntil: "load" });
      await expect(
        page.getByRole("heading", { name: "Smoke North Block" }).filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      const weatherTab = page.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first();
      await weatherTab.click();
      await expect(
        page.getByText("Hourly Spray & Workability Window").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      const sensorsTab = page.getByRole("tab", { name: "Sensors & IoT" }).filter({ visible: true }).first();
      await sensorsTab.click();
      await expect(
        page.getByTestId("virtual-simulator-banner").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        page.getByTestId("telemetry-connection-pill").filter({ visible: true }).first(),
      ).toHaveAttribute("data-connection-state", "live");
      await assertZeroHorizontalOverflow(page, `/app/parcels/[id] @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/parcels/[id] @ ${vp.name}`);

      await page.goto(`/app/parcels/${smokeParcelId}/map`, { waitUntil: "load" });
      await expect(
        page.getByRole("button", { name: "Map", exact: true }).filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        page.getByTestId("spectral-overlay-controls").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });

      const mapOverlayCollision = await page.evaluate(() => {
        const controls = document.querySelector('[data-testid="spectral-overlay-controls"]');
        const zoomIn = document.querySelector('button[aria-label="Zoom in"]');
        const mobileNav = document.querySelector('nav[aria-label="Workspace sections"]');
        if (!controls) return "missing spectral-overlay-controls";
        const rc = controls.getBoundingClientRect();
        const checks: Array<{ name: string; rect: DOMRect }> = [];
        if (zoomIn) {
          const zoomContainer = zoomIn.parentElement;
          if (zoomContainer) checks.push({ name: "zoom-controls", rect: zoomContainer.getBoundingClientRect() });
        }
        if (mobileNav) {
          const nr = mobileNav.getBoundingClientRect();
          if (nr.width > 0 && nr.height > 0) checks.push({ name: "mobile-nav", rect: nr });
        }
        for (const item of checks) {
          const overlapW = Math.min(rc.right, item.rect.right) - Math.max(rc.left, item.rect.left);
          const overlapH = Math.min(rc.bottom, item.rect.bottom) - Math.max(rc.top, item.rect.top);
          if (overlapW > 1 && overlapH > 1) {
            return `spectral-overlay-controls overlaps ${item.name} by ${Math.round(overlapW)}x${Math.round(overlapH)}px`;
          }
        }
        return null;
      });
      expect(mapOverlayCollision, `overlay collision @ ${vp.name}`).toBeNull();
      await assertZeroHorizontalOverflow(page, `/app/parcels/[id]/map @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/parcels/[id]/map @ ${vp.name}`);

      await page.goto("/app/research", { waitUntil: "load" });
      await expect(
        page.getByRole("heading", { name: "Research & Reproducible Exports" }).filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        page.getByText("Smoke Benchmark Bundle").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      const navLinks = await page
        .locator('nav[aria-label="Workspace sections"] a, nav[aria-label="Workspace sections"] button')
        .filter({ visible: true })
        .evaluateAll((els) =>
          els.map((el) => {
            const r = el.getBoundingClientRect();
            return { text: el.textContent?.trim() ?? "", left: r.left, right: r.right, top: r.top, bottom: r.bottom };
          }),
        );
      for (let i = 0; i < navLinks.length; i += 1) {
        const a = navLinks[i]!;
        expect(a.right, `nav item ${a.text} exceeds viewport`).toBeLessThanOrEqual(vp.width + 1);
        for (let j = i + 1; j < navLinks.length; j += 1) {
          const b = navLinks[j]!;
          const overlapW = Math.min(a.right, b.right) - Math.max(a.left, b.left);
          const overlapH = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          expect(
            overlapW > 1 && overlapH > 1,
            `nav overlap between ${a.text} and ${b.text} @ ${vp.name}`,
          ).toBe(false);
        }
      }
      await assertZeroHorizontalOverflow(page, `/app/research @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/research @ ${vp.name}`);

      await page.getByRole("tab", { name: "Multi-Parcel Comparisons" }).click();
      await expect(
        page.getByText("Multi-Parcel Side-by-Side Comparison").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/app/research comparisons @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/research comparisons @ ${vp.name}`);

      await page.route(`**/api/v1/farms/${smokeFarmId}/benchmark-opt-in`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            country_code: "IN",
            is_opted_in: true,
            region_code: "IN-GJ",
            share_yield: true,
            share_water_efficiency: true,
            share_nutrients: true,
            share_economics: true,
            consent_version: "benchmark-consent-v1.0",
            opted_in_by_user_id: null,
            opted_in_at: "2026-12-31T08:00:00Z",
            revoked_by_user_id: null,
            revoked_at: null,
            consent_terms: [],
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/benchmarks/cohorts`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            country_code: "IN",
            default_region_code: "IN-GJ",
            is_opted_in: true,
            share_economics: true,
            items: [
              {
                crop_slug: "winter_wheat",
                crop_label: "Winter Wheat",
                season_year: 2026,
                region_code: "IN-GJ",
                regional_cohort_available: true,
                regional_cohort_size_band: "5-9 farms",
                national_cohort_available: true,
                national_cohort_size_band: "10-24 farms",
                currency_codes: ["INR"],
              },
            ],
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/benchmarks/compare*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              farm_id: smokeFarmId,
              status: "ready",
              country_code: "IN",
              scope: "regional",
              resolved_region_code: "IN-GJ",
              crop_slug: "winter_wheat",
              season_year: 2026,
              selected_currency_code: "INR",
              available_currency_codes: ["INR"],
              is_opted_in: true,
              share_economics: true,
              metrics: [
                {
                  metric_code: "yield_t_ha",
                  metric_label: "Harvest Yield",
                  category: "yield",
                  is_monetary: false,
                  status: "ready",
                  reason: null,
                  epistemic_badge: "MEASURED",
                  data_kind: "observed",
                  unit: "t/ha",
                  currency_code: "N/A",
                  farm_value: "5.2000",
                  p25: "4.0000",
                  p50: "5.0000",
                  p75: "6.0000",
                  iqr: "2.0000",
                  cohort_size_band: "5-9 farms",
                  farm_quartile_band: "p50_to_p75",
                  calibrated_farm_fraction: 0.4,
                  national_fallback_available: false,
                  computed_at: "2026-12-31T08:00:00Z",
                },
              ],
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "observed",
              epistemic_badge: "ESTIMATED",
              method_version: "cooperative-benchmark-v1.0",
            },
          }),
        });
      });

      await page.getByRole("tab", { name: "Cooperative Benchmarks" }).click();
      await expect(
        page.getByText("Cooperative Benchmarking Consent & Anonymity").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        page.getByText("Metric Quartile Breakdown").filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      if (vp.width < 1024) {
        const mobileNavCount = await page
          .locator('nav[aria-label="Workspace sections"] a')
          .filter({ visible: true })
          .count();
        expect(mobileNavCount).toBe(5);
      }
      await assertZeroHorizontalOverflow(page, `/app/research benchmarks @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/research benchmarks @ ${vp.name}`);

      await page.goto(`/app/parcels/${smokeParcelId}/scouting`, { waitUntil: "load" });
      await expect(
        page.getByRole("heading", { name: /Smoke North Block · Field Scouting/i }).filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        page.getByTestId("offline-status-banner").filter({ visible: true }).first(),
      ).toBeVisible();
      await expect(
        page.getByText("Smoke Field Rust Check").filter({ visible: true }).first(),
      ).toBeVisible();
      await expect(
        page.getByText("±7 m · High GPS").filter({ visible: true }).first(),
      ).toBeVisible();
      const submitBtnBox = await page
        .getByRole("button", { name: "Save field note" })
        .boundingBox();
      expect(submitBtnBox).not.toBeNull();
      expect(submitBtnBox!.height).toBeGreaterThanOrEqual(48);
      await assertZeroHorizontalOverflow(page, `/app/parcels/[id]/scouting @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/parcels/[id]/scouting @ ${vp.name}`);

      await page.route(`**/api/v1/farms/${smokeFarmId}/catalog*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            items: [],
            total: 0,
            limit: 200,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/inventory-lots*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            items: [],
            total: 0,
            limit: 200,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/applications*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              farm_id: smokeFarmId,
              parcel_id: null,
              items: [],
              total: 0,
              limit: 100,
              offset: 0,
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "observed",
              epistemic_badge: "MEASURED",
              method_version: "farm-operations-v1.0",
            },
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/costs*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            items: [],
            total: 0,
            limit: 100,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/harvests*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            farm_id: smokeFarmId,
            parcel_id: null,
            items: [],
            total: 0,
            limit: 100,
            offset: 0,
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/economics*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              farm_id: smokeFarmId,
              parcel_id: null,
              season_id: null,
              season_year: null,
              total_area_ha: "10.0000",
              status: "insufficient_inputs",
              missing_inputs: ["cost_entries", "harvest_records"],
              cost_entries_count: 0,
              harvest_records_count: 0,
              total_harvested_t: null,
              weighted_yield_t_ha: null,
              currencies: [],
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "observed",
              epistemic_badge: "INSUFFICIENT_INPUTS",
              method_version: "farm-economics-v1.0",
              missing_inputs: ["cost_entries", "harvest_records"],
            },
          }),
        });
      });

      await page.goto("/app/operations", { waitUntil: "load" });
      await expect(
        page
          .getByRole("heading", { name: "Operations, Inventory & Economics" })
          .filter({ visible: true })
          .first(),
      ).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/app/operations @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/operations @ ${vp.name}`);

      await page.goto("/app/advisories", { waitUntil: "load" });
      await expect(
        page
          .getByRole("heading", { name: "Action Inbox & Advisories" })
          .filter({ visible: true })
          .first(),
      ).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/app/advisories @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/advisories @ ${vp.name}`);

      await page.goto("/app/settings/profile", { waitUntil: "load" });
      await expect(
        page.getByText("Operational Email Digests").first(),
      ).toBeVisible({ timeout: 15_000 });
      await assertZeroHorizontalOverflow(page, `/app/settings/profile @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/settings/profile @ ${vp.name}`);

      await page.route(`**/api/v1/farms/${smokeFarmId}/analytics/multi-season*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              farm_id: smokeFarmId,
              parcel_id: null,
              selected_currency_code: "INR",
              available_years: [2024, 2026],
              available_crops: [
                { crop_slug: "winter_wheat", crop_name: "Winter Wheat", crop_family: "cereal" },
              ],
              available_currencies: ["INR"],
              parcel_rollups: [
                {
                  id: "99999999-9999-4999-8999-999999999999",
                  farm_id: smokeFarmId,
                  parcel_id: smokeParcelId,
                  parcel_code: "SMK-01",
                  parcel_name: "Smoke North Block",
                  season_id: "88888888-8888-4888-8888-888888888888",
                  season_year: 2026,
                  crop_name: "Winter Wheat",
                  crop_slug: "winter_wheat",
                  crop_family: "cereal",
                  sowing_date: "2026-01-10",
                  harvest_date: "2026-04-20",
                  parcel_area_ha: "10.0000",
                  harvest_count: 1,
                  total_harvest_kg: "52000.00",
                  yield_t_ha: "5.2000",
                  phi_warning_count: 0,
                  water_balance_status: "computed",
                  water_balance_days_computed: 90,
                  total_precip_mm: "300.00",
                  effective_precip_mm: "250.00",
                  irrigation_mm: "120.00",
                  total_et0_mm: "360.00",
                  total_etc_mm: "330.00",
                  peak_deficit_mm: "40.00",
                  total_gdd: "1420.00",
                  water_use_efficiency_kg_m3: "1.4054",
                  calibration_status: "calibrated",
                  calibration_source: "lab_calibrated",
                  taw_mm_used: 165,
                  ready_scene_count: 3,
                  cloudy_scene_count: 1,
                  peak_ndvi: 0.81,
                  peak_ndvi_date: "2026-03-15",
                  mean_ndvi: 0.65,
                  integrated_ndvi: 19.4,
                  peak_ndmi: 0.36,
                  mean_ndmi: 0.28,
                  spectral_20m_disclosed: true,
                  applied_n_kg_ha: "110.00",
                  applied_p2o5_kg_ha: "40.00",
                  applied_k2o_kg_ha: "20.00",
                  application_count: 2,
                  scouting_event_count: 1,
                  economics_by_currency: [
                    {
                      currency_code: "INR",
                      direct_cost: "120000.00",
                      cost_per_ha: "12000.00",
                      gross_revenue: "420000.00",
                      revenue_per_ha: "42000.00",
                      net_margin: "300000.00",
                      margin_per_ha: "30000.00",
                      breakeven_yield_t_ha: "1.4857",
                      economics_status: "computed",
                    },
                  ],
                  is_stale: false,
                  method_version: "multi-season-analytics-v1.0",
                  computed_at: "2027-01-01T10:00:00Z",
                },
              ],
              yearly_farm_series: [
                {
                  season_year: 2024,
                  has_seasons: true,
                  season_count: 1,
                  parcel_count: 1,
                  total_area_ha: "10.0000",
                  weighted_yield_t_ha: "4.1000",
                  weighted_wue_kg_m3: "1.0500",
                  mean_irrigation_mm: "130.00",
                  mean_effective_precip_mm: "210.00",
                  mean_peak_ndvi: 0.74,
                  mean_integrated_ndvi: 15.2,
                  calibrated_parcel_count: 0,
                  uncalibrated_parcel_count: 1,
                  calibration_marker: "default_uncalibrated",
                  yoy_yield_delta: null,
                  yoy_wue_delta: null,
                  economics_by_currency: [],
                },
                {
                  season_year: 2025,
                  has_seasons: false,
                  season_count: 0,
                  parcel_count: 0,
                  total_area_ha: null,
                  weighted_yield_t_ha: null,
                  weighted_wue_kg_m3: null,
                  mean_irrigation_mm: null,
                  mean_effective_precip_mm: null,
                  mean_peak_ndvi: null,
                  mean_integrated_ndvi: null,
                  calibrated_parcel_count: 0,
                  uncalibrated_parcel_count: 0,
                  calibration_marker: "none",
                  yoy_yield_delta: null,
                  yoy_wue_delta: null,
                  economics_by_currency: [],
                },
                {
                  season_year: 2026,
                  has_seasons: true,
                  season_count: 1,
                  parcel_count: 1,
                  total_area_ha: "10.0000",
                  weighted_yield_t_ha: "5.2000",
                  weighted_wue_kg_m3: "1.4054",
                  mean_irrigation_mm: "120.00",
                  mean_effective_precip_mm: "250.00",
                  mean_peak_ndvi: 0.81,
                  mean_integrated_ndvi: 19.4,
                  calibrated_parcel_count: 1,
                  uncalibrated_parcel_count: 0,
                  calibration_marker: "calibrated",
                  yoy_yield_delta: null,
                  yoy_wue_delta: null,
                  economics_by_currency: [
                    {
                      currency_code: "INR",
                      direct_cost: "120000.00",
                      cost_per_ha: "12000.00",
                      gross_revenue: "420000.00",
                      revenue_per_ha: "42000.00",
                      net_margin: "300000.00",
                      margin_per_ha: "30000.00",
                      economics_status: "computed",
                      yoy_margin_per_ha_delta: null,
                    },
                  ],
                },
              ],
              rotation_summary: null,
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "satellite_derived",
              epistemic_badge: "ESTIMATED",
              method_version: "multi-season-analytics-v1.0",
            },
          }),
        });
      });
      await page.route(`**/api/v1/farms/${smokeFarmId}/analytics/rotation*`, async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            data: {
              farm_id: smokeFarmId,
              years: [2024, 2025, 2026],
              parcels_with_streak_count: 0,
              parcels: [
                {
                  parcel_id: smokeParcelId,
                  parcel_code: "SMK-01",
                  parcel_name: "Smoke North Block",
                  area_ha: "10.0000",
                  seasons: [
                    {
                      season_id: "77777777-7777-4777-8777-777777777777",
                      season_year: 2024,
                      crop_name: "Soybean",
                      crop_slug: "soybean",
                      crop_family: "legume",
                      yield_t_ha: "4.1000",
                      calibration_status: "default_uncalibrated",
                      taw_mm_used: 100,
                    },
                    {
                      season_id: "88888888-8888-4888-8888-888888888888",
                      season_year: 2026,
                      crop_name: "Winter Wheat",
                      crop_slug: "winter_wheat",
                      crop_family: "cereal",
                      yield_t_ha: "5.2000",
                      calibration_status: "calibrated",
                      taw_mm_used: 165,
                    },
                  ],
                  distinct_crop_count: 2,
                  distinct_family_count: 2,
                  consecutive_same_crop_count: 0,
                  streaks: [],
                  observations: [],
                },
              ],
            },
            provenance: {
              ...smokeWeatherProv,
              data_kind: "satellite_derived",
              epistemic_badge: "ESTIMATED",
              method_version: "multi-season-analytics-v1.0",
            },
          }),
        });
      });

      await page.goto("/app/analytics", { waitUntil: "load" });
      await expect(
        page.getByRole("heading", { name: "Multi-Season Analytics" }).filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(page.getByTestId("crop-rotation-matrix").filter({ visible: true }).first()).toBeVisible();
      await expect(page.getByTestId("season-rollup-table").filter({ visible: true }).first()).toBeVisible();
      if (vp.width < 1024) {
        const mobileNavCount = await page
          .locator('nav[aria-label="Workspace sections"] a')
          .filter({ visible: true })
          .count();
        expect(mobileNavCount).toBe(5);
      }
      await assertZeroHorizontalOverflow(page, `/app/analytics @ ${vp.name}`);
      await assertZeroSiblingOverlaps(page, `/app/analytics @ ${vp.name}`);

      guard.assertClean();
    });
  });
}
