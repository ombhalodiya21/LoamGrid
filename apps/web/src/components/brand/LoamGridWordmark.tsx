// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { cn } from "@/lib/utils";
import { LoamGridMark } from "./LoamGridMark";

export interface LoamGridWordmarkProps {
  markSize?: number;
  subtitle?: string;
  className?: string;
}

export function LoamGridWordmark({
  markSize = 32,
  subtitle,
  className,
}: LoamGridWordmarkProps) {
  return (
    <div className={cn("inline-flex items-center gap-3", className)}>
      <div className="shrink-0 rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-surface)] p-1">
        <LoamGridMark size={markSize} />
      </div>
      <div className="flex flex-col">
        <span className="font-[family-name:var(--font-display)] text-xl leading-none font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
          LoamGrid
        </span>
        {subtitle ? (
          <span className="mt-1 text-xs text-[var(--lg-ink-secondary)]">{subtitle}</span>
        ) : null}
      </div>
    </div>
  );
}
