// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  ChevronDown,
  Compass,
  Database,
  Layers,
  ShieldCheck,
  Sprout,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ParcelListRowPreview } from "@/components/workspace/ParcelListRowPreview";

const HERO_NDMI_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "satellite_derived",
  epistemic_badge: "ESTIMATED",
  source_name: "Copernicus Sentinel-2 L2A (STAC)",
  source_identifier: "S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112",
  source_citation:
    "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
  retrieved_at: "2026-12-18T06:15:00Z",
  observed_at: "2026-12-14T05:32:11Z",
  method_name: "Sentinel-2 L2A NDMI with SCL cloud/shadow masking",
  method_version: "ndmi-scl-v1.0.0",
  spatial_resolution_m: 20.0,
  resampling_method: "bilinear",
  uncertainty: {
    metric: "iqr",
    value: 0.189,
    unit: "index_units",
    valid_pixel_fraction: 0.92,
    missing_days: null,
    notes: "B11 SWIR band has 20 m native resolution resampled bilinearly to 10 m B08 grid.",
  },
  assumptions: [
    "Excluded SCL classes: 0, 1, 3, 8, 9, 10, 11.",
    "Valid pixel threshold 0.60 satisfied (0.92).",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "Canopy water indicator only, not a direct soil moisture measurement. Verify anomalies in-field.",
};

const HERO_LAB_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "lab_measured",
  epistemic_badge: "MEASURED",
  source_name: "Field Soil Laboratory Assay",
  source_identifier: "VV-LAB-2026-014",
  source_citation: "Demonstration soil laboratory certificate VV-LAB-2026-014.",
  retrieved_at: "2026-12-18T06:15:00Z",
  observed_at: "2026-11-24T08:30:00Z",
  method_name: "Walkley-Black Wet Oxidation (0-15 cm composite)",
  method_version: "lab-assay-v1.0.0",
  spatial_resolution_m: null,
  resampling_method: null,
  uncertainty: {
    metric: "std_dev",
    value: 0.35,
    unit: "g/kg",
    valid_pixel_fraction: null,
    missing_days: null,
    notes: "Laboratory analytical repeatability; stored separately from SoilGrids 250 m.",
  },
  assumptions: [
    "Stored strictly separate from global_model baselines.",
  ],
  missing_inputs: [],
  advisory_boundary_note:
    "Physical sample result valid for the sampled composite zone and collection date.",
};

