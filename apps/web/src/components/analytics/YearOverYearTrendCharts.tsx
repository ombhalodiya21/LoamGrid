// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Droplets, Sprout, TrendingUp } from "lucide-react";
import { useTranslations } from "next-intl";
import type { YearlyFarmSeriesPoint } from "@/lib/api/client";
import { LOAMGRID_AXIS_THEME, type LoamGridChartOption } from "@/lib/charts/loamgrid-echarts-theme";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { convertDepthMm, parseDecimalNumber } from "@/lib/utils";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

const T_HA_PER_SHORT_TON_ACRE = 2.2417023;

export interface YearOverYearTrendChartsProps {
  yearlySeries: YearlyFarmSeriesPoint[];
  availableCurrencies: string[];
  selectedCurrency: string;
  onSelectCurrency: (currencyCode: string) => void;
  preferredUnits: PreferredUnitSystem;
}

export function buildYieldWueChartOption(
  yearlySeries: YearlyFarmSeriesPoint[],
  preferredUnits: PreferredUnitSystem,
  labels: { yieldLabel: string; wueLabel: string },
): LoamGridChartOption {
  const years = yearlySeries.map((pt) => String(pt.season_year));

  const yieldData = yearlySeries.map((pt) => {
    const raw = parseDecimalNumber(pt.weighted_yield_t_ha);
    if (raw === null) return null;
    const val =
      preferredUnits === "imperial"
        ? Number((raw / T_HA_PER_SHORT_TON_ACRE).toFixed(3))
        : Number(raw.toFixed(3));
    const isCalibrated =
      pt.calibration_marker === "calibrated" || pt.calibration_marker === "mixed";
    return {
      value: val,
      symbol: isCalibrated ? "diamond" : "circle",
      symbolSize: isCalibrated ? 10 : 8,
      itemStyle: isCalibrated
        ? { color: "#155734", borderColor: "#155734", borderWidth: 1 }
        : { color: "#FFFFFF", borderColor: "#155734", borderWidth: 2 },
    };
  });

  const wueData = yearlySeries.map((pt) => {
    const raw = parseDecimalNumber(pt.weighted_wue_kg_m3);
    if (raw === null) return null;
    const isCalibrated =
      pt.calibration_marker === "calibrated" || pt.calibration_marker === "mixed";
    return {
      value: Number(raw.toFixed(4)),
      symbol: isCalibrated ? "diamond" : "circle",
      symbolSize: isCalibrated ? 9 : 7,
      itemStyle: isCalibrated
        ? { color: "#2563EB", borderColor: "#2563EB", borderWidth: 1 }
        : { color: "#FFFFFF", borderColor: "#2563EB", borderWidth: 2 },
    };
  });

  return {
    tooltip: {
      trigger: "axis",
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const first = list[0] as { dataIndex?: number; axisValueLabel?: string } | undefined;
        const idx = first?.dataIndex ?? 0;
        const pt = yearlySeries[idx];
        const yrLabel = String(first?.axisValueLabel ?? pt?.season_year ?? "");
        const calText = pt
          ? `${pt.calibration_marker === "calibrated" ? "Calibrated" : pt.calibration_marker === "mixed" ? "Mixed calibrated/uncalibrated" : pt.calibration_marker === "default_uncalibrated" ? "Uncalibrated (100 mm default)" : "Fallow / no season"} (${pt.calibrated_parcel_count} cal / ${pt.uncalibrated_parcel_count} uncal)`
          : "";
        const yRaw = parseDecimalNumber(pt?.weighted_yield_t_ha);
        const yVal =
          yRaw !== null
            ? preferredUnits === "imperial"
              ? `${(yRaw / T_HA_PER_SHORT_TON_ACRE).toFixed(2)} short tons/ac`
              : `${yRaw.toFixed(2)} t/ha`
            : "—";
        const wRaw = parseDecimalNumber(pt?.weighted_wue_kg_m3);
        const wVal = wRaw !== null ? `${wRaw.toFixed(3)} kg/m3` : "—";
        return `<div style="font-size:12px;line-height:1.45;"><div style="font-weight:600;margin-bottom:4px;">${yrLabel}</div><div>${labels.yieldLabel}: <b>${yVal}</b></div><div>${labels.wueLabel}: <b>${wVal}</b></div><div style="margin-top:4px;color:#4A554E;">${calText}</div></div>`;
      },
    },
    xAxis: {
      type: "category",
      data: years,
      ...LOAMGRID_AXIS_THEME,
    },
    yAxis: [
      {
        type: "value",
        name: preferredUnits === "imperial" ? "tons/ac" : "t/ha",
        ...LOAMGRID_AXIS_THEME,
      },
      {
        type: "value",
        name: "kg/m3",
        ...LOAMGRID_AXIS_THEME,
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: labels.yieldLabel,
        type: "line",
        yAxisIndex: 0,
        connectNulls: false,
        data: yieldData,
        lineStyle: { color: "#155734", width: 2.2 },
        itemStyle: { color: "#155734" },
      },
      {
        name: labels.wueLabel,
        type: "line",
        yAxisIndex: 1,
        connectNulls: false,
        data: wueData,
        lineStyle: { color: "#2563EB", width: 2, type: "dashed" },
        itemStyle: { color: "#2563EB" },
      },
    ],
  };
}

