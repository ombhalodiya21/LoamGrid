// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

/**
 * Validate post-login redirect targets to strictly prevent open-redirect vulnerabilities.
 * Only relative `/app` workspace routes are permitted.
 */
export function sanitizeNextPath(
  rawNext: string | null | undefined,
  fallback = "/app",
): string {
  if (!rawNext) return fallback;
  const trimmed = rawNext.trim();
  if (!trimmed.startsWith("/")) return fallback;
  if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return fallback;
  if (trimmed.includes("://") || /[\r\n\t\\]/.test(trimmed)) return fallback;

  if (trimmed === "/app" || trimmed.startsWith("/app/") || trimmed.startsWith("/app?")) {
    return trimmed;
  }

  return fallback;
}
