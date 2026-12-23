// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CloudOff,
  SlidersHorizontal,
  XCircle,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type { SprayWindowHourItem, SprayWindowsResponse } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import {
  cn,
  formatDepthMm,
  formatTemp,
  formatWindSpeed,
  type UnitPreference,
} from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export interface SprayWindowTimelineProps {
  response: SprayWindowsResponse | null;
  isLoading: boolean;
  error: string | null;
  requestId?: string | null;
  preferredUnits: UnitPreference;
  onRetry?: () => void;
}

const STATUS_STYLE: Record<
  SprayWindowHourItem["status"],
  {
    cellClass: string;
    Icon: typeof CheckCircle2;
  }
> = {
  go: {
    cellClass:
      "bg-(--lg-badge-measured-bg) border-(--lg-badge-measured-border) text-(--lg-badge-measured-text)",
    Icon: CheckCircle2,
  },
  caution: {
    cellClass:
      "bg-(--lg-badge-provisional-bg) border-(--lg-badge-provisional-border) text-(--lg-badge-provisional-text)",
    Icon: AlertTriangle,
  },
  avoid: {
    cellClass:
      "bg-(--lg-badge-inspect-bg) border-(--lg-badge-inspect-border) text-(--lg-badge-inspect-text)",
    Icon: XCircle,
  },
  unavailable: {
    cellClass:
      "bg-(--lg-surface-muted) border-(--lg-border) text-(--lg-ink-secondary)",
    Icon: CloudOff,
  },
};

function formatDeltaT(deltaTc: number | null | undefined, units: UnitPreference): string {
  if (deltaTc === null || deltaTc === undefined || Number.isNaN(deltaTc)) return "—";
  if (units === "imperial") {
    return `${(deltaTc * 1.8).toFixed(1)} °F`;
  }
  return `${deltaTc.toFixed(1)} °C`;
}

