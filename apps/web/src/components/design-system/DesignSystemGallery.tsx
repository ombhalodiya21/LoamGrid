// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, BookOpen } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  type LoamGridChartOption,
  measuredLineSeries,
  modeledLineSeries,
  syntheticLineSeries,
} from "@/lib/charts/loamgrid-echarts-theme";
import {
  CROP_AND_FEATURE_PALETTE,
  MAP_ZOOM_THRESHOLDS,
  PARCEL_LAYER_STYLE,
  SPECTRAL_RAMPS,
} from "@/lib/map/cartography";
import { LoamGridMark } from "@/components/brand/LoamGridMark";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { ColdWakeBanner } from "@/components/epistemic/ColdWakeBanner";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ParcelListRowPreview } from "@/components/workspace/ParcelListRowPreview";

const NDMI_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "satellite_derived",
  epistemic_badge: "ESTIMATED",
  source_name: "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
  source_identifier: "S2A_MSIL2A_20261204T053211_N0511_R105_T43QCG_20261204T084112",
  source_citation:
    "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
  retrieved_at: "2026-07-14T11:04:22Z",
  observed_at: "2026-07-14T05:26:51Z",
  method_name: "Sentinel-2 L2A NDMI with SCL cloud/shadow masking",
  method_version: "ndmi-scl-v1.0.0",
  spatial_resolution_m: 20.0,
  resampling_method: "bilinear",
  uncertainty: {
    metric: "iqr",
    value: 0.118,
    unit: "index_units",
    valid_pixel_fraction: 0.9587,
    missing_days: null,
    notes:
      "B11 SWIR band has 20 m native resolution resampled bilinearly to 10 m B08 grid; resampling does not add 10 m spatial detail.",
  },
  assumptions: [
    "Excluded SCL classes: 0, 1, 3, 8, 9, 10, 11.",
    "Minimum valid_pixel_fraction threshold of 0.60 satisfied.",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "Spectral canopy moisture index is a remote-sensing indicator, not a direct soil or leaf water potential measurement. Verify anomalies in-field.",
};

const CLOUD_UNAVAILABLE_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "satellite_derived",
  epistemic_badge: "UNAVAILABLE",
  source_name: "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
  source_identifier: "S2B_MSIL2A_20260719T052649_R105_T43QDF_20260719T084811",
  source_citation:
    "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
  retrieved_at: "2026-07-19T10:15:08Z",
  observed_at: "2026-07-19T05:26:49Z",
  method_name: "Sentinel-2 L2A NDVI with SCL cloud/shadow masking",
  method_version: "ndvi-scl-v1.0.0",
  spatial_resolution_m: 10.0,
  resampling_method: null,
  uncertainty: {
    metric: null,
    value: null,
    unit: null,
    valid_pixel_fraction: 0.1189,
    missing_days: null,
    notes:
      "Scene rejected: valid_pixel_fraction (0.1189) is below required minimum threshold (0.60) due to cloud cover and shadow.",
  },
  assumptions: [
    "Scenes with valid_pixel_fraction < 0.60 are never interpolated or summarized.",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "No optical summary produced for this overpass due to cloud contamination. Inspect earlier clear acquisitions or field scouting logs.",
};

const FAO56_INSUFFICIENT_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "reanalysis",
  epistemic_badge: "INSUFFICIENT_INPUTS",
  source_name: "NASA POWER Daily Agroclimatology + Parcel Season Agronomy",
  source_identifier: "POWER_REGIONAL_20260701_20260714_LAT22.30_LON70.80",
  source_citation:
    "NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program.",
  retrieved_at: "2026-07-15T06:00:12Z",
  observed_at: {
    start: "2026-07-01T00:00:00Z",
    end: "2026-07-14T23:59:59Z",
  },
  method_name: "FAO-56 Penman-Monteith Dual/Single Crop Coefficient Water Balance",
  method_version: "fao56-wb-v1.0.0",
  spatial_resolution_m: 50000.0,
  resampling_method: "nearest_grid_cell",
  uncertainty: {
    metric: null,
    value: null,
    unit: "mm",
    valid_pixel_fraction: null,
    missing_days: 0,
    notes:
      "Reference ET0 computed from reanalysis, but crop ETc and depletion require mandatory parcel crop and soil AWC parameters.",
  },
  assumptions: [
    "Zero silent substitution rule: missing crop or soil AWC values block depletion computation rather than defaulting to zero.",
  ],
  missing_inputs: [
    "season.sowing_date",
    "crop_preset.kc_curve",
    "soil.available_water_capacity_mm_per_m",
  ],
  advisory_boundary_note:
    "Provide sowing date, crop coefficient preset, and soil available water capacity to calculate estimated root-zone depletion.",
};

