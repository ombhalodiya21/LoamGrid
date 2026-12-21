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
      "h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) placeholder:text-(--lg-ink-muted)",
      "transition-colors duration-150 ease-[cubic-bezier(0.2,0,0,1)]",
      "focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)",
      "aria-[invalid=true]:border-(--lg-destructive) aria-[invalid=true]:focus-visible:outline-(--lg-destructive)",
      "disabled:cursor-not-allowed disabled:bg-(--lg-surface-muted) disabled:opacity-65",
      className,
    )}
    {...props}
  />
));
Input.displayName = "Input";
