// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import type { components } from "@/lib/api/generated";
import type { ObservedTimeRange, ProvenanceEnvelope } from "@/lib/api/provenance";
import { formatRelativeAge, formatUtcTimestamp } from "@/lib/utils";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { EpistemicBadge } from "./EpistemicBadge";

type SchemaDataKind = components["schemas"]["DataKind"];

export function formatObservedTimestamp(observed: string | ObservedTimeRange): string {
  if (typeof observed === "string") {
    return formatUtcTimestamp(observed);
  }
  return `${formatUtcTimestamp(observed.start)} → ${formatUtcTimestamp(observed.end)}`;
}

/**
 * Post-mount hook isolating relative age ("2h ago") from SSR initial render
 * to prevent React hydration mismatches across timezones.
 */
export function useRelativeAge(isoTimestamp: string): string {
  const [relativeAge, setRelativeAge] = React.useState<string>("");

  React.useEffect(() => {
    const update = () => {
      setRelativeAge(formatRelativeAge(isoTimestamp, Date.now()));
    };
    const timer = window.setTimeout(update, 0);
    const interval = window.setInterval(update, 60_000);
    return () => {
      window.clearTimeout(timer);
      window.clearInterval(interval);
    };
  }, [isoTimestamp]);

  return relativeAge;
}

export interface ProvenancePopoverProps {
  provenance: ProvenanceEnvelope;
  triggerLabel?: string;
}

