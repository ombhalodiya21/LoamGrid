// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { BookOpen, FileCheck2, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";

const METHOD_CHIPS = [
  "research-export-v1.0",
  "fao56-pm-v1.0",
  "scl-mask-v1.0",
  "soilgrids-v2-parse-v1.0",
  "telemetry-ingest-v1.0",
] as const;

export function ProvenanceManifestPreview() {
  const tr = useTranslations("research");
  const { openMethodology } = useMethodology();

  return (
    <Card className="flex flex-col justify-between">
      <CardHeader>
        <div className="flex items-start gap-2.5">
          <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] border border-(--lg-badge-measured-border) bg-(--lg-pine-soft) text-(--lg-pine)">
            <FileCheck2 className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          </span>
          <div>
            <CardTitle>{tr("manifestTitle")}</CardTitle>
            <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{tr("manifestSubtitle")}</p>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 text-xs">
        <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-(--lg-ink-secondary)">{tr("manifestSchemaLabel")}</span>
            <span className="tabular-data font-semibold text-(--lg-ink-primary)">
              {tr("manifestSchemaValue")}
            </span>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-(--lg-border) pt-2">
            <span className="text-(--lg-ink-secondary)">{tr("manifestUnitsLabel")}</span>
            <span className="tabular-data font-semibold text-(--lg-ink-primary)">
              {tr("manifestUnitsValue")}
            </span>
          </div>
        </div>

        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold tracking-[0.04em] uppercase text-(--lg-ink-secondary)">
            {tr("manifestMethodsHeading")}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {METHOD_CHIPS.map((version) => (
              <Badge key={version} variant="neutral" className="tabular-data">
                {version}
              </Badge>
            ))}
          </div>
        </div>

        <div className="space-y-2">
          <p className="text-[11px] font-semibold tracking-[0.04em] uppercase text-(--lg-ink-secondary)">
            {tr("manifestGuaranteesHeading")}
          </p>
          <ul className="space-y-1.5 text-xs leading-relaxed text-(--lg-ink-secondary)">
            <li className="flex items-start gap-2">
              <ShieldCheck
                className="mt-0.5 h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{tr("manifestGuaranteeSoil")}</span>
            </li>
            <li className="flex items-start gap-2">
              <ShieldCheck
                className="mt-0.5 h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{tr("manifestGuaranteeCloud")}</span>
            </li>
            <li className="flex items-start gap-2">
              <ShieldCheck
                className="mt-0.5 h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{tr("manifestGuaranteeCsv")}</span>
            </li>
            <li className="flex items-start gap-2">
              <ShieldCheck
                className="mt-0.5 h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{tr("manifestGuaranteeSynthetic")}</span>
            </li>
          </ul>
        </div>

        <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-surface-muted) p-3">
          <p className="text-[11px] font-semibold text-(--lg-ink-primary)">
            {tr("manifestAttributionsHeading")}
          </p>
          <p className="mt-1 text-[11px] leading-relaxed text-(--lg-ink-secondary)">
            {tr("manifestAttributionsBody")}
          </p>
        </div>
      </CardContent>

      <CardFooter className="justify-end">
        <Button variant="secondary" size="sm" onClick={() => openMethodology()}>
          <BookOpen className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          {tr("openMethodologyButton")}
        </Button>
      </CardFooter>
    </Card>
  );
}