const SOILGRIDS_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "global_model",
  epistemic_badge: "ESTIMATED",
  source_name: "ISRIC SoilGrids v2.0",
  source_identifier: "soilgrids_v2:soc:0-5cm:cell_22.302_70.801",
  source_citation: "SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021), CC BY 4.0.",
  retrieved_at: "2026-07-10T09:12:44Z",
  observed_at: "2021-01-01T00:00:00Z",
  method_name: "Quantile Random Forest 250 m spatial soil prediction",
  method_version: "soilgrids-v2.0",
  spatial_resolution_m: 250.0,
  resampling_method: "bilinear",
  uncertainty: {
    metric: "q05_q95_interval",
    value: { lower: 5.4, upper: 14.2 },
    unit: "g/kg",
    valid_pixel_fraction: null,
    missing_days: null,
    notes: "90% prediction interval; local management history is not captured at 250 m.",
  },
  assumptions: [
    "Static 250 m global baseline; does not reflect recent compost/tillage or current soil moisture.",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "Global modeled soil baseline for initial planning only. Not a laboratory measurement.",
};

const LAB_ASSAY_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "lab_measured",
  epistemic_badge: "MEASURED",
  source_name: "Field Soil Laboratory Assay (CSV Import)",
  source_identifier: "SRSTL-2026-04819",
  source_citation: "Farm-uploaded laboratory assay report SRSTL-2026-04819.",
  retrieved_at: "2026-07-12T14:20:05Z",
  observed_at: "2026-07-08T08:30:00Z",
  method_name: "Walkley-Black Wet Oxidation (composite 8-core sample)",
  method_version: "lab-import-v1.0.0",
  spatial_resolution_m: null,
  resampling_method: null,
  uncertainty: {
    metric: "std_dev",
    value: 0.4,
    unit: "g/kg",
    valid_pixel_fraction: null,
    missing_days: null,
    notes: "Laboratory repeatability on certificate SRSTL-2026-04819; 0-15 cm composite.",
  },
  assumptions: [
    "Stored separately from SoilGrids 250 m predictions; never averaged with global_model records.",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "Measured laboratory sample valid for the sampled composite zone and collection date.",
};

const SYNTHETIC_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "simulated",
  epistemic_badge: "SYNTHETIC",
  source_name: "LoamGrid Deterministic Virtual Telemetry Simulator",
  source_identifier: "sim-probe-04-seed42",
  source_citation: "LoamGrid Internal Telemetry Simulator (synthetic demonstration stream).",
  retrieved_at: "2026-07-15T12:00:01Z",
  observed_at: "2026-07-15T12:00:00Z",
  method_name: "Diurnal soil-moisture decay + synthetic irrigation pulse generator",
  method_version: "sim-telemetry-v1.0.0",
  spatial_resolution_m: null,
  resampling_method: null,
  uncertainty: {
    metric: "std_dev",
    value: 0.5,
    unit: "%",
    valid_pixel_fraction: null,
    missing_days: null,
    notes: "Synthetic Gaussian noise injected for UI testing.",
  },
  assumptions: [
    "Device flagged is_simulated=true; excluded from production agronomic calibration.",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "SYNTHETIC DATA FOR DEMONSTRATION AND TESTING ONLY. Do not use simulated readings for irrigation decisions.",
};

const COMPARISON_CHART_OPTION: LoamGridChartOption = {
  xAxis: {
    type: "category",
    data: ["Jul 08", "Jul 09", "Jul 10", "Jul 11", "Jul 12", "Jul 13", "Jul 14"],
    ...LOAMGRID_AXIS_THEME,
  },
  yAxis: {
    type: "value",
    name: "VWC (%)",
    nameTextStyle: {
      color: "#4A554E",
      fontFamily: '"JetBrains Mono", ui-monospace, monospace',
      fontSize: 11,
    },
    min: 15,
    max: 34,
    ...LOAMGRID_AXIS_THEME,
  },
  series: [
    modeledLineSeries({
      name: "Modeled FAO-56 Baseline (ESTIMATED)",
      data: [26.4, 25.1, 24.0, null, 22.1, 24.8, 23.9],
    }),
    measuredLineSeries({
      name: "Field Sensor / Lab Calibration (MEASURED)",
      data: [27.2, 26.0, 24.6, null, 23.0, 28.4, 27.1],
    }),
    syntheticLineSeries({
      name: "Virtual Probe Reference (SYNTHETIC)",
      data: [25.0, 24.5, 23.4, null, 21.8, 25.4, 24.6],
    }),
  ],
};

