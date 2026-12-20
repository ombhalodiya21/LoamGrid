// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

/**
 * Deterministic UTC timestamp formatting safe for SSR and client hydration
 * across all server/browser timezones.
 */
export function formatUtcTimestamp(isoTimestamp: string): string {
  const parsed = Date.parse(isoTimestamp);
  if (Number.isNaN(parsed)) {
    return isoTimestamp;
  }
  const d = new Date(parsed);
  return `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())} ${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}:${pad2(d.getUTCSeconds())} UTC`;
}

/**
 * Pure relative age formatter parameterized by `nowMs` so SSR never invokes `Date.now()`.
 */
export function formatRelativeAge(isoTimestamp: string, nowMs: number): string {
  const parsed = Date.parse(isoTimestamp);
  if (Number.isNaN(parsed)) return "";
  const diffMinutes = Math.max(0, Math.round((nowMs - parsed) / 60_000));
  if (diffMinutes < 60) return `${diffMinutes}m ago`;
  const diffHours = Math.round(diffMinutes / 60);
  if (diffHours < 48) return `${diffHours}h ago`;
  const diffDays = Math.round(diffHours / 24);
  return `${diffDays}d ago`;
}
