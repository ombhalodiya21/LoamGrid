// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useTranslations } from "next-intl";
import type { ObservedTimeRange, ProvenanceEnvelope } from "@/lib/api/provenance";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { EpistemicBadge } from "./EpistemicBadge";

export function formatObservedTimestamp(observed: string | ObservedTimeRange): string {
  if (typeof observed === "string") {
    return observed;
  }
  return `${observed.start} → ${observed.end}`;
}

export function formatRelativeAge(isoTimestamp: string): string {
  const parsed = Date.parse(isoTimestamp);
  if (Number.isNaN(parsed)) return "";
  const diffMinutes = Math.max(0, Math.round((Date.now() - parsed) / 60_000));
  if (diffMinutes < 60) return `${diffMinutes}m ago`;
  const diffHours = Math.round(diffMinutes / 60);
  if (diffHours < 48) return `${diffHours}h ago`;
  const diffDays = Math.round(diffHours / 24);
  return `${diffDays}d ago`;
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

  const retrievedAge = formatRelativeAge(provenance.retrieved_at);

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center rounded-[6px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-2 py-0.5 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--lg-pine)]"
        >
          {triggerLabel ?? t("methodButton")}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[360px] max-w-[calc(100vw-24px)] space-y-3 text-xs">
        <div className="flex items-center justify-between gap-2 border-b border-[var(--lg-border)] pb-2">
          <EpistemicBadge badge={provenance.epistemic_badge} />
          <span className="tabular-data text-[11px] text-[var(--lg-ink-muted)]">
            {provenance.data_kind}
          </span>
        </div>

        <div className="space-y-1">
          <div className="font-semibold text-[var(--lg-ink-primary)]">{t("sourceLabel")}</div>
          <div className="text-[var(--lg-ink-secondary)]">{provenance.source_name}</div>
          <div className="tabular-data break-all text-[11px] text-[var(--lg-ink-muted)]">
            {t("sourceIdentifierLabel")}: {provenance.source_identifier}
          </div>
          <div className="text-[11px] text-[var(--lg-ink-muted)]">
            {t("citationLabel")}: {provenance.source_citation}
          </div>
        </div>

        <div className="space-y-1 border-t border-[var(--lg-border)] pt-2">
          <div className="font-semibold text-[var(--lg-ink-primary)]">{t("timestampsLabel")}</div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--lg-ink-secondary)]">{t("observedAtLabel")}</span>
            <span className="tabular-data text-right text-[11px] text-[var(--lg-ink-primary)]">
              {formatObservedTimestamp(provenance.observed_at)}
            </span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--lg-ink-secondary)]">{t("retrievedAtLabel")}</span>
            <span className="tabular-data text-right text-[11px] text-[var(--lg-ink-primary)]">
              {provenance.retrieved_at}
              {retrievedAge ? ` (${retrievedAge})` : ""}
            </span>
          </div>
        </div>

        <div className="space-y-1 border-t border-[var(--lg-border)] pt-2">
          <div className="font-semibold text-[var(--lg-ink-primary)]">{t("methodLabel")}</div>
          <div className="text-[var(--lg-ink-secondary)]">{provenance.method_name}</div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--lg-ink-muted)]">Version</span>
            <span className="tabular-data text-[var(--lg-ink-primary)]">
              {provenance.method_version}
            </span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--lg-ink-muted)]">{t("resolutionLabel")}</span>
            <span className="tabular-data text-[var(--lg-ink-primary)]">
              {provenance.spatial_resolution_m !== null
                ? `${provenance.spatial_resolution_m} m`
                : t("pointOrParcel")}
            </span>
          </div>
          {provenance.resampling_method ? (
            <div className="flex justify-between gap-2">
              <span className="text-[var(--lg-ink-muted)]">{t("resamplingLabel")}</span>
              <span className="tabular-data text-[var(--lg-ink-primary)]">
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
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        <div className="space-y-1 border-t border-[var(--lg-border)] pt-2">
          <div className="font-semibold text-[var(--lg-ink-primary)]">
            {t("uncertaintyLabel")}
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[var(--lg-ink-muted)]">
              {provenance.uncertainty.metric ?? "Metric"}
            </span>
            <span className="tabular-data text-[var(--lg-ink-primary)]">
              {formattedUncertainty}
            </span>
          </div>
          {provenance.uncertainty.valid_pixel_fraction !== null ? (
            <div className="flex justify-between gap-2">
              <span className="text-[var(--lg-ink-muted)]">{t("validPixelsLabel")}</span>
              <span className="tabular-data text-[var(--lg-ink-primary)]">
                {(provenance.uncertainty.valid_pixel_fraction * 100).toFixed(1)}%
              </span>
            </div>
          ) : null}
          {provenance.uncertainty.missing_days !== null ? (
            <div className="flex justify-between gap-2">
              <span className="text-[var(--lg-ink-muted)]">{t("missingDaysLabel")}</span>
              <span className="tabular-data text-[var(--lg-ink-primary)]">
                {provenance.uncertainty.missing_days}
              </span>
            </div>
          ) : null}
          {provenance.uncertainty.notes ? (
            <p className="text-[11px] text-[var(--lg-ink-muted)]">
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
                  <li key={field}>{field}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        <p className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-2 text-[11px] leading-relaxed text-[var(--lg-ink-secondary)]">
          {provenance.advisory_boundary_note || t("fallbackBoundaryNote")}
        </p>
      </PopoverContent>
    </Popover>
  );
}
