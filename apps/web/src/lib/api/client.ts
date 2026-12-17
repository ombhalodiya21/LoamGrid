// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import createClient from "openapi-fetch";
import type { paths, components } from "./generated";
import { clientEnv } from "../env";

export type HealthResponse = components["schemas"]["HealthResponse"];
export type MethodologyResponse = components["schemas"]["MethodologyResponse"];
export type ErrorEnvelope = components["schemas"]["ErrorEnvelope"];

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;

  constructor(message: string, status: number, code = "request_failed", requestId: string | null = null) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export function createApiClient(baseUrl: string = clientEnv.NEXT_PUBLIC_API_BASE_URL) {
  return createClient<paths>({
    baseUrl: baseUrl.replace(/\/+$/, ""),
  });
}

export const apiClient = createApiClient();

export interface ColdWakeOptions {
  coldWakeDelayMs?: number;
  onColdWake?: (isWaking: boolean) => void;
}

/**
 * Execute an API call while surfacing a cold-wake indicator if the control plane
 * takes longer than `coldWakeDelayMs` (default 3,000 ms for Render free-tier wakes).
 */
export async function withColdWakeIndicator<T>(
  operation: () => Promise<T>,
  options: ColdWakeOptions = {},
): Promise<T> {
  const delayMs = options.coldWakeDelayMs ?? 3000;
  let timerTriggered = false;

  const timer = setTimeout(() => {
    timerTriggered = true;
    options.onColdWake?.(true);
  }, delayMs);

  try {
    return await operation();
  } finally {
    clearTimeout(timer);
    if (timerTriggered) {
      options.onColdWake?.(false);
    }
  }
}

export function extractErrorMessage(error: unknown, fallback: string): string {
  if (error && typeof error === "object" && "error" in error) {
    const envelope = error as Partial<ErrorEnvelope>;
    if (envelope.error?.message) {
      const reqPart = envelope.error.request_id ? ` (request_id: ${envelope.error.request_id})` : "";
      return `${envelope.error.message}${reqPart}`;
    }
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}
