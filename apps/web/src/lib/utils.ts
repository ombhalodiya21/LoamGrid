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

export type UnitPreference = "metric" | "imperial";

export function convertTempC(tempC: number, units: UnitPreference = "metric"): number {
  return units === "imperial" ? (tempC * 9) / 5 + 32 : tempC;
}

export function formatTemp(
  tempC: number | null | undefined,
  units: UnitPreference = "metric",
  decimals = 1,
): string {
  if (tempC === null || tempC === undefined || Number.isNaN(tempC)) return "—";
  if (units === "imperial") {
    return `${convertTempC(tempC, "imperial").toFixed(decimals)} °F`;
  }
  return `${tempC.toFixed(decimals)} °C`;
}

export function convertDepthMm(mm: number, units: UnitPreference = "metric"): number {
  return units === "imperial" ? mm / 25.4 : mm;
}

export function formatDepthMm(
  mm: number | null | undefined,
  units: UnitPreference = "metric",
): string {
  if (mm === null || mm === undefined || Number.isNaN(mm)) return "—";
  if (units === "imperial") {
    return `${(mm / 25.4).toFixed(2)} in`;
  }
  return `${mm.toFixed(1)} mm`;
}

export function convertWindKmh(kmh: number, units: UnitPreference = "metric"): number {
  return units === "imperial" ? kmh / 1.609344 : kmh;
}

export function formatWindSpeed(
  kmh: number | null | undefined,
  units: UnitPreference = "metric",
): string {
  if (kmh === null || kmh === undefined || Number.isNaN(kmh)) return "—";
  if (units === "imperial") {
    return `${(kmh / 1.609344).toFixed(1)} mph`;
  }
  return `${kmh.toFixed(1)} km/h`;
}

export function convertGddC(gddC: number, units: UnitPreference = "metric"): number {
  return units === "imperial" ? gddC * 1.8 : gddC;
}

export function formatGdd(
  gddC: number | null | undefined,
  units: UnitPreference = "metric",
): string {
  if (gddC === null || gddC === undefined || Number.isNaN(gddC)) return "—";
  if (units === "imperial") {
    return `${Math.round(gddC * 1.8).toLocaleString("en-US")} °F-d`;
  }
  return `${Math.round(gddC).toLocaleString("en-US")} °C-d`;
}

const T_HA_PER_SHORT_TON_ACRE = 2.2417023;

export function parseDecimalNumber(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const num = typeof value === "number" ? value : Number.parseFloat(String(value));
  return Number.isFinite(num) ? num : null;
}

export function formatCurrency(
  amount: string | number | null | undefined,
  currencyCode = "USD",
): string {
  const num = parseDecimalNumber(amount);
  if (num === null) return "—";
  const code = (currencyCode || "USD").trim().toUpperCase();
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${code} ${num.toFixed(2)}`;
  }
}

export function formatYield(
  tHa: string | number | null | undefined,
  units: UnitPreference = "metric",
): string {
  const num = parseDecimalNumber(tHa);
  if (num === null) return "—";
  if (units === "imperial") {
    return `${(num / T_HA_PER_SHORT_TON_ACRE).toFixed(2)} short tons/ac`;
  }
  return `${num.toFixed(2)} t/ha`;
}