export function DesignSystemGallery() {
  const t = useTranslations("designSystem");
  const { openMethodology } = useMethodology();
  const [selectedParcel, setSelectedParcel] = useState("north-ridge");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmVariant, setConfirmVariant] = useState<"primary" | "destructive">("primary");

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--lg-border)] pb-5">
        <div className="space-y-1">
          <LoamGridWordmark subtitle={t("subtitle")} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/status"
            className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3.5 text-sm font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            {t("backToDiagnostics")}
          </Link>
          <Button variant="primary" onClick={() => openMethodology("ndmi")}>
            <BookOpen className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            {t("inspectMethodology")}
          </Button>
        </div>
      </header>

      {/* 1. Brand Lockups & Daylight Tokens */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>1. Clean-Room Brand Marks</CardTitle>
            <Badge variant="neutral">Apache-2.0 SVG</Badge>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-6">
              <div className="space-y-1.5">
                <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                  Primary Lockup (32px)
                </div>
                <LoamGridWordmark markSize={32} />
              </div>
              <div className="space-y-1.5">
                <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                  Compact Favicon (16px)
                </div>
                <div className="inline-flex items-center gap-2 rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] px-3 py-2">
                  <LoamGridMark size={16} variant="compact" />
                  <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">16x16px</span>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Daylight Surface &amp; Ink Tokens</CardTitle>
            <Badge variant="pine">Light Mode Only</Badge>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
              {[
                { name: "Canvas", hex: "#F7F8F5", text: "#141C16" },
                { name: "Surface", hex: "#FFFFFF", text: "#141C16" },
                { name: "Muted", hex: "#F0F2EC", text: "#141C16" },
                { name: "Field Pine", hex: "#155734", text: "#FFFFFF" },
                { name: "Meadow", hex: "#1DB954", text: "#141C16" },
                { name: "Ink Muted", hex: "#5F6B63", text: "#FFFFFF" },
              ].map((swatch) => (
                <div
                  key={swatch.name}
                  style={{ backgroundColor: swatch.hex, color: swatch.text }}
                  className="rounded-[8px] border border-[var(--lg-border)] px-3 py-2 text-xs"
                >
                  <div className="font-semibold">{swatch.name}</div>
                  <div className="tabular-data opacity-90">{swatch.hex}</div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </section>

      {/* 2. Button Restraint Hierarchy & Form Inputs */}
      <Card>
        <CardHeader>
          <CardTitle>2. Button Restraint Hierarchy &amp; Auth-Ready Form Primitives</CardTitle>
          <span className="text-xs text-[var(--lg-ink-muted)]">
            Max 1 solid Field Pine primary CTA per panel
          </span>
        </CardHeader>
        <CardContent className="space-y-6">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <Button variant="primary">Draw parcel</Button>
              <Button variant="secondary">Export GeoJSON</Button>
              <Button variant="ghost">Inspect pass</Button>
              <Button
                variant="destructive"
                onClick={() => {
                  setConfirmVariant("destructive");
                  setConfirmOpen(true);
                }}
              >
                Archive parcel
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setConfirmVariant("primary");
                  setConfirmOpen(true);
                }}
              >
                Confirm dialog
              </Button>
            </div>
            <ConfirmDialog
              open={confirmOpen}
              onOpenChange={setConfirmOpen}
              variant={confirmVariant}
              title={
                confirmVariant === "destructive"
                  ? "Archive parcel boundary?"
                  : "Queue Sentinel-2 sync?"
              }
              description={
                confirmVariant === "destructive"
                  ? "Archiving hides this parcel from active mapping while preserving audit records."
                  : "Fetch clear Sentinel-2 L2A passes for this parcel geometry."
              }
              confirmLabel={confirmVariant === "destructive" ? "Archive parcel" : "Start sync"}
              onConfirm={() => setConfirmOpen(false)}
            />
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <Input aria-label="Parcel search input" placeholder="Search parcel name or code..." />
              <Input
                aria-label="Soil AWC numeric input"
                defaultValue="142.5 mm/m"
                className="tabular-data"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 border-t border-[var(--lg-border)] pt-5 md:grid-cols-2">
            <div className="space-y-4">
              <FormField
                label="Farm operator email"
                required
                hint="Verification links expire in 30 minutes."
              >
                <Input type="email" defaultValue="agronomist@loamgrid.local" />
              </FormField>

              <FormField
                label="Account passphrase"
                required
                error="Passphrase must include at least 12 characters."
              >
                <PasswordInput defaultValue="shortpass" />
              </FormField>
            </div>

            <div className="space-y-2.5">
              <InlineAlert variant="error" title="Rate limit reached (HTTP 429)">
                Too many verification requests. Wait 60 seconds before requesting another email.
              </InlineAlert>
              <InlineAlert variant="warning" title="Verification link expired">
                Request a fresh sign-in link to confirm farm workspace ownership.
              </InlineAlert>
              <InlineAlert variant="success" title="Session verified">
                HttpOnly refresh cookie active for this browser profile.
              </InlineAlert>
              <InlineAlert variant="info" title="Read-only preview">
                Simulated telemetry streams remain tagged SYNTHETIC across all charts.
              </InlineAlert>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 3. All 7 Epistemic Badges & Async Job Pills */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>3. Epistemic Badges (7 States)</CardTitle>
            <span className="text-xs text-[var(--lg-ink-muted)]">Icon + border + fill</span>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <EpistemicBadge badge="ESTIMATED" />
            <EpistemicBadge badge="MEASURED" />
            <EpistemicBadge badge="SYNTHETIC" />
            <EpistemicBadge badge="PROVISIONAL" />
            <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
            <EpistemicBadge badge="UNAVAILABLE" />
            <EpistemicBadge badge="INSPECT" />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Async Job Status Pills</CardTitle>
            <span className="text-xs text-[var(--lg-ink-muted)]">Worker lifecycle</span>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-2">
            <AsyncJobPill status="queued" />
            <AsyncJobPill status="running" />
            <AsyncJobPill status="succeeded" />
            <AsyncJobPill status="failed" onRetry={() => {}} />
            <AsyncJobPill status="dead_letter" />
          </CardContent>
        </Card>
      </section>

      {/* 4. Interactive ProvenanceStrip & ProvenancePopover Cards */}
      <Card>
        <CardHeader>
          <CardTitle>4. Canonical Provenance Contracts (PROVENANCE_CONTRACT.md)</CardTitle>
          <span className="text-xs text-[var(--lg-ink-muted)]">
            Click Method on any footer to inspect Source, Timestamps, Method &amp; Uncertainty
          </span>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="min-w-0 overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
            <div className="p-4">
              <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                Sentinel-2 Canopy Water (NDMI · 20 m SWIR)
              </div>
              <div className="tabular-data mt-1 text-2xl font-semibold text-[var(--lg-ink-primary)]">
                0.284
              </div>
              <div className="tabular-data mt-1 text-xs text-[var(--lg-ink-muted)]">
                Formula: (B08 - B11) / (B08 + B11) · P10 0.172 · P90 0.368
              </div>
            </div>
            <ProvenanceStrip provenance={NDMI_PROVENANCE} />
          </div>

          <div className="min-w-0 overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
            <div className="p-4">
              <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                Cloud-Masked Sentinel-2 NDVI Overpass
              </div>
              <div className="tabular-data mt-1 text-2xl font-semibold text-[var(--lg-badge-insufficient-text)]">
                UNAVAILABLE
              </div>
              <div className="tabular-data mt-1 text-xs text-[var(--lg-ink-muted)]">
                Valid pixels 11.9% (&lt; 60.0% SCL threshold). No interpolated value.
              </div>
            </div>
            <ProvenanceStrip provenance={CLOUD_UNAVAILABLE_PROVENANCE} />
          </div>

          <div className="min-w-0 overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
            <div className="p-4">
              <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                FAO-56 Root-Zone Water Balance
              </div>
              <div className="tabular-data mt-1 text-lg font-semibold text-[var(--lg-badge-insufficient-text)]">
                ETc withheld · ET0 64.2 mm
              </div>
              <div className="mt-1 text-xs text-[var(--lg-ink-muted)]">
                Missing: sowing_date, kc_curve, soil AWC. Zero silent substitution.
              </div>
            </div>
            <ProvenanceStrip provenance={FAO56_INSUFFICIENT_PROVENANCE} />
          </div>

          <div className="min-w-0 overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
            <div className="p-4">
              <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                Virtual Telemetry Simulator (VWC 15 cm)
              </div>
              <div className="tabular-data mt-1 text-2xl font-semibold text-[var(--lg-ink-primary)]">
                24.8%
              </div>
              <div className="tabular-data mt-1 text-xs text-[var(--lg-ink-muted)]">
                is_simulated=true · Battery 3,620 mV · RSSI -78 dBm
              </div>
            </div>
            <ProvenanceStrip provenance={SYNTHETIC_PROVENANCE} />
          </div>

          <div className="min-w-0 overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
            <div className="p-4">
              <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                SoilGrids v2.0 Modeled Baseline (0–5 cm SOC)
              </div>
              <div className="tabular-data mt-1 text-2xl font-semibold text-[var(--lg-ink-primary)]">
                8.9 g/kg
              </div>
              <div className="tabular-data mt-1 text-xs text-[var(--lg-ink-muted)]">
                Q0.05–Q0.95: 5.4–14.2 g/kg · Never blended with lab assays
              </div>
            </div>
            <ProvenanceStrip provenance={SOILGRIDS_PROVENANCE} />
          </div>

          <div className="min-w-0 overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
            <div className="p-4">
              <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                Physical Lab Soil Assay (0–15 cm SOC)
              </div>
              <div className="tabular-data mt-1 text-2xl font-semibold text-[var(--lg-pine)]">
                11.6 g/kg
              </div>
              <div className="tabular-data mt-1 text-xs text-[var(--lg-ink-muted)]">
                Sample LG-P04-2026-01 · Walkley-Black ±0.4 g/kg
              </div>
            </div>
            <ProvenanceStrip provenance={LAB_ASSAY_PROVENANCE} />
          </div>
        </CardContent>
      </Card>

      {/* 5. All 5 DataPanel States + ColdWakeBanner */}
      <Card>
        <CardHeader>
          <CardTitle>5. Standardized 5-State DataPanel &amp; Cold-Wake Notice</CardTitle>
          <span className="text-xs text-[var(--lg-ink-muted)]">Zero layout shift</span>
        </CardHeader>
        <CardContent className="space-y-4">
          <ColdWakeBanner visible />
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <DataPanel status="loading" loadingSkeletonCount={2} />
            <DataPanel
              status="empty"
              emptyTitle="No soil lab assays recorded"
              emptyDescription="Add a lab test or import a lab CSV to compare against the 250 m SoilGrids baseline."
              emptyActionLabel="Add lab test"
              onEmptyAction={() => {}}
            />
            <DataPanel
              status="stale"
              staleUpdatedAt="2026-07-14T06:00:00Z"
              onRefresh={() => {}}
            >
              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-surface)] p-3 text-xs text-[var(--lg-ink-secondary)]">
                Cached forecast remains visible while refresh runs.
              </div>
            </DataPanel>
            <DataPanel status="provider_unavailable" onRetry={() => {}} />
            <div className="md:col-span-2">
              <DataPanel
                status="error"
                errorMessage="Unable to load water balance series."
                requestId="req_9a81f2"
                onRetry={() => {}}
                minHeightClassName="min-h-[110px]"
              />
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 6. Light Apache ECharts Comparison */}
      <Card>
        <CardHeader>
          <CardTitle>6. Modeled vs. Measured vs. Synthetic Time Series</CardTitle>
          <div className="flex flex-wrap gap-1.5">
            <EpistemicBadge badge="ESTIMATED" />
            <EpistemicBadge badge="MEASURED" />
            <EpistemicBadge badge="SYNTHETIC" />
          </div>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="text-xs text-[var(--lg-ink-secondary)]">
            Modeled series use dashed hollow markers; measured assays use solid filled markers;
            missing days (Jul 11) render as uninterpolated gaps.
          </p>
          <LoamGridChart
            option={COMPARISON_CHART_OPTION}
            height={280}
            ariaLabel="Soil volumetric water content comparing modeled, measured, and synthetic series with an honest gap on Jul 11"
          />
        </CardContent>
      </Card>

      {/* 7. 12-Color Living-Map Palette, Spectral Ramps & Parcel Row Preview */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>7. Living-Map Palette &amp; Spectral Ramps</CardTitle>
            <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">
              Cluster &lt;{MAP_ZOOM_THRESHOLDS.clusterMaxZoom} · Name {MAP_ZOOM_THRESHOLDS.nameOnlyMinZoom}–{MAP_ZOOM_THRESHOLDS.nameOnlyMaxZoom} · Detail &ge;{MAP_ZOOM_THRESHOLDS.detailMinZoom}
            </span>
          </CardHeader>
          <CardContent className="space-y-4">
            <Tabs defaultValue="palette">
              <TabsList>
                <TabsTrigger value="palette">12-Color Palette</TabsTrigger>
                <TabsTrigger value="ramps">Spectral Ramps (NDVI vs NDMI)</TabsTrigger>
              </TabsList>
              <TabsContent value="palette">
                <div className="grid grid-cols-1 gap-2 min-[460px]:grid-cols-2 xl:grid-cols-3">
                  {CROP_AND_FEATURE_PALETTE.map((entry) => (
                    <div
                      key={entry.key}
                      className="flex items-center gap-2 rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-2 text-xs"
                    >
                      <span
                        aria-hidden="true"
                        style={{
                          backgroundColor: entry.hex,
                          outline: `${PARCEL_LAYER_STYLE.default.innerStrokeWidth}px solid ${PARCEL_LAYER_STYLE.default.innerStrokeColor}`,
                        }}
                        className="h-5 w-5 shrink-0 rounded-[4px] border border-[rgba(20,28,22,0.3)]"
                      />
                      <div className="min-w-0">
                        <div className="font-medium leading-snug text-[var(--lg-ink-primary)]">
                          {entry.label}
                        </div>
                        <div className="tabular-data text-[11px] text-[var(--lg-ink-muted)]">
                          {entry.hex}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </TabsContent>
              <TabsContent value="ramps" className="space-y-3">
                {[SPECTRAL_RAMPS.NDVI, SPECTRAL_RAMPS.NDMI, SPECTRAL_RAMPS.NDRE].map((ramp) => (
                  <div
                    key={ramp.code}
                    className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--lg-ink-primary)]">
                        {ramp.code} — {ramp.role}
                      </span>
                      <span className="tabular-data text-[11px] text-[var(--lg-ink-muted)]">
                        {ramp.disclosure}
                      </span>
                    </div>
                    <div className="mt-2 grid grid-cols-4 gap-1 overflow-hidden rounded-[6px] border border-[var(--lg-border)]">
                      {ramp.stops.map((stopHex) => (
                        <div
                          key={stopHex}
                          style={{ backgroundColor: stopHex }}
                          className="h-4 w-full"
                          title={stopHex}
                        />
                      ))}
                    </div>
                  </div>
                ))}
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Parcel Rail Row (3-Line)</CardTitle>
            <span className="text-xs text-[var(--lg-ink-muted)]">FieldMargin density</span>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-hidden rounded-b-[12px]">
              <ParcelListRowPreview
                name="North Ridge P4"
                areaHa={14.82}
                cropName="Winter Wheat"
                growthStage="Tillering"
                previousCrop="Soybean"
                cropColorHex="#D9A441"
                selected={selectedParcel === "north-ridge"}
                onClick={() => setSelectedParcel("north-ridge")}
              />
              <ParcelListRowPreview
                name="River Bend B2"
                areaHa={9.45}
                cropName="Corn"
                growthStage="V6 Vegetative"
                previousCrop="Fallow"
                cropColorHex="#4F9D54"
                statusTone="inspect"
                selected={selectedParcel === "river-bend"}
                onClick={() => setSelectedParcel("river-bend")}
              />
              <ParcelListRowPreview
                name="East Basin A1"
                areaHa={6.10}
                cropName="Rice"
                growthStage="Panicle Init"
                previousCrop="Pulse"
                cropColorHex="#2A8C82"
                selected={selectedParcel === "east-basin"}
                onClick={() => setSelectedParcel("east-basin")}
              />
            </div>
          </CardContent>
        </Card>
      </section>
    </main>
  );
}
