// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type { ComposeOption } from "echarts/core";
import type {
  BarSeriesOption,
  CustomSeriesOption,
  LineSeriesOption,
  ScatterSeriesOption,
} from "echarts/charts";
import type {
  GridComponentOption,
  LegendComponentOption,
  TooltipComponentOption,
} from "echarts/components";

export type LoamGridChartOption = ComposeOption<
  | LineSeriesOption
  | BarSeriesOption
  | ScatterSeriesOption
  | CustomSeriesOption
  | GridComponentOption
  | TooltipComponentOption
  | LegendComponentOption
>;

function escapeHtml(raw: string): string {
  return raw
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export const LOAMGRID_ECHARTS_BASE_OPTION: Pick<
  LoamGridChartOption,
  "backgroundColor" | "textStyle" | "grid" | "tooltip" | "legend"
> = {
  backgroundColor: "#FFFFFF",
  textStyle: {
    color: "#141C16",
    fontFamily: '"Inter", system-ui, sans-serif',
    fontSize: 12,
  },
  grid: {
    top: 64,
    right: 20,
    bottom: 24,
    left: 16,
    containLabel: true,
  },
  tooltip: {
    trigger: "axis",
    confine: true,
    extraCssText: "max-width: calc(100vw - 32px); white-space: normal;",
    backgroundColor: "#FFFFFF",
    borderColor: "#E2E5DD",
    borderWidth: 1,
    textStyle: {
      color: "#141C16",
      fontFamily: '"JetBrains Mono", ui-monospace, monospace',
      fontSize: 12,
    },
    formatter: (params: unknown) => {
      const items = Array.isArray(params) ? params : [params];
      if (items.length === 0) return "";
      const first = items[0] as { axisValueLabel?: string; name?: string };
      const header = escapeHtml(String(first.axisValueLabel ?? first.name ?? ""));
      const rows = items.map((raw) => {
        const item = raw as {
          seriesName?: string;
          value?: unknown;
          color?: string;
          borderColor?: string;
        };
        const isHollow = item.color === "#FFFFFF" && Boolean(item.borderColor);
        const swatchColor = escapeHtml(
          String(isHollow ? item.borderColor : (item.color ?? "#4A554E")),
        );
        const swatchStyle = isHollow
          ? `display:inline-block;width:8px;height:8px;border-radius:9999px;background:#FFFFFF;border:2px solid ${swatchColor};margin-right:6px;vertical-align:middle;flex-shrink:0;`
          : `display:inline-block;width:8px;height:8px;border-radius:9999px;background:${swatchColor};margin-right:6px;vertical-align:middle;flex-shrink:0;`;
        const numericVal =
          typeof item.value === "number" ? item.value : Number(item.value);
        const val =
          item.value === null || item.value === undefined || Number.isNaN(numericVal)
            ? "—"
            : escapeHtml(String(item.value));
        const seriesName = escapeHtml(String(item.seriesName ?? ""));
        return `<div style="display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin-top:4px;"><span style="min-width:0;word-break:break-word;"><span style="${swatchStyle}"></span>${seriesName}</span><span style="font-weight:600;flex-shrink:0;">${val}</span></div>`;
      });
      return `<div style="font-size:12px;line-height:1.4;max-width:100%;"><div style="font-weight:600;margin-bottom:4px;color:#141C16;">${header}</div>${rows.join("")}</div>`;
    },
  },
  legend: {
    top: 2,
    left: 0,
    itemGap: 14,
    textStyle: {
      color: "#4A554E",
      fontSize: 12,
    },
  },
};

export const LOAMGRID_AXIS_THEME = {
  axisLine: { lineStyle: { color: "#E2E5DD" } },
  axisTick: { lineStyle: { color: "#CDD4C7" } },
  axisLabel: {
    color: "#4A554E",
    fontFamily: '"JetBrains Mono", ui-monospace, monospace',
    fontSize: 11,
  },
  splitLine: {
    lineStyle: {
      color: "#E2E5DD",
      type: "dashed" as const,
    },
  },
};

export interface SeriesBuilderInput {
  name: string;
  data: Array<number | null>;
}

/** Modeled / estimated series: dashed slate line + hollow circle markers. */
export function modeledLineSeries({ name, data }: SeriesBuilderInput): LineSeriesOption {
  return {
    name,
    type: "line",
    data,
    connectNulls: false,
    symbol: "circle",
    symbolSize: 7,
    lineStyle: {
      color: "#475569",
      width: 2,
      type: "dashed",
    },
    itemStyle: {
      color: "#FFFFFF",
      borderColor: "#475569",
      borderWidth: 2,
    },
  };
}

/** Physical lab or sensor measured series: solid Field Pine line + filled circle markers. */
export function measuredLineSeries({ name, data }: SeriesBuilderInput): LineSeriesOption {
  return {
    name,
    type: "line",
    data,
    connectNulls: false,
    symbol: "circle",
    symbolSize: 7,
    lineStyle: {
      color: "#155734",
      width: 2.2,
      type: "solid",
    },
    itemStyle: {
      color: "#155734",
      borderColor: "#155734",
      borderWidth: 1,
    },
  };
}

/** Synthetic simulator series: dotted violet line + hollow diamond markers. */
export function syntheticLineSeries({ name, data }: SeriesBuilderInput): LineSeriesOption {
  return {
    name,
    type: "line",
    data,
    connectNulls: false,
    symbol: "diamond",
    symbolSize: 7,
    lineStyle: {
      color: "#6D4CAE",
      width: 2,
      type: "dotted",
    },
    itemStyle: {
      color: "#FFFFFF",
      borderColor: "#6D4CAE",
      borderWidth: 2,
    },
  };
}
