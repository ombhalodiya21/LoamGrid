// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { FileWarning, TrendingUp } from "lucide-react";
import { useTranslations } from "next-intl";
import type { FarmEconomicsResponse } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { LOAMGRID_AXIS_THEME, type LoamGridChartOption } from "@/lib/charts/loamgrid-echarts-theme";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { formatCurrency, formatYield, parseDecimalNumber } from "@/lib/utils";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

export interface SeasonEconomicsCardProps {
  economics: FarmEconomicsResponse | null;
  status: DataPanelStatus;
  errorMessage?: string | null;
  requestId?: string | null;
  preferredUnits: PreferredUnitSystem;
  onRetry?: () => void;
}

export function SeasonEconomicsCard({
  economics,
  status,
  errorMessage,
  requestId,
  preferredUnits,
  onRetry,
}: SeasonEconomicsCardProps) {
  const t = useTranslations("economics");
  const tCost = useTranslations("costs");

  const data = economics?.data ?? null;
  const currencies = React.useMemo(() => data?.currencies ?? [], [data]);
  const [selectedCurrency, setSelectedCurrency] = React.useState<string>("");

  const activeBreakdown = React.useMemo(() => {
    if (currencies.length === 0) return null;
    return (
      currencies.find((c) => c.currency_code === selectedCurrency) ?? currencies[0] ?? null
    );
  }, [currencies, selectedCurrency]);

  const costChartOption = React.useMemo<LoamGridChartOption | null>(() => {
    if (!activeBreakdown || !activeBreakdown.cost_by_category) return null;
    const entries = Object.entries(activeBreakdown.cost_by_category);
    if (entries.length === 0) return null;
    const labels = entries.map(([cat]) => tCost(`categories.${cat}`));
    const values = entries.map(([, val]) => parseDecimalNumber(val) ?? 0);

    return {
      tooltip: { trigger: "axis" },
      legend: { show: false },
      xAxis: {
        type: "category",
        data: labels,
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: activeBreakdown.currency_code,
        ...LOAMGRID_AXIS_THEME,
      },
      series: [
        {
          name: t("costsLabel"),
          type: "bar",
          data: values,
          itemStyle: {
            color: "#155734",
            borderRadius: [4, 4, 0, 0],
          },
          barMaxWidth: 36,
        },
      ],
    };
  }, [activeBreakdown, t, tCost]);

  const missingList =
    activeBreakdown?.missing_inputs && activeBreakdown.missing_inputs.length > 0
      ? activeBreakdown.missing_inputs
      : (data?.missing_inputs ?? []);

  return (
    <Card className="min-w-0 max-w-full overflow-hidden">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 border-b border-(--lg-border)">
        <div>
          <CardTitle className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("title")}</span>
          </CardTitle>
          <p className="mt-1 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>
        {economics ? (
          <EpistemicBadge badge={economics.provenance.epistemic_badge} />
        ) : (
          <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
        )}
      </CardHeader>

      <CardContent className="space-y-4 pt-4">
        <DataPanel
          status={status}
          errorMessage={errorMessage}
          requestId={requestId}
          onRetry={onRetry}
          minHeightClassName="min-h-[160px]"
        >
          {data ? (
            <div className="space-y-4">
              {currencies.length > 1 ? (
                <div className="space-y-1.5">
                  <Tabs
                    value={activeBreakdown?.currency_code ?? currencies[0]?.currency_code ?? ""}
                    onValueChange={setSelectedCurrency}
                  >
                    <TabsList>
                      {currencies.map((c) => (
                        <TabsTrigger key={c.currency_code} value={c.currency_code}>
                          <span className="tabular-data">{c.currency_code}</span>
                        </TabsTrigger>
                      ))}
                    </TabsList>
                  </Tabs>
                  <p className="text-[11px] text-(--lg-ink-muted)">{t("multiCurrencyNote")}</p>
                </div>
              ) : null}

              {activeBreakdown?.status !== "computed" ? (
                <div className="space-y-2 rounded-[10px] border border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) p-3.5 text-xs text-(--lg-badge-insufficient-text)">
                  <div className="flex items-start gap-2 font-semibold">
                    <FileWarning className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                    <span>{t("insufficientTitle")}</span>
                  </div>
                  <p className="leading-relaxed">{t("insufficientBody")}</p>
                  {missingList.length > 0 ? (
                    <ul className="tabular-data list-disc space-y-0.5 pl-4">
                      {missingList.map((m) => (
                        <li key={m}>{m}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                  <div className="text-[11px] text-(--lg-ink-secondary)">{t("revenueLabel")}</div>
                  <div className="tabular-data mt-1 font-display text-lg font-semibold text-(--lg-ink-primary)">
                    {activeBreakdown?.total_gross_revenue !== null &&
                    activeBreakdown?.total_gross_revenue !== undefined
                      ? formatCurrency(
                          activeBreakdown.total_gross_revenue,
                          activeBreakdown.currency_code,
                        )
                      : "—"}
                  </div>
                </div>

                <div className="min-w-0 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                  <div className="text-[11px] text-(--lg-ink-secondary)">{t("costsLabel")}</div>
                  <div className="tabular-data mt-1 font-display text-lg font-semibold text-(--lg-ink-primary)">
                    {activeBreakdown
                      ? formatCurrency(activeBreakdown.total_cost, activeBreakdown.currency_code)
                      : "—"}
                  </div>
                  {activeBreakdown &&
                  (parseDecimalNumber(activeBreakdown.farm_overhead_cost) ?? 0) > 0 ? (
                    <div className="tabular-data mt-0.5 text-[11px] text-(--lg-ink-muted)">
                      {t("directVsOverheadNote", {
                        direct: formatCurrency(
                          activeBreakdown.direct_parcel_cost ?? activeBreakdown.total_cost,
                          activeBreakdown.currency_code,
                        ),
                        overhead: formatCurrency(
                          activeBreakdown.farm_overhead_cost,
                          activeBreakdown.currency_code,
                        ),
                      })}
                    </div>
                  ) : null}
                </div>

                <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                  <div className="text-[11px] text-(--lg-ink-secondary)">{t("marginLabel")}</div>
                  <div className="tabular-data mt-1 font-display text-lg font-semibold text-(--lg-ink-primary)">
                    {activeBreakdown?.net_margin !== null &&
                    activeBreakdown?.net_margin !== undefined
                      ? formatCurrency(activeBreakdown.net_margin, activeBreakdown.currency_code)
                      : "—"}
                  </div>
                </div>

                <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                  <div className="text-[11px] text-(--lg-ink-secondary)">{t("costPerHaLabel")}</div>
                  <div className="tabular-data mt-1 text-sm font-semibold text-(--lg-ink-primary)">
                    {activeBreakdown?.cost_per_ha !== null &&
                    activeBreakdown?.cost_per_ha !== undefined
                      ? formatCurrency(activeBreakdown.cost_per_ha, activeBreakdown.currency_code)
                      : "—"}
                  </div>
                </div>

                <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                  <div className="text-[11px] text-(--lg-ink-secondary)">{t("yieldLabel")}</div>
                  <div className="tabular-data mt-1 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatYield(
                      activeBreakdown?.weighted_yield_t_ha ?? data.weighted_yield_t_ha,
                      preferredUnits,
                    )}
                  </div>
                </div>

                <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
                  <div className="text-[11px] text-(--lg-ink-secondary)">{t("breakevenLabel")}</div>
                  <div className="tabular-data mt-1 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatYield(activeBreakdown?.breakeven_yield_t_ha, preferredUnits)}
                  </div>
                </div>
              </div>

              {costChartOption && activeBreakdown ? (
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold text-(--lg-ink-primary)">
                    {t("costBreakdownTitle", { currency: activeBreakdown.currency_code })}
                  </h4>
                  <LoamGridChart
                    option={costChartOption}
                    height={220}
                    ariaLabel={t("chartAriaLabel")}
                  />
                </div>
              ) : null}
            </div>
          ) : null}
        </DataPanel>
      </CardContent>

      {economics ? <ProvenanceStrip provenance={normalizeProvenance(economics.provenance)} /> : null}
    </Card>
  );
}
