// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface FormFieldControlProps {
  id: string;
  "aria-invalid"?: true;
  "aria-required"?: true;
  "aria-describedby"?: string;
}

export interface FormFieldProps {
  label: string;
  htmlFor?: string;
  required?: boolean;
  hint?: string;
  error?: string | null;
  className?: string;
  children:
    | React.ReactElement<Record<string, unknown>>
    | ((controlProps: FormFieldControlProps) => React.ReactNode);
}

export function FormField({
  label,
  htmlFor,
  required = false,
  hint,
  error,
  className,
  children,
}: FormFieldProps) {
  const generatedId = React.useId();
  const childId =
    React.isValidElement(children) && typeof children.props.id === "string"
      ? children.props.id
      : undefined;
  const controlId = htmlFor ?? childId ?? generatedId;
  const hintId = hint ? `${controlId}-hint` : undefined;
  const errorId = error ? `${controlId}-error` : undefined;

  const existingDescribedBy =
    React.isValidElement(children) &&
    typeof children.props["aria-describedby"] === "string"
      ? children.props["aria-describedby"]
      : undefined;

  const describedBy =
    [existingDescribedBy, hintId, errorId].filter(Boolean).join(" ") || undefined;

  const controlProps: FormFieldControlProps = {
    id: controlId,
    ...(error ? { "aria-invalid": true as const } : {}),
    ...(required ? { "aria-required": true as const } : {}),
    ...(describedBy ? { "aria-describedby": describedBy } : {}),
  };

  const renderedControl =
    typeof children === "function"
      ? children(controlProps)
      : React.cloneElement(children, { ...controlProps });

  return (
    <div className={cn("min-w-0 space-y-1.5", className)}>
      <label
        htmlFor={controlId}
        className="block text-sm font-medium text-[var(--lg-ink-primary)]"
      >
        <span>{label}</span>
        {required ? (
          <span
            aria-hidden="true"
            className="ml-1 text-[var(--lg-destructive)]"
          >
            *
          </span>
        ) : null}
      </label>

      {renderedControl}

      {hint ? (
        <p
          id={hintId}
          className="break-words [overflow-wrap:anywhere] text-xs text-[var(--lg-ink-muted)]"
        >
          {hint}
        </p>
      ) : null}

      {error ? (
        <p
          id={errorId}
          role="alert"
          className="break-words [overflow-wrap:anywhere] text-xs font-medium text-[var(--lg-destructive)]"
        >
          {error}
        </p>
      ) : null}
    </div>
  );
}
