// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  BookOpen,
  Database,
  HardDrive,
  Palette,
  RefreshCw,
  ServerCog,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  withColdWakeIndicator,
} from "@/lib/api/client";
import type { HealthResponse, MethodologyResponse } from "@/lib/api/provenance";
import { clientEnv } from "@/lib/env";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { ColdWakeBanner } from "@/components/epistemic/ColdWakeBanner";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface DiagnosticsState {
  status: DataPanelStatus;
  isWaking: boolean;
  health: HealthResponse | null;
  healthHttpStatus: number | null;
  methodology: MethodologyResponse | null;
  error: string | null;
  requestId: string | null;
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
      const status: DataPanelStatus =
        methodologyRes.response.status === 503 ? "provider_unavailable" : "error";
      const errObj = methodologyRes.error as { error?: { request_id?: string } };
      return {
        status,
        isWaking: false,
        health: healthPayload,
        healthHttpStatus: healthRes.response.status,
        methodology: null,
        error: extractErrorMessage(
          methodologyRes.error,
          "Unable to load methodology registry.",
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
      error: extractErrorMessage(
        err,
        `Control plane unreachable at ${clientEnv.NEXT_PUBLIC_API_BASE_URL}.`,
      ),
      requestId: null,
    };
  }
}

export function PlatformDiagnostics() {
  const t = useTranslations("diagnostics");
  const tb = useTranslations("brand");
  const { openMethodology } = useMethodology();

  const [state, setState] = useState<DiagnosticsState>({
    status: "loading",
    isWaking: false,
    health: null,
    healthHttpStatus: null,
    methodology: null,
    error: null,
    requestId: null,
  });

  const handleRefresh = useCallback(async () => {
    setState((prev) => ({ ...prev, status: "loading", error: null }));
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
    <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-[var(--lg-border)] pb-5">
        <div className="flex flex-wrap items-center gap-3">
          <LoamGridWordmark subtitle={t("subtitle")} />
          <Badge variant="neutral">{tb("phaseBadge")}</Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/design-system"
            className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3.5 text-sm font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--lg-pine)] focus-visible:ring-offset-2"
          >
            <Palette className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            {t("openDesignSystem")}
          </Link>

          <Button variant="secondary" onClick={() => openMethodology()}>
            <BookOpen className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            {t("openMethodology")}
            <kbd className="tabular-data rounded border border-[var(--lg-border)] bg-[var(--lg-surface-muted)] px-1.5 py-0.5 text-[10px] text-[var(--lg-ink-muted)]">
              M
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
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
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
                  <dt className="text-[var(--lg-ink-secondary)]">API Base URL</dt>
                  <dd className="tabular-data truncate text-xs text-[var(--lg-ink-primary)]">
                    {clientEnv.NEXT_PUBLIC_API_BASE_URL}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Version / Env</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health ? `${state.health.version} (${state.health.environment})` : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Request ID</dt>
                  <dd className="tabular-data truncate text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.request_id ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Checked (UTC)</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.timestamp_utc ?? "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("databaseCardTitle")}</CardTitle>
              </div>
              <Badge variant={state.health?.database.healthy ? "pine" : "neutral"}>
                <span className="tabular-data">
                  {state.health?.database.healthy ? "CONNECTED" : "UNAVAILABLE"}
                </span>
              </Badge>
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">PostGIS Version</dt>
                  <dd className="tabular-data truncate text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.database.postgis_version ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Alembic Revision</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.database.alembic_revision ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Queued / Running / Dead</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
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
              <div className="flex items-center gap-2">
                <HardDrive className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("storageCardTitle")}</CardTitle>
              </div>
              <Badge variant={state.health?.storage.healthy ? "pine" : "neutral"}>
                <span className="tabular-data">
                  {state.health?.storage.healthy ? "REACHABLE" : "UNAVAILABLE"}
                </span>
              </Badge>
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Bucket</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.storage.bucket ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Internal Endpoint</dt>
                  <dd className="tabular-data truncate text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.storage.internal_endpoint ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">Public Signing Endpoint</dt>
                  <dd className="tabular-data truncate text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.storage.public_endpoint ?? "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <ServerCog className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
                <CardTitle>{t("adaptersCardTitle")}</CardTitle>
              </div>
              <Badge variant="neutral">
                <span className="tabular-data">4 BINDINGS</span>
              </Badge>
            </CardHeader>
            <CardContent>
              <dl className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">StorageAdapter</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.adapters.storage ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">JobDispatcher</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.adapters.jobs ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">RasterDeliveryAdapter</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.adapters.raster ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4">
                  <dt className="text-[var(--lg-ink-secondary)]">EmailAdapter</dt>
                  <dd className="tabular-data text-xs text-[var(--lg-ink-primary)]">
                    {state.health?.adapters.email ?? "—"}
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>
        </section>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
              <CardTitle>{t("methodologySummaryTitle")}</CardTitle>
            </div>
            <div className="flex items-center gap-2">
              <EpistemicBadge badge="ESTIMATED" />
              <Badge variant="neutral">
                <span className="tabular-data">
                  {state.methodology ? `${state.methodology.formulas.length} formulas` : "—"}
                </span>
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            {state.methodology ? (
              <div className="space-y-3">
                <p className="text-sm text-[var(--lg-ink-secondary)]">
                  {state.methodology.advisory_boundary}
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {state.methodology.formulas.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => openMethodology(item.id)}
                      className="flex items-center justify-between gap-3 rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] px-3 py-2 text-left text-xs transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--lg-pine)]"
                    >
                      <span className="font-medium text-[var(--lg-ink-primary)]">{item.name}</span>
                      <span className="tabular-data shrink-0 text-[var(--lg-ink-muted)]">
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
    </main>
  );
}
