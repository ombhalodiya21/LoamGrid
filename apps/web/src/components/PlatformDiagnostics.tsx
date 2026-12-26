// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  Activity,
  BookOpen,
  Database,
  HardDrive,
  Palette,
  RefreshCw,
  ServerCog,
  ShieldCheck,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  withColdWakeIndicator,
  type ProviderStatusListResponse,
} from "@/lib/api/client";
import { useOptionalAuth } from "@/lib/auth/auth-context";
import type { components } from "@/lib/api/generated";
import { clientEnv } from "@/lib/env";
import { formatUtcTimestamp } from "@/lib/utils";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { ColdWakeBanner } from "@/components/epistemic/ColdWakeBanner";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";

type HealthResponse = components["schemas"]["HealthResponse"];
type MethodologyResponse = components["schemas"]["MethodologyResponse"];
type ErrorEnvelope = components["schemas"]["ErrorEnvelope"];

interface DiagnosticsState {
  status: DataPanelStatus;
  isWaking: boolean;
  health: HealthResponse | null;
  healthHttpStatus: number | null;
  methodology: MethodologyResponse | null;
  providerStatus: ProviderStatusListResponse | null;
  providerAuthRequired: boolean;
  error: string | null;
  requestId: string | null;
}

interface DiagnosticsFallbacks {
  methodologyErrorFallback: string;
  controlPlaneUnreachableFallback: string;
}

async function loadDiagnosticsSnapshot(
  onColdWake: (waking: boolean) => void,
  signal: AbortSignal,
  fallbacks: DiagnosticsFallbacks,
  includeProviders: boolean,
): Promise<DiagnosticsState> {
  try {
    const [healthRes, methodologyRes, providersRes] = await withColdWakeIndicator(
      () =>
        Promise.all([
          apiClient.GET("/api/v1/health", { signal }),
          apiClient.GET("/api/v1/methodology", { signal }),
          includeProviders
            ? apiClient.GET("/api/v1/providers/status", { signal })
            : Promise.resolve(null),
        ]),
      {
        coldWakeDelayMs: 3000,
        onColdWake,
        signal,
      },
    );

    const healthPayload =
      healthRes.data ??
      (healthRes.error && "status" in healthRes.error
        ? (healthRes.error as HealthResponse)
        : null);

    if (!methodologyRes.data && methodologyRes.error) {
      const status: DataPanelStatus =
        methodologyRes.response.status === 503 ? "provider_unavailable" : "error";
      const errObj = methodologyRes.error as Partial<ErrorEnvelope>;
      return {
        status,
        isWaking: false,
        health: healthPayload,
        healthHttpStatus: healthRes.response.status,
        methodology: null,
        providerStatus: providersRes?.data ?? null,
        providerAuthRequired:
          !includeProviders || providersRes?.response.status === 401,
        error: extractErrorMessage(
          methodologyRes.error,
          fallbacks.methodologyErrorFallback,
        ),
        requestId: errObj?.error?.request_id ?? healthPayload?.request_id ?? null,
      };
    }

    return {
      status: "ready",
      isWaking: false,
      health: healthPayload,
      healthHttpStatus: healthRes.response.status,
      methodology: methodologyRes.data ?? null,
      providerStatus: providersRes?.data ?? null,
      providerAuthRequired:
        !includeProviders || providersRes?.response.status === 401,
      error: null,
      requestId: healthPayload?.request_id ?? methodologyRes.data?.request_id ?? null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      isWaking: false,
      health: null,
      healthHttpStatus: null,
      methodology: null,
      providerStatus: null,
      providerAuthRequired: !includeProviders,
      error: extractErrorMessage(err, fallbacks.controlPlaneUnreachableFallback),
      requestId: null,
    };
  }
}

