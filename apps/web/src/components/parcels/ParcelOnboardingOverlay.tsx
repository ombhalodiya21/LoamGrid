// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Pencil, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";

export interface ParcelOnboardingOverlayProps {
  onStartDraw: () => void;
  onOpenImport: () => void;
}

export function ParcelOnboardingOverlay({
  onStartDraw,
  onOpenImport,
}: ParcelOnboardingOverlayProps) {
  const t = useTranslations("onboarding");

  return (
    <div className="pointer-events-none absolute inset-x-4 bottom-20 z-(--lg-z-map-overlay) flex justify-center lg:bottom-12">
      <div className="pointer-events-auto w-full max-w-md rounded-[14px] border border-(--lg-border) bg-(--lg-overlay-surface) p-5 shadow-(--lg-overlay-shadow)">
        <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-(--lg-pine)">
          {t("eyebrow")}
        </div>
        <h2 className="mt-1 font-display text-base font-semibold tracking-[-0.01em] text-(--lg-ink-primary)">
          {t("title")}
        </h2>
        <p className="mt-1.5 text-xs leading-relaxed text-(--lg-ink-secondary)">
          {t("body")}
        </p>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button variant="primary" size="sm" onClick={onStartDraw} className="min-h-11 sm:min-h-9">
            <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            {t("primaryDrawCta")}
          </Button>
          <Button variant="secondary" size="sm" onClick={onOpenImport} className="min-h-11 sm:min-h-9">
            <Upload className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            {t("secondaryImportCta")}
          </Button>
        </div>
      </div>
    </div>
  );
}