function formatHourInZone(isoTimestamp: string, timeZone: string): string {
  const parsed = Date.parse(isoTimestamp);
  if (Number.isNaN(parsed)) return isoTimestamp.slice(11, 16);
  try {
    return new Intl.DateTimeFormat("en-GB", {
      timeZone,
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date(parsed));
  } catch {
    return isoTimestamp.slice(11, 16);
  }
}

export function SprayWindowTimeline({
  response,
  isLoading,
  error,
  requestId,
  preferredUnits,
  onRetry,
}: SprayWindowTimelineProps) {
  const t = useTranslations("sprayWindows");
  const [selectedHourIso, setSelectedHourIso] = React.useState<string | null>(null);

  const hours = React.useMemo(() => response?.data.hours ?? [], [response]);
  const selectedHour = React.useMemo(() => {
    if (hours.length === 0) return null;
    return hours.find((h) => h.observed_at === selectedHourIso) ?? hours[0] ?? null;
  }, [hours, selectedHourIso]);

  let panelStatus: DataPanelStatus = "ready";
  if (isLoading && !response) {
    panelStatus = "loading";
  } else if (error && !response) {
    panelStatus = "error";
  } else if (response && response.data.status === "unavailable") {
    panelStatus = "empty";
  } else if (response?.data.is_stale_cache) {
    panelStatus = "stale";
  }

  const thresholds = response?.data.thresholds ?? {};

  function statusLabel(st: SprayWindowHourItem["status"]): string {
    if (st === "go") return t("statusGo");
    if (st === "caution") return t("statusCaution");
    if (st === "avoid") return t("statusAvoid");
    return t("statusUnavailable");
  }

  function reasonText(code: string): string {
    try {
      return t(`reasons.${code}` as never);
    } catch {
      return code;
    }
  }

  return (
    <section
      aria-label={t("title")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("title")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>

        <Popover>
          <PopoverTrigger asChild>
            <Button variant="secondary" size="sm" className="h-8 px-2.5 text-xs">
              <SlidersHorizontal className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              {t("thresholdsButton")}
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-[300px] max-w-[calc(100vw-2rem)] space-y-2 text-xs">
            <div className="font-semibold text-(--lg-ink-primary)">{t("thresholdsTitle")}</div>
            <ul className="tabular-data space-y-1 text-[11px] text-(--lg-ink-secondary)">
              <li>
                {t("ruleGoWind", {
                  wind: formatWindSpeed(thresholds.wind_go_max_kmh ?? 15, preferredUnits),
                  gust: formatWindSpeed(thresholds.gust_go_max_kmh ?? 22, preferredUnits),
                })}
              </li>
              <li>
                {t("ruleGoDeltaT", {
                  min: formatDeltaT(thresholds.delta_t_min_go_c ?? 2, preferredUnits),
                  max: formatDeltaT(thresholds.delta_t_max_go_c ?? 8, preferredUnits),
                  prob: thresholds.precip_prob_caution_pct ?? 20,
                })}
              </li>
              <li>
                {t("ruleAvoidWind", {
                  wind: formatWindSpeed(thresholds.wind_avoid_kmh ?? 22, preferredUnits),
                  gust: formatWindSpeed(thresholds.gust_avoid_kmh ?? 28, preferredUnits),
                })}
              </li>
              <li>
                {t("ruleAvoidDeltaT", {
                  min: formatDeltaT(thresholds.delta_t_min_avoid_c ?? 1, preferredUnits),
                  max: formatDeltaT(thresholds.delta_t_max_avoid_c ?? 10, preferredUnits),
                  precip: formatDepthMm(thresholds.precip_mm_avoid ?? 0.2, preferredUnits),
                  prob: thresholds.precip_prob_avoid_pct ?? 35,
                })}
              </li>
            </ul>
          </PopoverContent>
        </Popover>
      </div>

      <div className="min-w-0 max-w-full p-3.5">
        <DataPanel
          status={panelStatus}
          staleUpdatedAt={response?.provenance.retrieved_at}
          emptyTitle={t("emptyTitle")}
          emptyDescription={t("emptyBody")}
          errorMessage={error}
          requestId={requestId}
          onRetry={onRetry}
          onRefresh={onRetry}
          minHeightClassName="min-h-[110px]"
        >
          {response && hours.length > 0 ? (
            <div className="min-w-0 max-w-full space-y-3">
              <div className="tabular-data flex flex-wrap items-center justify-between gap-2 text-xs text-(--lg-ink-secondary)">
                <span>
                  {t("hourCountSummary", {
                    go: response.data.go_hours,
                    caution: response.data.caution_hours,
                    avoid: response.data.avoid_hours,
                  })}
                </span>
              </div>

              {/* 48h Horizontal Daylight Workability Strip */}
              <div
                role="listbox"
                aria-label={t("title")}
                className="flex w-full min-w-0 max-w-full gap-1.5 overflow-x-auto pb-1.5"
              >
                {hours.map((hour) => {
                  const cfg = STATUS_STYLE[hour.status];
                  const Icon = cfg.Icon;
                  const isSelected = selectedHour?.observed_at === hour.observed_at;
                  const shortHour =
                    hour.local_time_label.length >= 16
                      ? hour.local_time_label.slice(11, 16)
                      : formatHourInZone(hour.observed_at, response.data.timezone);

                  return (
                    <button
                      key={hour.observed_at}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      aria-label={`${hour.local_time_label} ${statusLabel(hour.status)}`}
                      onClick={() => setSelectedHourIso(hour.observed_at)}
                      className={cn(
                        "flex min-h-11 min-w-[46px] shrink-0 flex-col items-center justify-center gap-0.5 rounded-[8px] border px-1.5 py-1 text-[11px] font-medium transition-colors",
                        cfg.cellClass,
                        isSelected && "ring-2 ring-(--lg-pine) ring-offset-1",
                      )}
                    >
                      <Icon className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                      <span className="tabular-data leading-none">{shortHour}</span>
                    </button>
                  );
                })}
              </div>

              {/* Selected Hour Detail Card */}
              {selectedHour ? (
                <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                      {selectedHour.local_time_label}
                    </span>
                    <span
                      className={cn(
                        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase",
                        STATUS_STYLE[selectedHour.status].cellClass,
                      )}
                    >
                      {statusLabel(selectedHour.status)}
                    </span>
                  </div>

                  <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1.5 sm:grid-cols-3">
                    <div>
                      <span className="text-(--lg-ink-muted)">{t("tempLabel")}: </span>
                      <span className="tabular-data font-medium text-(--lg-ink-primary)">
                        {formatTemp(selectedHour.temp_c, preferredUnits)}
                      </span>
                    </div>
                    <div>
                      <span className="text-(--lg-ink-muted)">{t("rhLabel")}: </span>
                      <span className="tabular-data font-medium text-(--lg-ink-primary)">
                        {selectedHour.rh_pct !== null && selectedHour.rh_pct !== undefined
                          ? `${selectedHour.rh_pct.toFixed(0)}%`
                          : "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-(--lg-ink-muted)">{t("deltaTLabel")}: </span>
                      <span className="tabular-data font-medium text-(--lg-ink-primary)">
                        {formatDeltaT(selectedHour.delta_t_c, preferredUnits)}
                      </span>
                    </div>
                    <div>
                      <span className="text-(--lg-ink-muted)">{t("windLabel")}: </span>
                      <span className="tabular-data font-medium text-(--lg-ink-primary)">
                        {formatWindSpeed(selectedHour.wind_10m_kmh, preferredUnits)}
                      </span>
                    </div>
                    <div>
                      <span className="text-(--lg-ink-muted)">{t("gustLabel")}: </span>
                      <span className="tabular-data font-medium text-(--lg-ink-primary)">
                        {formatWindSpeed(selectedHour.wind_gust_10m_kmh, preferredUnits)}
                      </span>
                    </div>
                    <div>
                      <span className="text-(--lg-ink-muted)">{t("rainLabel")}: </span>
                      <span className="tabular-data font-medium text-(--lg-ink-primary)">
                        {selectedHour.precip_prob_pct !== null &&
                        selectedHour.precip_prob_pct !== undefined
                          ? `${selectedHour.precip_prob_pct.toFixed(0)}%`
                          : "—"}
                        {" · "}
                        {formatDepthMm(selectedHour.precip_mm, preferredUnits)}
                      </span>
                    </div>
                  </div>

              {(selectedHour.reasons ?? []).length > 0 ? (
                <div className="mt-2 border-t border-(--lg-border) pt-2">
                  <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                    {t("reasonsLabel")}
                  </div>
                  <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-[11px] text-(--lg-ink-secondary)">
                    {(selectedHour.reasons ?? []).map((code) => (
                      <li key={code}>{reasonText(code)}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </DataPanel>
      </div>

      {response ? <ProvenanceStrip provenance={normalizeProvenance(response.provenance)} /> : null}
    </section>
  );
}
