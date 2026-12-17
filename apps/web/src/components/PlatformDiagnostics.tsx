// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BookOpen,
  CheckCircle2,
  Database,
  HardDrive,
  RefreshCw,
  ServerCog,
  AlertTriangle,
} from "lucide-react";
import {
  apiClient,
  extractErrorMessage,
  type HealthResponse,
  type MethodologyResponse,
  withColdWakeIndicator,
} from "@/lib/api/client";
import { clientEnv } from "@/lib/env";

interface DiagnosticsState {
  loading: boolean;
  isWaking: boolean;
  health: HealthResponse | null;
  healthHttpStatus: number | null;
  methodology: MethodologyResponse | null;
  error: string | null;
}

function LoamGridMarkSvg() {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      width="32"
      height="32"
      role="img"
      aria-label="LoamGrid parcel mark"
      className="shrink-0"
    >
      <defs>
        <clipPath id="loamgrid-mark-clip">
          <rect x="4" y="4" width="56" height="56" rx="13" />
        </clipPath>
        <clipPath id="loamgrid-south-clip">
          <polygon points="2,23.4 62,48.4 62,62 2,62" />
        </clipPath>
      </defs>
      <g clipPath="url(#loamgrid-mark-clip)">
        <polygon points="2,2 31.2,2 40.6,23.2 31.2,32 2,19.8" fill="#155734" />
        <polygon points="34.8,2 62,2 62,17.8 43.8,22.1" fill="#1DB954" />
        <polygon points="44,25.3 62,21.2 62,44.8 34.6,33.4" fill="#0F4227" />
        <g clipPath="url(#loamgrid-south-clip)">
          <polygon points="2,23.4 62,48.4 62,62 2,62" fill="#155734" />
          <path d="M 2 31 Q 28 43 56 61" fill="none" stroke="#0F4227" strokeWidth="2.2" strokeLinecap="round" />
          <path d="M 2 40 Q 22 50 42 61" fill="none" stroke="#0F4227" strokeWidth="2.2" strokeLinecap="round" />
          <path d="M 2 49 Q 15 55 27 61" fill="none" stroke="#0F4227" strokeWidth="2.2" strokeLinecap="round" />
        </g>
      </g>
    </svg>
  );
}

async function loadDiagnosticsSnapshot(
  onColdWake: (waking: boolean) => void,
): Promise<DiagnosticsState> {
  try {
    const [healthRes, methodologyRes] = await withColdWakeIndicator(
      () =>
        Promise.all([
          apiClient.GET("/api/v1/health"),
          apiClient.GET("/api/v1/methodology"),
        ]),
      {
        coldWakeDelayMs: 3000,
        onColdWake,
      },
    );

    const healthPayload =
      healthRes.data ??
      (healthRes.error && "status" in healthRes.error
        ? (healthRes.error as HealthResponse)
        : null);

    if (!methodologyRes.data && methodologyRes.error) {
      return {
        loading: false,
        isWaking: false,
        health: healthPayload,
        healthHttpStatus: healthRes.response.status,
        methodology: null,
        error: extractErrorMessage(
          methodologyRes.error,
          "Unable to load methodology registry.",
        ),
      };
    }

    return {
      loading: false,
      isWaking: false,
      health: healthPayload,
      healthHttpStatus: healthRes.response.status,
      methodology: methodologyRes.data ?? null,
      error: null,
    };
  } catch (err) {
    return {
      loading: false,
      isWaking: false,
      health: null,
      healthHttpStatus: null,
      methodology: null,
      error: extractErrorMessage(
        err,
        `Control plane unreachable at ${clientEnv.NEXT_PUBLIC_API_BASE_URL}.`,
      ),
    };
  }
}