export function PlatformDiagnostics() {
  const t = useTranslations("diagnostics");
  const tp = useTranslations("providers");
  const tb = useTranslations("brand");
  const tc = useTranslations("common");
  const { openMethodology } = useMethodology();
  const auth = useOptionalAuth();
  const authStatus = auth?.status ?? "unauthenticated";
  const isAuthenticated = authStatus === "authenticated" && Boolean(auth?.accessToken);

  const [state, setState] = useState<DiagnosticsState>({
    status: "loading",
    isWaking: false,
    health: null,
    healthHttpStatus: null,
    methodology: null,
    providerStatus: null,
    providerAuthRequired: false,
    error: null,
    requestId: null,
  });

  const abortControllerRef = useRef<AbortController | null>(null);
  const fallbacks = useMemo<DiagnosticsFallbacks>(
    () => ({
      methodologyErrorFallback: t("methodologyErrorFallback"),
      controlPlaneUnreachableFallback: t("controlPlaneUnreachableFallback", {
        baseUrl: clientEnv.NEXT_PUBLIC_API_BASE_URL,
      }),
    }),
    [t],
  );

  const handleRefresh = useCallback(() => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    setState((prev) => ({ ...prev, status: "loading", isWaking: false, error: null }));

    void loadDiagnosticsSnapshot(
      (waking) => {
        if (!controller.signal.aborted) {
          setState((prev) => ({ ...prev, isWaking: waking }));
        }
      },
      controller.signal,
      fallbacks,
      isAuthenticated,
    ).then((next) => {
      if (!controller.signal.aborted) {
        setState(next);
      }
    });
  }, [fallbacks, isAuthenticated]);

  useEffect(() => {
    if (authStatus === "loading") {
      return;
    }

    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    void loadDiagnosticsSnapshot(
      (waking) => {
        if (!controller.signal.aborted) {
          setState((prev) => ({ ...prev, isWaking: waking }));
        }
      },
      controller.signal,
      fallbacks,
      isAuthenticated,
    ).then((next) => {
      if (!controller.signal.aborted) {
        setState(next);
      }
    });

    return () => {
      controller.abort();
    };
  }, [fallbacks, authStatus, isAuthenticated]);

  const isHealthy = state.health?.status === "healthy" && state.healthHttpStatus === 200;

  return (
    <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-(--lg-border) pb-5">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <LoamGridWordmark subtitle={t("subtitle")} />
          <Badge variant="neutral">{tb("phaseBadge")}</Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/"
            className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3.5 text-sm font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            {t("backToOverview")}
          </Link>

          <Link
            href="/design-system"
            className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3.5 text-sm font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            <Palette className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            {t("openDesignSystem")}
          </Link>

          <Button variant="secondary" onClick={() => openMethodology()}>
            <BookOpen className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            {t("openMethodology")}
            <kbd className="tabular-data rounded border border-(--lg-border) bg-(--lg-surface-muted) px-1.5 py-0.5 text-[10px] text-(--lg-ink-muted)">
              {tc("shortcutM")}
            </kbd>
          </Button>

          <Button
            variant="primary"
            onClick={handleRefresh}
            disabled={state.status === "loading"}
          >
            <RefreshCw
              className={`h-4 w-4 ${state.status === "loading" ? "animate-spin" : ""}`}
              strokeWidth={1.75}
              aria-hidden="true"
            />
            {t("refreshChecks")}
          </Button>
        </div>
      </header>

      <ColdWakeBanner visible={state.isWaking} className="mb-6" />

      <DataPanel
        status={state.status}
        errorMessage={state.error}
        requestId={state.requestId}
        onRetry={handleRefresh}
        loadingSkeletonCount={4}
      >
        <section className="mb-6 grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card>
            <CardHeader>
              <div className="flex min-w-0 items-center gap-2">
                <Activity className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("healthCardTitle")}</CardTitle>
              </div>
              {state.health ? (
                <AsyncJobPill
                  status={isHealthy ? "succeeded" : "failed"}
                  label={state.health.status.toUpperCase()}
                />
              ) : null}
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("apiBaseUrlLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {clientEnv.NEXT_PUBLIC_API_BASE_URL}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("versionEnvLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health ? `${state.health.version} (${state.health.environment})` : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("requestIdLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.request_id ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("checkedUtcLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.timestamp_utc
                      ? formatUtcTimestamp(state.health.timestamp_utc)
                      : "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex min-w-0 items-center gap-2">
                <Database className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("databaseCardTitle")}</CardTitle>
              </div>
              <Badge variant={state.health?.database.healthy ? "pine" : "neutral"}>
                <span className="tabular-data">
                  {state.health?.database.healthy
                    ? t("statusConnected")
                    : t("statusUnavailable")}
                </span>
              </Badge>
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("postgisVersionLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.database.postgis_version ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("alembicRevisionLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.database.alembic_revision ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("queueStatsLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health
                      ? `${state.health.worker_queue.queued} / ${state.health.worker_queue.running} / ${state.health.worker_queue.dead_letter}`
                      : "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex min-w-0 items-center gap-2">
                <HardDrive className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("storageCardTitle")}</CardTitle>
              </div>
              <Badge variant={state.health?.storage.healthy ? "pine" : "neutral"}>
                <span className="tabular-data">
                  {state.health?.storage.healthy
                    ? t("statusReachable")
                    : t("statusUnavailable")}
                </span>
              </Badge>
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("bucketLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.storage.bucket ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("internalEndpointLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.storage.internal_endpoint ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("publicEndpointLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.storage.public_endpoint ?? "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex min-w-0 items-center gap-2">
                <ServerCog className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("adaptersCardTitle")}</CardTitle>
              </div>
              <Badge variant="neutral">
                <span className="tabular-data">{t("bindingsCount")}</span>
              </Badge>
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("storageAdapterLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.adapters.storage ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("jobDispatcherLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.adapters.jobs ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("rasterAdapterLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.adapters.raster ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="shrink-0 text-(--lg-ink-secondary)">{t("emailAdapterLabel")}</dt>
                  <dd className="tabular-data min-w-0 truncate text-xs text-(--lg-ink-primary)">
                    {state.health?.adapters.email ?? "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>
        </section>

        <Card className="mb-6">
          <CardHeader>
            <div className="flex min-w-0 items-center gap-2">
              <ShieldCheck className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <CardTitle>{tp("statusCardTitle")}</CardTitle>
            </div>
            {state.providerStatus ? (
              <Badge variant={state.providerStatus.open_count > 0 ? "neutral" : "pine"}>
                <span className="tabular-data">
                  {state.providerStatus.open_count > 0
                    ? `${state.providerStatus.open_count} OPEN`
                    : tp("stateClosed")}
                </span>
              </Badge>
            ) : null}
          </CardHeader>
          <CardContent>
            <p className="mb-3 text-xs text-(--lg-ink-secondary)">
              {tp("statusCardSubtitle")}
            </p>
            {state.providerAuthRequired ? (
              <InlineAlert variant="info" title={tp("signInRequiredTitle")}>
                {tp("signInRequiredBody")}
              </InlineAlert>
            ) : state.providerStatus ? (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {state.providerStatus.items.map((item) => {
                  const providerTitle =
                    item.provider === "open_meteo" ||
                    item.provider === "nasa_power" ||
                    item.provider === "soilgrids" ||
                    item.provider === "planetary_computer"
                      ? tp(`names.${item.provider}`)
                      : item.provider;
                  const stateLabel =
                    item.state === "closed"
                      ? tp("stateClosed")
                      : item.state === "half_open"
                        ? tp("stateHalfOpen")
                        : tp("stateOpen");

                  return (
                    <div
                      key={item.provider}
                      className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-(--lg-ink-primary)">
                          {providerTitle}
                        </span>
                        <Badge variant={item.state === "closed" ? "pine" : "neutral"}>
                          {stateLabel}
                        </Badge>
                      </div>
                      <dl className="mt-2 space-y-1 text-[11px] text-(--lg-ink-secondary)">
                        <div className="flex items-center justify-between gap-2">
                          <dt>{tp("failuresLabel")}</dt>
                          <dd className="tabular-data font-medium text-(--lg-ink-primary)">
                            {item.consecutive_failures} / {item.failure_threshold}
                          </dd>
                        </div>
                        {item.cooldown_until ? (
                          <div className="flex items-center justify-between gap-2">
                            <dt>{tp("cooldownUntilLabel")}</dt>
                            <dd className="tabular-data text-(--lg-ink-primary)">
                              {formatUtcTimestamp(item.cooldown_until)}
                            </dd>
                          </div>
                        ) : null}
                        {item.last_success_at ? (
                          <div className="flex items-center justify-between gap-2">
                            <dt>{tp("lastSuccessLabel")}</dt>
                            <dd className="tabular-data text-(--lg-ink-primary)">
                              {formatUtcTimestamp(item.last_success_at)}
                            </dd>
                          </div>
                        ) : null}
                        {item.last_error_code ? (
                          <div className="flex items-center justify-between gap-2">
                            <dt>{tp("lastErrorLabel")}</dt>
                            <dd className="tabular-data text-(--lg-ink-primary)">
                              {item.last_error_code}
                            </dd>
                          </div>
                        ) : null}
                      </dl>
                    </div>
                  );
                })}
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex min-w-0 items-center gap-2">
              <BookOpen className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <CardTitle>{t("methodologySummaryTitle")}</CardTitle>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <EpistemicBadge badge="ESTIMATED" />
              <Badge variant="neutral">
                <span className="tabular-data">
                  {state.methodology
                    ? t("formulasCount", { count: state.methodology.formulas.length })
                    : "—"}
                </span>
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            {state.methodology ? (
              <div className="space-y-3">
                <p className="text-sm text-(--lg-ink-secondary)">
                  {state.methodology.advisory_boundary}
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {state.methodology.formulas.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => openMethodology(item.id)}
                      className="flex min-w-0 items-center justify-between gap-3 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-left text-xs transition-colors duration-150 hover:bg-(--lg-surface-muted) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
                    >
                      <span className="min-w-0 truncate font-medium text-(--lg-ink-primary)">
                        {item.name}
                      </span>
                      <span className="tabular-data shrink-0 text-(--lg-ink-muted)">
                        {item.method_version}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </DataPanel>

      <footer className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-(--lg-border) pt-5 text-xs text-(--lg-ink-secondary)">
        <span>LoamGrid Daylight Diagnostics &amp; Provenance</span>
        <nav aria-label="Footer navigation" className="flex flex-wrap items-center gap-4">
          <Link href="/" className="font-medium hover:text-(--lg-ink-primary) hover:underline">
            {t("backToOverview")}
          </Link>
          <Link href="/demo" className="font-medium hover:text-(--lg-ink-primary) hover:underline">
            Public Demo
          </Link>
          <Link
            href="/methodology"
            className="font-medium text-(--lg-pine) hover:underline"
          >
            {t("openMethodology")}
          </Link>
        </nav>
      </footer>
    </main>
  );
}
