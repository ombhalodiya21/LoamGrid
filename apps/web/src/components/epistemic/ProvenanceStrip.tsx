// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useTranslations } from "next-intl";
import type { components } from "@/lib/api/generated";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { cn } from "@/lib/utils";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { EpistemicBadge } from "./EpistemicBadge";
import { ProvenancePopover, formatObservedTimestamp } from "./ProvenancePopover";

type SchemaDataKind = components["schemas"]["DataKind"];

export interface ProvenanceStripProps {
  provenance: ProvenanceEnvelope;
  className?: string;
}

export function ProvenanceStrip({ provenance, className }: ProvenanceStripProps) {
  const t = useTranslations("provenance");
  const observedText = formatObservedTimestamp(provenance.observed_at);
  const shortObserved =
    typeof provenance.observed_at === "string"
      ? provenance.observed_at.slice(0, 10)
      : `${provenance.observed_at.start.slice(0, 10)}..${provenance.observed_at.end.slice(0, 10)}`;

  let qualifier: string | null = null;
  if (provenance.uncertainty.valid_pixel_fraction !== null) {
    qualifier = `${(provenance.uncertainty.valid_pixel_fraction * 100).toFixed(1)}% ${t("validPxSuffix")}`;
  } else if (provenance.spatial_resolution_m !== null) {
    qualifier = `${provenance.spatial_resolution_m} m`;
  } else if (provenance.uncertainty.missing_days !== null) {
    qualifier = `${provenance.uncertainty.missing_days} ${t("missingDaysSuffix")}`;
  }

  const dataKind: SchemaDataKind = provenance.data_kind;

  return (
    <div
      data-data-kind={dataKind}
      className={cn(
        "flex min-w-0 items-center justify-between gap-3 border-t border-[var(--lg-border)] bg-[var(--lg-canvas)]/70 px-4 py-2 text-xs",
        className,
      )}
    >
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
        <EpistemicBadge badge={provenance.epistemic_badge} />
        <span className="min-w-0 max-w-full truncate font-medium text-[var(--lg-ink-secondary)]">
          {provenance.source_name}
        </span>
        <TooltipProvider delayDuration={150}>
          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                className="tabular-data cursor-help rounded-[4px] text-[11px] text-[var(--lg-ink-muted)] underline decoration-dotted underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
              >
                {shortObserved}
              </button>
            </TooltipTrigger>
            <TooltipContent>
              <span className="tabular-data">{observedText}</span>
            </TooltipContent>
          </Tooltip>
        </TooltipProvider>
        {qualifier ? (
          <span className="tabular-data rounded-full border border-[var(--lg-border)] bg-[var(--lg-surface)] px-2 py-0.5 text-[11px] text-[var(--lg-ink-muted)]">
            {qualifier}
          </span>
        ) : null}
      </div>
      <div className="shrink-0">
        <ProvenancePopover provenance={provenance} />
      </div>
    </div>
  );
}
