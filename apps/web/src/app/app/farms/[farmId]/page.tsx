// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Globe2, Map, MapPin, ShieldCheck, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type FarmQuotaStatusResponse,
  type FarmSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { useFarms } from "@/lib/workspace/farm-context";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { QuotaUsageCard } from "@/components/workspace/QuotaUsageCard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";

interface FarmDetailSnapshot {
  status: DataPanelStatus;
  accessDenied: boolean;
  farm: FarmSummary | null;
  quotas: FarmQuotaStatusResponse | null;
  errorMsg: string | null;
  requestId: string | null;
}

async function fetchFarmDetailSnapshot(
  farmId: string,
  loadErrorFallback: string,
): Promise<FarmDetailSnapshot> {
  if (!farmId) {
    return {
      status: "ready",
      accessDenied: true,
      farm: null,
      quotas: null,
      errorMsg: null,
      requestId: null,
    };
  }

  try {
    const [farmRes, quotaRes] = await Promise.all([
      apiClient.GET("/api/v1/farms/{farm_id}", {
        params: { path: { farm_id: farmId } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/quotas", {
        params: { path: { farm_id: farmId } },
      }),
    ]);

    if (farmRes.data && quotaRes.data) {
      return {
        status: "ready",
        accessDenied: false,
        farm: farmRes.data,
        quotas: quotaRes.data,
        errorMsg: null,
        requestId: null,
      };
    }

    const httpStatus = farmRes.response.status || quotaRes.response.status;
    if (httpStatus === 403 || httpStatus === 404) {
      return {
        status: "ready",
        accessDenied: true,
        farm: null,
        quotas: null,
        errorMsg: null,
        requestId: null,
      };
    }

    const errPayload = farmRes.error ?? quotaRes.error;
    const errObj = errPayload as Partial<ErrorEnvelope> | undefined;
    return {
      status: httpStatus === 503 ? "provider_unavailable" : "error",
      accessDenied: false,
      farm: null,
      quotas: null,
      errorMsg: extractErrorMessage(errPayload, loadErrorFallback),
      requestId: errObj?.error?.request_id ?? null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      accessDenied: false,
      farm: null,
      quotas: null,
      errorMsg: extractErrorMessage(err, loadErrorFallback),
      requestId: null,
    };
  }
}

export default function FarmDetailPage() {
  const tf = useTranslations("farms");
  const params = useParams<{ farmId: string }>();
  const farmId = typeof params?.farmId === "string" ? params.farmId : "";
  const { user } = useAuth();
  const { selectFarm } = useFarms();

  const [loadStatus, setLoadStatus] = React.useState<DataPanelStatus>("loading");
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const [accessDenied, setAccessDenied] = React.useState(false);

  const [farm, setFarm] = React.useState<FarmSummary | null>(null);
  const [quotas, setQuotas] = React.useState<FarmQuotaStatusResponse | null>(null);

  const loadFallback = tf("detail.loadErrorFallback");

  const applySnapshot = React.useCallback(
    (snapshot: FarmDetailSnapshot) => {
      setLoadStatus(snapshot.status);
      setAccessDenied(snapshot.accessDenied);
      setFarm(snapshot.farm);
      setQuotas(snapshot.quotas);
      setErrorMsg(snapshot.errorMsg);
      setRequestId(snapshot.requestId);
      if (snapshot.farm) {
        selectFarm(snapshot.farm.id);
      }
    },
    [selectFarm],
  );

  const retryLoad = React.useCallback(() => {
    setLoadStatus("loading");
    setErrorMsg(null);
    setAccessDenied(false);
    void fetchFarmDetailSnapshot(farmId, loadFallback).then(applySnapshot);
  }, [farmId, loadFallback, applySnapshot]);

  React.useEffect(() => {
    let cancelled = false;
    void fetchFarmDetailSnapshot(farmId, loadFallback).then((snapshot) => {
      if (!cancelled) {
        applySnapshot(snapshot);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [farmId, loadFallback, applySnapshot]);

  if (accessDenied) {
    return (
      <div className="mx-auto max-w-2xl space-y-4">
        <InlineAlert variant="error" title={tf("detail.accessDeniedTitle")}>
          {tf("detail.accessDeniedBody")}
        </InlineAlert>
        <Link
          href="/app"
          className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-sm font-medium text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)"
        >
          <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          {tf("detail.backToDirectory")}
        </Link>
      </div>
    );
  }

  return (
    <DataPanel
      status={loadStatus}
      errorMessage={errorMsg}
      requestId={requestId}
      onRetry={retryLoad}
      loadingSkeletonCount={4}
    >
      {farm && quotas ? (
        <div className="space-y-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-2">
              <Link
                href="/app"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary) hover:underline"
              >
                <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {tf("detail.backToDirectory")}
              </Link>

              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
                  {farm.name}
                </h1>
                <Badge variant="pine">
                  <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  {tf(`roles.${farm.my_role}`)}
                </Badge>
                {farm.owner_user_id === user?.id ? (
                  <Badge variant="neutral">{tf("ownerBadge")}</Badge>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-(--lg-ink-secondary)">
                <span className="tabular-data inline-flex items-center gap-1.5">
                  <Globe2 className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
                  {farm.country_code} · {farm.timezone}
                </span>
                <span className="tabular-data inline-flex items-center gap-1.5">
                  <Users className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
                  {tf("memberCountLabel", { count: farm.member_count })}
                </span>
                {farm.default_location ? (
                  <span className="tabular-data inline-flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
                    {farm.default_location.lat.toFixed(4)}, {farm.default_location.lon.toFixed(4)}
                  </span>
                ) : null}
              </div>
            </div>

            <Link
              href={`/app/settings/members?farmId=${encodeURIComponent(farm.id)}`}
              className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-sm font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
            >
              <Users className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              {tf("detail.membersButton")}
            </Link>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <QuotaUsageCard quotas={quotas} />
            </div>

            <Card className="lg:col-span-7">
              <CardHeader>
                <div className="flex items-center gap-2">
                  <Map className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  <CardTitle>{tf("detail.phase6Title")}</CardTitle>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <InlineAlert variant="info">{tf("detail.phase6Body")}</InlineAlert>
                <div className="flex flex-wrap items-center gap-3">
                  <Link
                    href="/demo"
                    className="inline-flex h-9 items-center gap-2 rounded-[8px] bg-(--lg-pine) px-4 text-sm font-medium text-(--lg-ink-inverse) transition-colors duration-150 hover:bg-(--lg-pine-hover)"
                  >
                    {tf("onboardingSecondaryCta")}
                  </Link>
                  <Link
                    href={`/app/settings/members?farmId=${encodeURIComponent(farm.id)}`}
                    className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-sm font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
                  >
                    {tf("manageMembersLink")}
                  </Link>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}
    </DataPanel>
  );
}