export function buildMarginTrendChartOption(
  yearlySeries: YearlyFarmSeriesPoint[],
  currencyCode: string,
  labels: { costLabel: string; revenueLabel: string; marginLabel: string },
): LoamGridChartOption {
  const years = yearlySeries.map((pt) => String(pt.season_year));

  const costData = yearlySeries.map((pt) => {
    const match = (pt.economics_by_currency ?? []).find((c) => c.currency_code === currencyCode);
    const val = parseDecimalNumber(match?.cost_per_ha);
    return val !== null ? Number(val.toFixed(2)) : null;
  });

  const revData = yearlySeries.map((pt) => {
    const match = (pt.economics_by_currency ?? []).find((c) => c.currency_code === currencyCode);
    const val = parseDecimalNumber(match?.revenue_per_ha);
    return val !== null ? Number(val.toFixed(2)) : null;
  });

  const marginData = yearlySeries.map((pt) => {
    const match = (pt.economics_by_currency ?? []).find((c) => c.currency_code === currencyCode);
    const val = parseDecimalNumber(match?.margin_per_ha);
    return val !== null ? Number(val.toFixed(2)) : null;
  });

  return {
    xAxis: {
      type: "category",
      data: years,
      ...LOAMGRID_AXIS_THEME,
    },
    yAxis: {
      type: "value",
      name: `${currencyCode}/ha`,
      ...LOAMGRID_AXIS_THEME,
    },
    series: [
      {
        name: labels.costLabel,
        type: "bar",
        barMaxWidth: 26,
        data: costData,
        itemStyle: { color: "#64748B", borderRadius: [4, 4, 0, 0] },
      },
      {
        name: labels.revenueLabel,
        type: "line",
        connectNulls: false,
        symbol: "circle",
        symbolSize: 7,
        data: revData,
        lineStyle: { color: "#2563EB", width: 2 },
        itemStyle: { color: "#2563EB" },
      },
      {
        name: labels.marginLabel,
        type: "line",
        connectNulls: false,
        symbol: "diamond",
        symbolSize: 8,
        data: marginData,
        lineStyle: { color: "#155734", width: 2.2 },
        itemStyle: { color: "#155734" },
      },
    ],
  };
}

export function buildCanopyWaterChartOption(
  yearlySeries: YearlyFarmSeriesPoint[],
  preferredUnits: PreferredUnitSystem,
  labels: { ndviLabel: string; precipLabel: string; irrigationLabel: string },
): LoamGridChartOption {
  const years = yearlySeries.map((pt) => String(pt.season_year));
  const depthUnit = preferredUnits === "imperial" ? "in" : "mm";

  const ndviData = yearlySeries.map((pt) =>
    pt.mean_peak_ndvi !== null && pt.mean_peak_ndvi !== undefined
      ? Number(pt.mean_peak_ndvi.toFixed(3))
      : null,
  );
  const precipData = yearlySeries.map((pt) => {
    const raw = parseDecimalNumber(pt.mean_effective_precip_mm);
    return raw !== null ? Number(convertDepthMm(raw, preferredUnits).toFixed(1)) : null;
  });
  const irrigData = yearlySeries.map((pt) => {
    const raw = parseDecimalNumber(pt.mean_irrigation_mm);
    return raw !== null ? Number(convertDepthMm(raw, preferredUnits).toFixed(1)) : null;
  });

  return {
    xAxis: {
      type: "category",
      data: years,
      ...LOAMGRID_AXIS_THEME,
    },
    yAxis: [
      {
        type: "value",
        name: "NDVI",
        min: 0,
        max: 1,
        ...LOAMGRID_AXIS_THEME,
      },
      {
        type: "value",
        name: depthUnit,
        ...LOAMGRID_AXIS_THEME,
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: labels.ndviLabel,
        type: "line",
        yAxisIndex: 0,
        connectNulls: false,
        symbol: "circle",
        symbolSize: 7,
        data: ndviData,
        lineStyle: { color: "#155734", width: 2.2 },
        itemStyle: { color: "#155734" },
      },
      {
        name: labels.precipLabel,
        type: "bar",
        yAxisIndex: 1,
        barMaxWidth: 22,
        data: precipData,
        itemStyle: { color: "#789E7A", borderRadius: [4, 4, 0, 0] },
      },
      {
        name: labels.irrigationLabel,
        type: "bar",
        yAxisIndex: 1,
        barMaxWidth: 22,
        data: irrigData,
        itemStyle: { color: "#2563EB", borderRadius: [4, 4, 0, 0] },
      },
    ],
  };
}

