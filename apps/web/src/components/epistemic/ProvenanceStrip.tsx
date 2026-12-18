// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { cn } from "@/lib/utils";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { EpistemicBadge } from "./EpistemicBadge";
import { ProvenancePopover, formatObservedTimestamp } from "./ProvenancePopover";

export interface ProvenanceStripProps {
  provenance: ProvenanceEnvelope;
  className?: string;
}

function getQualityQualifier(provenance: ProvenanceEnvelope): string | null {
  if (provenance.uncertainty.valid_pixel_fraction !== null) {
    return `${(provenance.uncertainty.valid_pixel_fraction * 100).toFixed(1)}% valid px`;
  }
  if (provenance.spatial_resolution_m !== null) {
    return `${provenance.spatial_resolution_m} m`;
  }
  if (provenance.uncertainty.missing_days !== null) {
    return `${provenance.uncertainty.missing_days} missing days`;
  }
  return null;
}

export function ProvenanceStrip({ provenance, className }: ProvenanceStripProps) {
  const observedText = formatObservedTimestamp(provenance.observed_at);
  const shortObserved =
    typeof provenance.observed_at === "string"
      ? provenance.observed_at.slice(0, 10)
      : `${provenance.observed_at.start.slice(0, 10)}..${provenance.observed_at.end.slice(0, 10)}`;
  const qualifier = getQualityQualifier(provenance);

  return (
    <div
      className={cn(
        "flex items-center justify-between gap-3 border-t border-[var(--lg-border)] bg-[var(--lg-canvas)]/70 px-4 py-2 text-xs",
        className,
      )}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <EpistemicBadge badge={provenance.epistemic_badge} />
        <span className="truncate font-medium text-[var(--lg-ink-secondary)]">
          {provenance.source_name}
        </span>
        <TooltipProvider delayDuration={150}>
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="tabular-data cursor-help text-[11px] text-[var(--lg-ink-muted)] underline decoration-dotted underline-offset-2">
                {shortObserved}
              </span>
            </TooltipTrigger>
            <TooltipContent>
              <span className="tabular-data">{observedText} (UTC)</span>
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
