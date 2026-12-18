// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  [
    "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[8px] text-sm font-medium",
    "transition-colors duration-150 ease-[cubic-bezier(0.2,0,0,1)]",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--lg-pine)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--lg-surface)]",
    "disabled:pointer-events-none disabled:opacity-55",
  ].join(" "),
  {
    variants: {
      variant: {
        primary:
          "bg-[var(--lg-pine)] text-[var(--lg-ink-inverse)] hover:bg-[var(--lg-pine-hover)]",
        secondary:
          "border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] text-[var(--lg-ink-primary)] hover:bg-[var(--lg-surface-muted)]",
        ghost:
          "bg-transparent text-[var(--lg-ink-secondary)] hover:bg-[var(--lg-surface-muted)] hover:text-[var(--lg-ink-primary)]",
        destructive:
          "bg-[var(--lg-destructive)] text-[var(--lg-ink-inverse)] hover:bg-[var(--lg-destructive-hover)]",
      },
      size: {
        sm: "h-8 px-3 text-xs",
        md: "h-9 px-4 text-sm",
        lg: "h-11 px-5 text-sm",
        icon: "h-9 w-9 p-0",
      },
    },
    defaultVariants: {
      variant: "secondary",
      size: "md",
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  ),
);
Button.displayName = "Button";

export { buttonVariants };
