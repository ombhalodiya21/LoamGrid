// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

/**
 * Validate post-login redirect targets to strictly prevent open-redirect vulnerabilities.
 * Only relative `/app`, `/demo`, and `/invitations/accept` routes are permitted.
 */
export function sanitizeNextPath(
  rawNext: string | null | undefined,
  fallback = "/app",
): string {
  if (!rawNext) return fallback;
  const trimmed = rawNext.trim();
  if (!trimmed.startsWith("/")) return fallback;
  if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return fallback;
  if (trimmed.includes("\\") || /[\u0000-\u001F\u007F]/.test(trimmed)) return fallback;
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed) || trimmed.includes("://")) return fallback;

  let parsed: URL;
  try {
    parsed = new URL(trimmed, "https://loamgrid.local");
  } catch {
    return fallback;
  }

  if (parsed.origin !== "https://loamgrid.local") {
    return fallback;
  }

  const pathname = parsed.pathname;
  const isAllowedRoute =
    pathname === "/app" ||
    pathname.startsWith("/app/") ||
    pathname === "/demo" ||
    pathname.startsWith("/demo/") ||
    pathname === "/invitations/accept";

  if (!isAllowedRoute) {
    return fallback;
  }

  return `${parsed.pathname}${parsed.search}${parsed.hash}`;
}