export function ProvenancePopover({
  provenance,
  triggerLabel,
}: ProvenancePopoverProps) {
  const t = useTranslations("provenance");
  const uncertaintyVal = provenance.uncertainty.value;
  const formattedUncertainty =
    uncertaintyVal === null
      ? "—"
      : typeof uncertaintyVal === "number"
        ? `${uncertaintyVal}${provenance.uncertainty.unit ? ` ${provenance.uncertainty.unit}` : ""}`
        : `${uncertaintyVal.lower}–${uncertaintyVal.upper}${provenance.uncertainty.unit ? ` ${provenance.uncertainty.unit}` : ""}`;

  const dataKind: SchemaDataKind = provenance.data_kind;
  const retrievedUtc = formatUtcTimestamp(provenance.retrieved_at);
  const retrievedAge = useRelativeAge(provenance.retrieved_at);

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center rounded-[6px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-2 py-0.5 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
        >
          {triggerLabel ?? t("methodButton")}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[360px] max-w-[calc(100vw-2rem)] space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--lg-border)] pb-2">
          <EpistemicBadge badge={provenance.epistemic_badge} />
          <span className="tabular-data text-[11px] text-[var(--lg-ink-muted)]">
            {dataKind}
          </span>
        </div>

        <div className="min-w-0 space-y-1">
          <div className="font-semibold text-[var(--lg-ink-primary)]">{t("sourceLabel")}</div>
          <div className="min-w-0 break-words [overflow-wrap:anywhere] text-[var(--lg-ink-secondary)]">
            {provenance.source_name}
          </div>
          <div className="tabular-data min-w-0 break-all [overflow-wrap:anywhere] text-[11px] text-[var(--lg-ink-muted)]">
            {t("sourceIdentifierLabel")}: {provenance.source_identifier}
          </div>
          <div className="min-w-0 break-words [overflow-wrap:anywhere] text-[11px] text-[var(--lg-ink-muted)]">
            {t("citationLabel")}: {provenance.source_citation}
          </div>
        </div>

        <div className="min-w-0 space-y-1 border-t border-[var(--lg-border)] pt-2">
          <div className="font-semibold text-[var(--lg-ink-primary)]">{t("timestampsLabel")}</div>
          <div className="flex items-start justify-between gap-2">
            <span className="shrink-0 text-[var(--lg-ink-secondary)]">{t("observedAtLabel")}</span>
            <span className="tabular-data min-w-0 break-words [overflow-wrap:anywhere] text-right text-[11px] text-[var(--lg-ink-primary)]">
              {formatObservedTimestamp(provenance.observed_at)}
            </span>
          </div>
          <div className="flex items-start justify-between gap-2">
            <span className="shrink-0 text-[var(--lg-ink-secondary)]">{t("retrievedAtLabel")}</span>
            <span className="tabular-data min-w-0 break-words [overflow-wrap:anywhere] text-right text-[11px] text-[var(--lg-ink-primary)]">
              {retrievedUtc}
              {retrievedAge ? ` (${retrievedAge})` : ""}
            </span>
          </div>
        </div>

        <div className="min-w-0 space-y-1 border-t border-[var(--lg-border)] pt-2">
          <div className="font-semibold text-[var(--lg-ink-primary)]">{t("methodLabel")}</div>
          <div className="min-w-0 break-words [overflow-wrap:anywhere] text-[var(--lg-ink-secondary)]">
            {provenance.method_name}
          </div>
          <div className="flex items-start justify-between gap-2">
            <span className="shrink-0 text-[var(--lg-ink-muted)]">{t("versionLabel")}</span>
            <span className="tabular-data min-w-0 break-all [overflow-wrap:anywhere] text-right text-[var(--lg-ink-primary)]">
              {provenance.method_version}
            </span>
          </div>
          <div className="flex items-start justify-between gap-2">
            <span className="shrink-0 text-[var(--lg-ink-muted)]">{t("resolutionLabel")}</span>
            <span className="tabular-data text-right text-[var(--lg-ink-primary)]">
              {provenance.spatial_resolution_m !== null
                ? `${provenance.spatial_resolution_m} m`
                : t("pointOrParcel")}
            </span>
          </div>
          {provenance.resampling_method ? (
            <div className="flex items-start justify-between gap-2">
              <span className="shrink-0 text-[var(--lg-ink-muted)]">{t("resamplingLabel")}</span>
              <span className="tabular-data min-w-0 break-all [overflow-wrap:anywhere] text-right text-[var(--lg-ink-primary)]">
                {provenance.resampling_method}
              </span>
            </div>
          ) : null}
          {provenance.assumptions.length > 0 ? (
            <div className="pt-1">
              <div className="text-[11px] font-medium text-[var(--lg-ink-secondary)]">
                {t("assumptionsLabel")}
              </div>
              <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-[11px] text-[var(--lg-ink-muted)]">
                {provenance.assumptions.map((item) => (
                  <li key={item} className="break-words [overflow-wrap:anywhere]">
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        <div className="min-w-0 space-y-1 border-t border-[var(--lg-border)] pt-2">
          <div className="font-semibold text-[var(--lg-ink-primary)]">
            {t("uncertaintyLabel")}
          </div>
          <div className="flex items-start justify-between gap-2">
            <span className="shrink-0 text-[var(--lg-ink-muted)]">
              {provenance.uncertainty.metric ?? t("metricLabel")}
            </span>
            <span className="tabular-data min-w-0 break-words [overflow-wrap:anywhere] text-right text-[var(--lg-ink-primary)]">
              {formattedUncertainty}
            </span>
          </div>
          {provenance.uncertainty.valid_pixel_fraction !== null ? (
            <div className="flex items-start justify-between gap-2">
              <span className="shrink-0 text-[var(--lg-ink-muted)]">{t("validPixelsLabel")}</span>
              <span className="tabular-data text-right text-[var(--lg-ink-primary)]">
                {(provenance.uncertainty.valid_pixel_fraction * 100).toFixed(1)}%
              </span>
            </div>
          ) : null}
          {provenance.uncertainty.missing_days !== null ? (
            <div className="flex items-start justify-between gap-2">
              <span className="shrink-0 text-[var(--lg-ink-muted)]">{t("missingDaysLabel")}</span>
              <span className="tabular-data text-right text-[var(--lg-ink-primary)]">
                {provenance.uncertainty.missing_days}
              </span>
            </div>
          ) : null}
          {provenance.uncertainty.notes ? (
            <p className="break-words [overflow-wrap:anywhere] text-[11px] text-[var(--lg-ink-muted)]">
              {provenance.uncertainty.notes}
            </p>
          ) : null}
          {provenance.missing_inputs.length > 0 ? (
            <div className="rounded-[8px] border border-[var(--lg-badge-insufficient-border)] bg-[var(--lg-badge-insufficient-bg)] p-2">
              <div className="text-[11px] font-semibold text-[var(--lg-badge-insufficient-text)]">
                {t("missingInputsLabel")}
              </div>
              <ul className="tabular-data mt-0.5 list-disc pl-4 text-[11px] text-[var(--lg-badge-insufficient-text)]">
                {provenance.missing_inputs.map((field) => (
                  <li key={field} className="break-all [overflow-wrap:anywhere]">
                    {field}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        <p className="break-words [overflow-wrap:anywhere] rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-2 text-[11px] leading-relaxed text-[var(--lg-ink-secondary)]">
          {provenance.advisory_boundary_note || t("fallbackBoundaryNote")}
        </p>
      </PopoverContent>
    </Popover>
  );
}