export function YearOverYearTrendCharts({
  yearlySeries,
  availableCurrencies,
  selectedCurrency,
  onSelectCurrency,
  preferredUnits,
}: YearOverYearTrendChartsProps) {
  const t = useTranslations("yoyTrends");

  const activeCurrency = selectedCurrency || availableCurrencies[0] || "";

  const yieldOption = React.useMemo(
    () =>
      buildYieldWueChartOption(yearlySeries, preferredUnits, {
        yieldLabel:
          preferredUnits === "imperial" ? t("yieldSeriesImperial") : t("yieldSeriesMetric"),
        wueLabel: t("wueSeriesLabel"),
      }),
    [yearlySeries, preferredUnits, t],
  );

  const marginOption = React.useMemo(
    () =>
      activeCurrency
        ? buildMarginTrendChartOption(yearlySeries, activeCurrency, {
            costLabel: t("costPerHaSeries"),
            revenueLabel: t("revenuePerHaSeries"),
            marginLabel: t("netMarginPerHaSeries"),
          })
        : null,
    [yearlySeries, activeCurrency, t],
  );

  const canopyOption = React.useMemo(
    () =>
      buildCanopyWaterChartOption(yearlySeries, preferredUnits, {
        ndviLabel: t("peakNdviSeries"),
        precipLabel: t("effectivePrecipSeries"),
        irrigationLabel: t("irrigationSeries"),
      }),
    [yearlySeries, preferredUnits, t],
  );

  const hasMissingMargin = React.useMemo(() => {
    if (!activeCurrency) return false;
    return yearlySeries.some((pt) => {
      const entry = (pt.economics_by_currency ?? []).find(
        (c) => c.currency_code === activeCurrency,
      );
      return (
        entry !== undefined &&
        (entry.economics_status === "cost_only_missing_revenue" ||
          entry.economics_status === "revenue_only_missing_cost" ||
          entry.economics_status === "insufficient_inputs")
      );
    });
  }, [yearlySeries, activeCurrency]);

  return (
    <section aria-label={t("sectionTitle")} className="min-w-0 max-w-full space-y-4">
      <div className="space-y-1">
        <h2 className="font-display text-lg font-semibold text-(--lg-ink-primary)">
          {t("sectionTitle")}
        </h2>
        <p className="text-xs text-(--lg-ink-secondary)">{t("sectionSubtitle")}</p>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {/* 1. Yield & WUE Chart */}
        <Card className="min-w-0 max-w-full overflow-hidden">
          <CardHeader className="border-b border-(--lg-border)">
            <div className="space-y-1">
              <CardTitle className="flex items-center gap-2">
                <Sprout className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("yieldWueTitle")}</span>
              </CardTitle>
              <p className="text-xs text-(--lg-ink-secondary)">{t("yieldWueSubtitle")}</p>
            </div>
          </CardHeader>
          <CardContent className="space-y-3 pt-4">
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <Badge variant="pine">{t("legendCalibrated")}</Badge>
              <Badge variant="neutral">{t("legendUncalibrated")}</Badge>
            </div>
            <LoamGridChart
              option={yieldOption}
              height={260}
              ariaLabel={t("yieldWueAriaLabel")}
            />
          </CardContent>
        </Card>

        {/* 2. Per-Currency Margin & Cost/ha Chart */}
        <Card className="min-w-0 max-w-full overflow-hidden">
          <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 border-b border-(--lg-border)">
            <div className="min-w-0 flex-1 space-y-1">
              <CardTitle className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("marginTitle")}</span>
              </CardTitle>
              <p className="text-xs text-(--lg-ink-secondary)">{t("marginSubtitle")}</p>
            </div>

            {availableCurrencies.length > 0 ? (
              <div className="max-w-full overflow-x-auto">
                <Tabs value={activeCurrency} onValueChange={onSelectCurrency}>
                  <TabsList className="flex-wrap">
                    {availableCurrencies.map((code) => (
                      <TabsTrigger key={code} value={code} className="tabular-data px-2.5 text-xs">
                        {code}
                      </TabsTrigger>
                    ))}
                  </TabsList>
                </Tabs>
              </div>
            ) : null}
          </CardHeader>
          <CardContent className="space-y-3 pt-4">
            {marginOption ? (
              <>
                <LoamGridChart
                  option={marginOption}
                  height={260}
                  ariaLabel={t("marginAriaLabel")}
                />
                {hasMissingMargin ? (
                  <InlineAlert variant="warning">{t("missingMarginNote")}</InlineAlert>
                ) : null}
              </>
            ) : (
              <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-4 py-6 text-xs text-(--lg-ink-secondary)">
                {t("noCurrencyData")}
              </div>
            )}
          </CardContent>
        </Card>

        {/* 3. Canopy Vigor & Water Input Chart */}
        <Card className="min-w-0 max-w-full overflow-hidden xl:col-span-2">
          <CardHeader className="border-b border-(--lg-border)">
            <div className="space-y-1">
              <CardTitle className="flex items-center gap-2">
                <Droplets className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("canopyWaterTitle")}</span>
              </CardTitle>
              <p className="text-xs text-(--lg-ink-secondary)">{t("canopyWaterSubtitle")}</p>
            </div>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4">
            <LoamGridChart
              option={canopyOption}
              height={260}
              ariaLabel={t("canopyWaterAriaLabel")}
            />
            <p className="text-[11px] text-(--lg-ink-muted)">{t("copernicusNote")}</p>
          </CardContent>
        </Card>
      </div>
    </section>
  );
}
