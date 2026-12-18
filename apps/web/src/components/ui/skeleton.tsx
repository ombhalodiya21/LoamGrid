// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { cn } from "@/lib/utils";

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "animate-pulse rounded-[8px] bg-[var(--lg-surface-muted)]",
        className,
      )}
    />
  );
}
