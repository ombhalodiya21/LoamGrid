// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { CheckCircle2, Clock, RefreshCw, ShieldAlert } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type FarmMqttLogsResponse,
  type MqttIngestStatus,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { cn, formatUtcTimestamp } from "@/lib/utils";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export interface MqttIngestLogsPanelProps {
  farmId: string;
  deviceId?: string;
}

const LOG_STATUS_OPTIONS: readonly MqttIngestStatus[] = [
  "accepted",
  "rejected_interval",
  "rejected_auth",
  "rejected_virtual",
  "rejected_validation",
  "rejected_rate_limit",
];

function StatusBadge({ status, label }: { status: MqttIngestStatus; label: string }) {
  if (status === "accepted") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-measured-text)">
        <CheckCircle2 className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
        <span>{label}</span>
      </span>
    );
  }
  if (status === "rejected_interval") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-provisional-text)">
        <Clock className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
        <span>{label}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-[11px] font-semibold text-(--lg-destructive)">
      <ShieldAlert className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function MqttIngestLogsPanel({ farmId, deviceId }: MqttIngestLogsPanelProps) {
  const tl = useTranslations("mqttLogs");
  const tm = useTranslations("mqtt");

  const [data, setData] = React.useState<FarmMqttLogsResponse | null>(null);
  const [statusFilter, setStatusFilter] = React.useState<MqttIngestStatus | "">("");
  const [loading, setLoading] = React.useState(true);
  const [refreshing, setRefreshing] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const fetchLogs = React.useCallback(async () => {
    try {
      const res = await apiClient.GET("/api/v1/farms/{farm_id}/mqtt-logs", {
        params: {
          path: { farm_id: farmId },
          query: {
            limit: 50,
            offset: 0,
            ...(deviceId ? { device_id: deviceId } : {}),
            ...(statusFilter ? { status: statusFilter } : {}),
          },
        },
      });
      if (res.data) {
        setData(res.data);
        setErrorMsg(null);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tl("loadErrorFallback")));
      }
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tl("loadErrorFallback")));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [farmId, deviceId, statusFilter, tl]);

  React.useEffect(() => {
    let active = true;
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await apiClient.GET("/api/v1/farms/{farm_id}/mqtt-logs", {
          params: {
            path: { farm_id: farmId },
            query: {
              limit: 50,
              offset: 0,
              ...(deviceId ? { device_id: deviceId } : {}),
              ...(statusFilter ? { status: statusFilter } : {}),
            },
          },
          signal: controller.signal,
        });
        if (!active) return;
        if (res.data) {
          setData(res.data);
          setErrorMsg(null);
        } else {
          setErrorMsg(extractErrorMessage(res.error, tl("loadErrorFallback")));
        }
      } catch (err) {
        if (!active) return;
        setErrorMsg(extractErrorMessage(err, tl("loadErrorFallback")));
      } finally {
        if (active) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    })();
    return () => {
      active = false;
      controller.abort();
    };
  }, [farmId, deviceId, statusFilter, tl]);

  const logItems = data?.items ?? [];
  const retentionDays = data?.summary_24h.retention_days ?? 7;
  const newestTs = logItems[0]?.received_at ?? new Date().toISOString();

  const gatewayProvenance: ProvenanceEnvelope = React.useMemo(
    () => ({
      data_kind: "observed",
      epistemic_badge: "MEASURED",
      source_name: tm("sourceName"),
      source_identifier: `farm:${farmId}:mqtt-gateway`,
      source_citation: tm("sourceCitation"),
      retrieved_at: newestTs,
      observed_at: newestTs,
      method_name: tm("methodTitle"),
      method_version: "mqtt-webhook-v1.0",
      spatial_resolution_m: null,
      resampling_method: null,
      uncertainty: {
        metric: "sensor_bounds_check",
        value: null,
        unit: null,
        valid_pixel_fraction: null,
        missing_days: null,
        notes: tm("gatewayNote", { days: retentionDays }),
      },
      assumptions: [tm("assumptionMeasuredOnly"), tm("assumptionRetention")],
      missing_inputs: [],
      advisory_boundary_note: tm("advisoryBoundary"),
    }),
    [farmId, newestTs, retentionDays, tm],
  );

  const panelStatus = loading ? "loading" : errorMsg && !data ? "error" : "ready";

  return (
    <div className="min-w-0 max-w-full rounded-[12px] border border-(--lg-border) bg-(--lg-surface) text-xs">
      <div className="min-w-0 space-y-3 p-3.5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {tl("title")}
            </h3>
            <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{tl("subtitle")}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="mqtt-log-status-filter" className="sr-only">
              {tl("filterLabel")}
            </label>
            <select
              id="mqtt-log-status-filter"
              value={statusFilter}
              onChange={(e) => {
                setLoading(true);
                setStatusFilter(e.target.value as MqttIngestStatus | "");
              }}
              className="h-8 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-[11px] text-(--lg-ink-primary)"
            >
              <option value="">{tl("allStatuses")}</option>
              {LOG_STATUS_OPTIONS.map((st) => (
                <option key={st} value={st}>
                  {tl(`statuses.${st}`)}
                </option>
              ))}
            </select>

            <Button
              variant="secondary"
              size="sm"
              disabled={refreshing}
              onClick={() => {
                setRefreshing(true);
                void fetchLogs();
              }}
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5 text-(--lg-pine)", refreshing ? "animate-spin" : "")}
                strokeWidth={1.75}
                aria-hidden="true"
              />
              {tl("refreshButton")}
            </Button>
          </div>
        </div>

        {data ? (
          <div className="flex flex-wrap items-center gap-2">
            <span
              data-testid="mqtt-kpi-accepted"
              className="tabular-data inline-flex items-center gap-1.5 rounded-full border border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) px-2.5 py-0.5 text-[11px] font-semibold text-(--lg-badge-measured-text)"
            >
              {tl("accepted24h")}: {data.summary_24h.accepted_24h}
            </span>
            <span
              data-testid="mqtt-kpi-throttled"
              className="tabular-data inline-flex items-center gap-1.5 rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-0.5 text-[11px] font-semibold text-(--lg-badge-provisional-text)"
            >
              {tl("throttled24h")}: {data.summary_24h.throttled_24h}
            </span>
            <span
              data-testid="mqtt-kpi-rejected"
              className="tabular-data inline-flex items-center gap-1.5 rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-0.5 text-[11px] font-semibold text-(--lg-destructive)"
            >
              {tl("rejected24h")}: {data.summary_24h.rejected_24h}
            </span>
            <Badge variant="neutral">
              <span className="tabular-data">
                {tl("retentionLabel", { days: data.summary_24h.retention_days })}
              </span>
            </Badge>
          </div>
        ) : null}

        <DataPanel
          status={panelStatus}
          errorMessage={errorMsg}
          onRetry={() => {
            setLoading(true);
            void fetchLogs();
          }}
          loadingSkeletonCount={2}
        >
          {data && logItems.length === 0 ? (
            <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-3.5">
              <div className="font-semibold text-(--lg-ink-primary)">{tl("emptyTitle")}</div>
              <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{tl("emptyBody")}</p>
            </div>
          ) : data ? (
            <div className="min-w-0 max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border)">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead>
                  <tr className="border-b border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-secondary)">
                    <th className="px-2.5 py-2 font-semibold">{tl("colReceivedAt")}</th>
                    <th className="px-2.5 py-2 font-semibold">{tl("colDevice")}</th>
                    <th className="px-2.5 py-2 font-semibold">{tl("colBroker")}</th>
                    <th className="px-2.5 py-2 font-semibold">{tl("colStatus")}</th>
                    <th className="px-2.5 py-2 font-semibold">{tl("colReadings")}</th>
                    <th className="px-2.5 py-2 font-semibold">{tl("colError")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-(--lg-border)">
                  {logItems.map((item) => (
                    <tr key={item.id} className="hover:bg-(--lg-canvas)/60">
                      <td className="tabular-data whitespace-nowrap px-2.5 py-2 text-(--lg-ink-primary)">
                        {formatUtcTimestamp(item.received_at)}
                      </td>
                      <td className="tabular-data whitespace-nowrap px-2.5 py-2 font-medium text-(--lg-ink-primary)">
                        {item.device_code_claimed ?? "-"}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2 text-(--lg-ink-secondary)">
                        {item.broker_source}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2">
                        <StatusBadge
                          status={item.status}
                          label={tl(`statuses.${item.status}`)}
                        />
                      </td>
                      <td className="tabular-data whitespace-nowrap px-2.5 py-2 text-(--lg-ink-primary)">
                        {item.readings_ingested} / {item.readings_received}
                      </td>
                      <td className="max-w-[200px] truncate px-2.5 py-2 text-(--lg-ink-muted)">
                        {item.error_code ?? "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </DataPanel>
      </div>

      <ProvenanceStrip provenance={gatewayProvenance} />
    </div>
  );
}
