// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import type {
  ParcelSensorsResponse,
  SensorMetricCode,
  SensorReadingItem,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  measuredLineSeries,
  syntheticLineSeries,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { convertDepthMm, convertTempC } from "@/lib/utils";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";

export interface TelemetryChartCardProps {
  sensors: ParcelSensorsResponse;
  preferredUnits: PreferredUnitSystem;
}

const CHART_METRICS: readonly SensorMetricCode[] = [
  "soil_moisture_pct",
  "soil_temp_c",
  "soil_ec_ds_m",
  "rainfall_mm",
  "air_temp_c",
  "air_rh_pct",
  "battery_pct",
];

function convertDisplayValue(
  metric: SensorMetricCode,
  siValue: number,
  units: PreferredUnitSystem,
): number {
  if (metric === "soil_temp_c" || metric === "air_temp_c") {
    return Number(convertTempC(siValue, units).toFixed(2));
  }
  if (metric === "rainfall_mm") {
    return Number(convertDepthMm(siValue, units).toFixed(2));
  }
  return Number(siValue.toFixed(3));
}

function resolveAxisUnitLabel(metric: SensorMetricCode, units: PreferredUnitSystem): string {
  if (metric === "soil_temp_c" || metric === "air_temp_c") {
    return units === "imperial" ? "°F" : "°C";
  }
  if (metric === "rainfall_mm") {
    return units === "imperial" ? "in" : "mm";
  }
  if (metric === "soil_ec_ds_m") return "dS/m";
  return "%";
}

function aggregateByTimestamp(
  readings: SensorReadingItem[],
  metric: SensorMetricCode,
  units: PreferredUnitSystem,
): Map<string, number> {
  const map = new Map<string, number>();
  for (const row of readings) {
    if (row.metric_code !== metric) continue;
    map.set(row.observed_at, convertDisplayValue(metric, row.value, units));
  }
  return map;
}

export function TelemetryChartCard({
  sensors,
  preferredUnits,
}: TelemetryChartCardProps) {
  const tt = useTranslations("telemetry");
  const [selectedMetric, setSelectedMetric] =
    React.useState<SensorMetricCode>("soil_moisture_pct");

  const observedReadings = React.useMemo(
    () => sensors.observed_series.data.readings ?? [],
    [sensors.observed_series.data.readings],
  );
  const simulatedReadings = React.useMemo(
    () => sensors.simulated_series.data.readings ?? [],
    [sensors.simulated_series.data.readings],
  );

  const { timestamps, observedPoints, simulatedPoints } = React.useMemo(() => {
    const obsMap = aggregateByTimestamp(observedReadings, selectedMetric, preferredUnits);
    const simMap = aggregateByTimestamp(simulatedReadings, selectedMetric, preferredUnits);

    const allTimes = Array.from(new Set([...obsMap.keys(), ...simMap.keys()])).sort(
      (a, b) => Date.parse(a) - Date.parse(b),
    );
    return {
      timestamps: allTimes,
      observedPoints: allTimes.map((ts) => obsMap.get(ts) ?? null),
      simulatedPoints: allTimes.map((ts) => simMap.get(ts) ?? null),
    };
  }, [observedReadings, simulatedReadings, selectedMetric, preferredUnits]);

  const hasObserved = observedPoints.some((v) => v !== null);
  const hasSimulated = simulatedPoints.some((v) => v !== null);

  const chartOption = React.useMemo<LoamGridChartOption>(() => {
    const labels = timestamps.map((ts) => ts.slice(5, 16).replace("T", " "));
    const series = [];
    if (hasObserved) {
      series.push(
        measuredLineSeries({
          name: tt("seriesObserved"),
          data: observedPoints,
        }),
      );
    }
    if (hasSimulated) {
      series.push(
        syntheticLineSeries({
          name: tt("seriesSimulated"),
          data: simulatedPoints,
        }),
      );
    }
    return {
      xAxis: {
        type: "category",
        data: labels,
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: resolveAxisUnitLabel(selectedMetric, preferredUnits),
        nameTextStyle: {
          color: "#4A554E",
          fontFamily: '"JetBrains Mono", ui-monospace, monospace',
          fontSize: 11,
        },
        ...LOAMGRID_AXIS_THEME,
      },
      series,
    };
  }, [
    timestamps,
    hasObserved,
    hasSimulated,
    observedPoints,
    simulatedPoints,
    selectedMetric,
    preferredUnits,
    tt,
  ]);

  const observedProv = React.useMemo(
    () => normalizeProvenance(sensors.observed_series.provenance),
    [sensors.observed_series.provenance],
  );
  const simulatedProv = React.useMemo(
    () => normalizeProvenance(sensors.simulated_series.provenance),
    [sensors.simulated_series.provenance],
  );

  return (
    <div className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
      <div className="space-y-3 p-3.5 text-xs">
        <div>
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {tt("chartTitle")}
          </h3>
          <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{tt("chartSubtitle")}</p>
        </div>

        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label={tt("metricLabel")}>
          {CHART_METRICS.map((code) => (
            <button
              key={code}
              type="button"
              role="tab"
              aria-selected={selectedMetric === code}
              onClick={() => setSelectedMetric(code)}
              className={
                selectedMetric === code
                  ? "rounded-[8px] border border-(--lg-pine) bg-(--lg-pine-soft) px-2.5 py-1 text-[11px] font-semibold text-(--lg-pine)"
                  : "rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 py-1 text-[11px] font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
              }
            >
              {tt(`metrics.${code}`)}
            </button>
          ))}
        </div>

        {!hasObserved && !hasSimulated ? (
          <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-(--lg-ink-secondary)">
            {tt("emptyChart")}
          </div>
        ) : (
          <LoamGridChart
            option={chartOption}
            height={250}
            ariaLabel={tt("chartAriaLabel")}
          />
        )}
      </div>

      {/* Strictly separated MEASURED and SYNTHETIC provenance footers */}
      <ProvenanceStrip provenance={observedProv} />
      <ProvenanceStrip provenance={simulatedProv} />
    </div>
  );
}