export function PlatformDiagnostics() {
  const [state, setState] = useState<DiagnosticsState>({
    loading: true,
    isWaking: false,
    health: null,
    healthHttpStatus: null,
    methodology: null,
    error: null,
  });

  const handleRefresh = useCallback(async () => {
    setState((prev) => ({ ...prev, loading: true, error: null }));
    const next = await loadDiagnosticsSnapshot((waking) =>
      setState((prev) => ({ ...prev, isWaking: waking })),
    );
    setState(next);
  }, []);

  useEffect(() => {
    let cancelled = false;
    void loadDiagnosticsSnapshot((waking) => {
      if (!cancelled) {
        setState((prev) => ({ ...prev, isWaking: waking }));
      }
    }).then((next) => {
      if (!cancelled) {
        setState(next);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const isHealthy = state.health?.status === "healthy" && state.healthHttpStatus === 200;

  return (
    <main className="mx-auto max-w-5xl px-6 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-[#E2E5DD] pb-5">
        <div className="flex items-center gap-3">
          <div className="rounded-[10px] border border-[#E2E5DD] bg-[#FFFFFF] p-1">
            <LoamGridMarkSvg />
          </div>
          <div>
            <div className="flex items-center gap-2.5">
              <span className="font-[family-name:var(--font-plus-jakarta)] text-xl font-semibold tracking-[-0.02em] text-[#141C16]">
                LoamGrid
              </span>
              <span className="rounded-full border border-[#E2E5DD] bg-[#F0F2EC] px-2.5 py-0.5 text-xs font-medium text-[#4A554E]">
                Phase 2 Diagnostics
              </span>
            </div>
            <p className="mt-0.5 text-sm text-[#4A554E]">
              Web to FastAPI, PostGIS, SeaweedFS object store, and worker queue verification.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={state.loading}
          className="inline-flex items-center gap-2 rounded-[8px] bg-[#155734] px-4 py-2 text-sm font-medium text-[#FFFFFF] transition-colors duration-150 hover:bg-[#0F4227] disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${state.loading ? "animate-spin" : ""}`} strokeWidth={1.75} />
          Refresh checks
        </button>
      </header>

      {state.isWaking && (
        <div className="mb-6 flex items-center gap-3 rounded-[12px] border border-[#F3D18C] bg-[#FEF6E6] px-4 py-3 text-sm text-[#8A5300]">
          <Activity className="h-4 w-4 shrink-0" strokeWidth={1.75} />
          <span>
            Control plane waking from idle sleep (~20–40s). Diagnostics will populate once the API responds.
          </span>
        </div>
      )}

      {state.error && (
        <div className="mb-6 flex items-start gap-3 rounded-[12px] border border-[#F0C4B4] bg-[#FDF2ED] px-4 py-3 text-sm text-[#9A3412]">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
          <div>
            <p className="font-medium">Connectivity check failed</p>
            <p className="tabular-mono mt-1 text-xs">{state.error}</p>
          </div>
        </div>
      )}

      <section className="mb-6 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-[12px] border border-[#E2E5DD] bg-[#FFFFFF] p-5">
          <div className="flex items-center justify-between border-b border-[#E2E5DD] pb-3">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[#155734]" strokeWidth={1.75} />
              <h2 className="font-[family-name:var(--font-plus-jakarta)] text-base font-semibold text-[#141C16]">
                Control Plane Health
              </h2>
            </div>
            {state.health ? (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                  isHealthy
                    ? "border-[#A7DFC1] bg-[#E7F6EE] text-[#14532D]"
                    : "border-[#F0C4B4] bg-[#FDF2ED] text-[#9A3412]"
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                {state.health.status.toUpperCase()}
              </span>
            ) : (
              <span className="rounded-full border border-[#E2E5DD] bg-[#F0F2EC] px-2.5 py-0.5 text-xs text-[#647068]">
                {state.loading ? "CHECKING" : "OFFLINE"}
              </span>
            )}
          </div>

          <dl className="mt-4 space-y-2.5 text-sm">
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">API Base URL</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">{clientEnv.NEXT_PUBLIC_API_BASE_URL}</dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Version / Env</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health ? `${state.health.version} (${state.health.environment})` : "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Request ID</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">{state.health?.request_id ?? "—"}</dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Checked (UTC)</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">{state.health?.timestamp_utc ?? "—"}</dd>
            </div>
          </dl>
        </div>

        <div className="rounded-[12px] border border-[#E2E5DD] bg-[#FFFFFF] p-5">
          <div className="flex items-center justify-between border-b border-[#E2E5DD] pb-3">
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-[#155734]" strokeWidth={1.75} />
              <h2 className="font-[family-name:var(--font-plus-jakarta)] text-base font-semibold text-[#141C16]">
                PostGIS &amp; Alembic
              </h2>
            </div>
            <span className="tabular-mono text-xs text-[#4A554E]">
              {state.health?.database.healthy ? "CONNECTED" : "UNAVAILABLE"}
            </span>
          </div>

          <dl className="mt-4 space-y-2.5 text-sm">
            <div className="flex items-center justify-between gap-4">
              <dt className="text-[#4A554E]">PostGIS Version</dt>
              <dd className="tabular-mono truncate text-xs text-[#141C16]">
                {state.health?.database.postgis_version ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Alembic Revision</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.database.alembic_revision ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Queued / Running / Dead</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health
                  ? `${state.health.worker_queue.queued} / ${state.health.worker_queue.running} / ${state.health.worker_queue.dead_letter}`
                  : "—"}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-[12px] border border-[#E2E5DD] bg-[#FFFFFF] p-5">
          <div className="flex items-center justify-between border-b border-[#E2E5DD] pb-3">
            <div className="flex items-center gap-2">
              <HardDrive className="h-4 w-4 text-[#155734]" strokeWidth={1.75} />
              <h2 className="font-[family-name:var(--font-plus-jakarta)] text-base font-semibold text-[#141C16]">
                Object Storage (SeaweedFS S3)
              </h2>
            </div>
            <span className="tabular-mono text-xs text-[#4A554E]">
              {state.health?.storage.healthy ? "REACHABLE" : "UNAVAILABLE"}
            </span>
          </div>

          <dl className="mt-4 space-y-2.5 text-sm">
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Bucket</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.storage.bucket ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Internal Endpoint</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.storage.internal_endpoint ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">Public Signing Endpoint</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.storage.public_endpoint ?? "—"}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-[12px] border border-[#E2E5DD] bg-[#FFFFFF] p-5">
          <div className="flex items-center justify-between border-b border-[#E2E5DD] pb-3">
            <div className="flex items-center gap-2">
              <ServerCog className="h-4 w-4 text-[#155734]" strokeWidth={1.75} />
              <h2 className="font-[family-name:var(--font-plus-jakarta)] text-base font-semibold text-[#141C16]">
                Active Infrastructure Adapters
              </h2>
            </div>
            <span className="tabular-mono text-xs text-[#4A554E]">4 BINDINGS</span>
          </div>

          <dl className="mt-4 space-y-2.5 text-sm">
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">StorageAdapter</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.adapters.storage ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">JobDispatcher</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.adapters.jobs ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">RasterDeliveryAdapter</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.adapters.raster ?? "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-[#4A554E]">EmailAdapter</dt>
              <dd className="tabular-mono text-xs text-[#141C16]">
                {state.health?.adapters.email ?? "—"}
              </dd>
            </div>
          </dl>
        </div>
      </section>

      <section className="rounded-[12px] border border-[#E2E5DD] bg-[#FFFFFF] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E5DD] pb-3">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-[#155734]" strokeWidth={1.75} />
            <h2 className="font-[family-name:var(--font-plus-jakarta)] text-base font-semibold text-[#141C16]">
              Starter Methodology Registry
            </h2>
          </div>
          <span className="tabular-mono rounded-full border border-[#E2E5DD] bg-[#F0F2EC] px-2.5 py-0.5 text-xs text-[#141C16]">
            {state.methodology ? `${state.methodology.formulas.length} formulas` : "—"}
          </span>
        </div>

        {state.methodology ? (
          <div className="mt-4">
            <p className="mb-3 text-sm text-[#4A554E]">
              {state.methodology.advisory_boundary}
            </p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {state.methodology.formulas.map((item) => (
                <div
                  key={item.id}
                  className="flex items-center justify-between rounded-[8px] border border-[#E2E5DD] bg-[#F7F8F5] px-3 py-2 text-xs"
                >
                  <span className="font-medium text-[#141C16]">{item.name}</span>
                  <span className="tabular-mono text-[#4A554E]">{item.method_version}</span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="mt-4 text-sm text-[#647068]">
            {state.loading
              ? "Loading methodology registry and dataset attributions..."
              : "Methodology registry unavailable until API responds."}
          </p>
        )}
      </section>
    </main>
  );
}
