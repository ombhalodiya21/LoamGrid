// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, type = "text", ...props }, ref) => (
  <input
    ref={ref}
    type={type}
    className={cn(
      "h-9 w-full rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3 text-sm text-[var(--lg-ink-primary)] placeholder:text-[var(--lg-ink-muted)]",
      "transition-colors duration-150 ease-[cubic-bezier(0.2,0,0,1)]",
      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--lg-pine)] focus-visible:ring-offset-1",
      "disabled:cursor-not-allowed disabled:bg-[var(--lg-surface-muted)] disabled:opacity-65",
      className,
    )}
    {...props}
  />
));
Input.displayName = "Input";