export function LandingPage() {
  const t = useTranslations("landing");
  const tc = useTranslations("common");
  const { openMethodology } = useMethodology();

  const workflows = [
    {
      title: t("farmerTitle"),
      Icon: Sprout,
      steps: [t("farmerStep1"), t("farmerStep2"), t("farmerStep3")],
    },
    {
      title: t("agronomistTitle"),
      Icon: Layers,
      steps: [t("agronomistStep1"), t("agronomistStep2"), t("agronomistStep3")],
    },
    {
      title: t("researcherTitle"),
      Icon: Database,
      steps: [t("researcherStep1"), t("researcherStep2"), t("researcherStep3")],
    },
  ];

  const pillars = [
    {
      title: t("pillar1Title"),
      body: t("pillar1Body"),
      badge: "ESTIMATED" as const,
    },
    {
      title: t("pillar2Title"),
      body: t("pillar2Body"),
      badge: "MEASURED" as const,
    },
    {
      title: t("pillar3Title"),
      body: t("pillar3Body"),
      badge: "INSUFFICIENT_INPUTS" as const,
    },
    {
      title: t("pillar4Title"),
      body: t("pillar4Body"),
      badge: "PROVISIONAL" as const,
    },
  ];

  const faqs = [
    { q: t("faq1Q"), a: t("faq1A") },
    { q: t("faq2Q"), a: t("faq2A") },
    { q: t("faq3Q"), a: t("faq3A") },
    { q: t("faq4Q"), a: t("faq4A") },
  ];

  return (
    <div className="min-h-screen bg-[var(--lg-canvas)] text-[var(--lg-ink-primary)]">
      {/* Sticky Daylight Top Navigation */}
      <header className="sticky top-0 z-[var(--lg-z-sticky)] border-b border-[var(--lg-border)] bg-[var(--lg-overlay-surface)]">
        <div className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
          <div className="flex min-w-0 items-center gap-6">
            <Link
              href="/"
              className="rounded-[8px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
            >
              <LoamGridWordmark markSize={28} />
            </Link>

            <nav aria-label="Primary" className="hidden items-center gap-4 text-sm md:flex">
              <a
                href="#workflows"
                className="font-medium text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:text-[var(--lg-ink-primary)]"
              >
                {t("navWorkflows")}
              </a>
              <a
                href="#provenance"
                className="font-medium text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:text-[var(--lg-ink-primary)]"
              >
                {t("navProvenance")}
              </a>
              <button
                type="button"
                onClick={() => openMethodology()}
                className="inline-flex items-center gap-1.5 font-medium text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:text-[var(--lg-ink-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
              >
                <span>{t("navMethodology")}</span>
                <kbd className="tabular-data rounded border border-[var(--lg-border)] bg-[var(--lg-surface-muted)] px-1 py-0.5 text-[10px] text-[var(--lg-ink-muted)]">
                  {tc("shortcutM")}
                </kbd>
              </button>
              <Link
                href="/status"
                className="font-medium text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:text-[var(--lg-ink-primary)]"
              >
                {t("navStatus")}
              </Link>
            </nav>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/login"
              className="inline-flex h-8 items-center rounded-[8px] px-3 text-xs font-medium text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] hover:text-[var(--lg-ink-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
            >
              {t("navSignIn")}
            </Link>
            <Link
              href="/demo"
              className="inline-flex h-8 items-center rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
            >
              {t("navDemo")}
            </Link>
            <Link
              href="/signup"
              className="inline-flex h-8 items-center rounded-[8px] border border-[var(--lg-pine)] bg-[var(--lg-pine-soft)] px-3 text-xs font-semibold text-[var(--lg-pine)] transition-colors duration-150 hover:bg-[var(--lg-pine)] hover:text-[var(--lg-ink-inverse)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
            >
              {t("navCreateWorkspace")}
            </Link>
          </div>
        </div>
      </header>

      {/* Editorial Daylight Hero with Subtle Architectural Grid */}
      <section
        className="border-b border-[var(--lg-border)] bg-[#FAFBF8]"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(226, 229, 221, 0.45) 1px, transparent 1px), linear-gradient(to bottom, rgba(226, 229, 221, 0.45) 1px, transparent 1px)",
          backgroundSize: "32px 32px",
        }}
      >
        <div className="mx-auto grid max-w-6xl grid-cols-1 gap-8 px-4 py-12 sm:px-6 lg:grid-cols-12 lg:items-center lg:py-16">
          <div className="min-w-0 space-y-5 lg:col-span-6">
            <Badge variant="pine">{t("heroEyebrow")}</Badge>
            <h1 className="font-[family-name:var(--font-display)] text-3xl font-semibold leading-tight tracking-[-0.025em] text-[var(--lg-ink-primary)] sm:text-4xl">
              {t("heroHeadline")}
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-[var(--lg-ink-secondary)]">
              {t("heroSubheadline")}
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                href="/demo"
                className="inline-flex h-11 items-center gap-2 rounded-[8px] bg-[var(--lg-pine)] px-5 text-sm font-medium text-[var(--lg-ink-inverse)] transition-colors duration-150 hover:bg-[var(--lg-pine-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
              >
                <Compass className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("heroPrimaryCta")}</span>
              </Link>
              <Link
                href="/signup"
                className="inline-flex h-11 items-center gap-2 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-5 text-sm font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
              >
                <span>{t("heroSecondaryCta")}</span>
                <ArrowRight className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              </Link>
            </div>

            <p className="max-w-xl text-xs leading-relaxed text-[var(--lg-ink-muted)]">
              {t("heroBoundaryNote")}
            </p>
          </div>

          {/* Crisp Daylight Workspace Provenance Preview */}
          <div className="min-w-0 lg:col-span-6">
            <Card>
              <CardHeader>
                <div className="min-w-0">
                  <CardTitle>{t("previewTitle")}</CardTitle>
                  <p className="tabular-data mt-0.5 text-xs text-[var(--lg-ink-muted)]">
                    {t("previewSubtitle")}
                  </p>
                </div>
                <EpistemicBadge badge="ESTIMATED" />
              </CardHeader>
              <CardContent className="space-y-4 p-0">
                <div className="border-b border-[var(--lg-border)]">
                  <ParcelListRowPreview
                    name="North Block"
                    areaHa={18.4}
                    cropName="Winter Wheat"
                    growthStage="Heading (Zadoks 55)"
                    previousCrop="Soybean"
                    cropColorHex="#D9A441"
                    statusTone="inspect"
                    selected
                  />
                  <ParcelListRowPreview
                    name="South Terrace"
                    areaHa={12.1}
                    cropName="Soybean"
                    growthStage="Vegetative (V4)"
                    previousCrop="Winter Wheat"
                    cropColorHex="#789E7A"
                    statusTone="nominal"
                  />
                </div>

                <div className="space-y-3 px-5 pb-5">
                  <div className="overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
                    <div className="p-3.5">
                      <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                        {t("previewNdmiLabel")}
                      </div>
                      <div className="tabular-data mt-1 text-xl font-semibold text-[var(--lg-ink-primary)]">
                        {t("previewNdmiValue")}
                      </div>
                      <div className="mt-0.5 text-xs text-[var(--lg-ink-muted)]">
                        {t("previewNdmiMeta")}
                      </div>
                    </div>
                    <ProvenanceStrip provenance={HERO_NDMI_PROVENANCE} />
                  </div>

                  <div className="overflow-hidden rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
                    <div className="p-3.5">
                      <div className="text-xs font-medium text-[var(--lg-ink-secondary)]">
                        {t("previewLabLabel")}
                      </div>
                      <div className="tabular-data mt-1 text-xl font-semibold text-[var(--lg-pine)]">
                        {t("previewLabValue")}
                      </div>
                      <div className="mt-0.5 text-xs text-[var(--lg-ink-muted)]">
                        {t("previewLabMeta")}
                      </div>
                    </div>
                    <ProvenanceStrip provenance={HERO_LAB_PROVENANCE} />
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>

      {/* Three Persona Workflows */}
      <section id="workflows" className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <div className="max-w-2xl space-y-2">
          <h2 className="font-[family-name:var(--font-display)] text-2xl font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
            {t("workflowsHeading")}
          </h2>
          <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
            {t("workflowsSubheading")}
          </p>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-3">
          {workflows.map((wf) => {
            const Icon = wf.Icon;
            return (
              <Card key={wf.title}>
                <CardHeader>
                  <div className="flex min-w-0 items-center gap-2">
                    <Icon
                      className="h-4 w-4 shrink-0 text-[var(--lg-pine)]"
                      strokeWidth={1.75}
                      aria-hidden="true"
                    />
                    <CardTitle>{wf.title}</CardTitle>
                  </div>
                </CardHeader>
                <CardContent>
                  <ol className="space-y-2.5 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
                    {wf.steps.map((step) => (
                      <li key={step}>{step}</li>
                    ))}
                  </ol>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>

      {/* Epistemic Transparency Section */}
      <section
        id="provenance"
        className="border-y border-[var(--lg-border)] bg-[var(--lg-surface)] py-12"
      >
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-2xl space-y-2">
              <h2 className="font-[family-name:var(--font-display)] text-2xl font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
                {t("provenanceHeading")}
              </h2>
              <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
                {t("provenanceSubheading")}
              </p>
            </div>
            <Button variant="secondary" size="sm" onClick={() => openMethodology()}>
              <BookOpen className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
              {t("navMethodology")}
            </Button>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
            {pillars.map((pillar) => (
              <Card key={pillar.title} className="bg-[var(--lg-canvas)]">
                <CardHeader>
                  <div className="flex min-w-0 items-center gap-2">
                    <ShieldCheck
                      className="h-4 w-4 shrink-0 text-[var(--lg-pine)]"
                      strokeWidth={1.75}
                      aria-hidden="true"
                    />
                    <CardTitle>{pillar.title}</CardTitle>
                  </div>
                  <EpistemicBadge badge={pillar.badge} />
                </CardHeader>
                <CardContent>
                  <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
                    {pillar.body}
                  </p>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      </section>

      {/* Compact FAQ Accordion */}
      <section className="mx-auto max-w-4xl px-4 py-12 sm:px-6">
        <h2 className="font-[family-name:var(--font-display)] text-2xl font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
          {t("faqHeading")}
        </h2>
        <div className="mt-5 divide-y divide-[var(--lg-border)] rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
          {faqs.map((item) => (
            <details key={item.q} className="group px-5 py-4">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-sm font-semibold text-[var(--lg-ink-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]">
                <span>{item.q}</span>
                <ChevronDown
                  className="h-4 w-4 shrink-0 text-[var(--lg-ink-muted)] transition-transform duration-150 group-open:rotate-180"
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
              </summary>
              <p className="mt-2.5 text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
                {item.a}
              </p>
            </details>
          ))}
        </div>
      </section>

      {/* Light Warm-Stone Footer */}
      <footer className="border-t border-[var(--lg-border)] bg-[#EFF2EB] py-10">
        <div className="mx-auto grid max-w-6xl grid-cols-1 gap-8 px-4 sm:px-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-4">
            <LoamGridWordmark markSize={28} />
            <p className="text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
              {t("footerTagline")}
            </p>
          </div>

          <div className="space-y-2 lg:col-span-5">
            <div className="text-xs font-semibold uppercase tracking-[0.04em] text-[var(--lg-ink-primary)]">
              {t("footerAttributionsHeading")}
            </div>
            <ul className="space-y-1 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
              <li>Copernicus Sentinel-2 L2A: Contains modified Copernicus Sentinel data [2026].</li>
              <li>Open-Meteo (CC BY 4.0): Weather data by Open-Meteo.com (non-commercial free API).</li>
              <li>NASA POWER: NASA Langley Research Center (LaRC) POWER Project.</li>
              <li>ISRIC SoilGrids v2.0 (CC BY 4.0): 250 m modeled predictions (Poggio et al. 2021).</li>
              <li>OpenStreetMap (ODbL v1.0): &copy; OpenStreetMap contributors.</li>
            </ul>
          </div>

          <div className="space-y-2 lg:col-span-3">
            <div className="text-xs font-semibold uppercase tracking-[0.04em] text-[var(--lg-ink-primary)]">
              {t("footerLinksHeading")}
            </div>
            <ul className="space-y-1.5 text-xs">
              <li>
                <Link
                  href="/demo"
                  className="font-medium text-[var(--lg-pine)] hover:underline"
                >
                  {t("footerDemo")}
                </Link>
              </li>
              <li>
                <Link
                  href="/status"
                  className="font-medium text-[var(--lg-ink-secondary)] hover:text-[var(--lg-ink-primary)] hover:underline"
                >
                  {t("footerStatus")}
                </Link>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => openMethodology()}
                  className="font-medium text-[var(--lg-ink-secondary)] hover:text-[var(--lg-ink-primary)] hover:underline"
                >
                  {t("footerMethodology")}
                </button>
              </li>
              <li>
                <a
                  href="https://github.com/ombhalodiya21/LoamGrid"
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium text-[var(--lg-ink-secondary)] hover:text-[var(--lg-ink-primary)] hover:underline"
                >
                  {t("footerGithub")}
                </a>
              </li>
            </ul>
          </div>
        </div>
      </footer>
    </div>
  );
}
