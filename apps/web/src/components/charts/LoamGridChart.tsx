// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as echarts from "echarts/core";
import { BarChart, CustomChart, LineChart, ScatterChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import {
  LOAMGRID_ECHARTS_BASE_OPTION,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { cn } from "@/lib/utils";

echarts.use([
  LineChart,
  BarChart,
  ScatterChart,
  CustomChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  CanvasRenderer,
]);

export interface LoamGridChartProps {
  option: LoamGridChartOption;
  height?: number;
  ariaLabel: string;
  className?: string;
}

export function LoamGridChart({
  option,
  height = 280,
  ariaLabel,
  className,
}: LoamGridChartProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const instanceRef = React.useRef<echarts.ECharts | null>(null);
  const [containerWidth, setContainerWidth] = React.useState<number>(800);

  const responsiveGridTop = React.useMemo(() => {
    if (containerWidth < 520) return 118;
    if (containerWidth < 820) return 86;
    return 64;
  }, [containerWidth]);

  const effectiveHeight = containerWidth < 520 ? height + 48 : height;

  const mergedOption = React.useMemo<LoamGridChartOption>(() => {
    const baseGrid =
      typeof LOAMGRID_ECHARTS_BASE_OPTION.grid === "object" &&
      !Array.isArray(LOAMGRID_ECHARTS_BASE_OPTION.grid)
        ? LOAMGRID_ECHARTS_BASE_OPTION.grid
        : {};
    const customGrid =
      typeof option.grid === "object" && !Array.isArray(option.grid)
        ? option.grid
        : {};
    const baseLegend =
      typeof LOAMGRID_ECHARTS_BASE_OPTION.legend === "object" &&
      !Array.isArray(LOAMGRID_ECHARTS_BASE_OPTION.legend)
        ? LOAMGRID_ECHARTS_BASE_OPTION.legend
        : {};
    const customLegend =
      typeof option.legend === "object" && !Array.isArray(option.legend)
        ? option.legend
        : {};

    return {
      ...LOAMGRID_ECHARTS_BASE_OPTION,
      ...option,
      legend: {
        ...baseLegend,
        itemGap: containerWidth < 520 ? 10 : 14,
        itemWidth: containerWidth < 520 ? 14 : 20,
        textStyle: {
          color: "#4A554E",
          fontSize: containerWidth < 520 ? 11 : 12,
        },
        ...customLegend,
      },
      grid: {
        ...baseGrid,
        top: responsiveGridTop,
        left: containerWidth < 520 ? 10 : 16,
        right: containerWidth < 520 ? 12 : 20,
        containLabel: true,
        ...customGrid,
      },
      tooltip: {
        ...LOAMGRID_ECHARTS_BASE_OPTION.tooltip,
        ...(typeof option.tooltip === "object" && !Array.isArray(option.tooltip)
          ? option.tooltip
          : {}),
      },
    };
  }, [option, responsiveGridTop, containerWidth]);

  const latestOptionRef = React.useRef<LoamGridChartOption>(mergedOption);

  React.useEffect(() => {
    latestOptionRef.current = mergedOption;
  }, [mergedOption]);

  React.useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const ensureChartReady = (width: number, chartHeight: number) => {
      if (width <= 0 || chartHeight <= 0) {
        return;
      }
      if (!instanceRef.current) {
        const chart = echarts.init(el, undefined, { renderer: "canvas" });
        instanceRef.current = chart;
        chart.setOption(latestOptionRef.current, { notMerge: true });
      } else {
        instanceRef.current.resize();
      }
    };

    if (el.clientWidth > 0 && el.clientHeight > 0) {
      setContainerWidth(el.clientWidth);
      ensureChartReady(el.clientWidth, el.clientHeight);
    }

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver((entries) => {
            const rect = entries[0]?.contentRect;
            const width = rect?.width ?? el.clientWidth;
            const currentHeight = rect?.height ?? el.clientHeight;
            if (width <= 0 || currentHeight <= 0) {
              return;
            }
            setContainerWidth((prev) => (prev === width ? prev : width));
            ensureChartReady(width, currentHeight);
          })
        : null;

    observer?.observe(el);

    return () => {
      observer?.disconnect();
      if (instanceRef.current) {
        instanceRef.current.dispose();
        instanceRef.current = null;
      }
    };
  }, []);

  React.useEffect(() => {
    const el = containerRef.current;
    const chart = instanceRef.current;
    if (!el || !chart) return;
    if (el.clientWidth <= 0 || el.clientHeight <= 0) return;

    chart.setOption(mergedOption, { notMerge: true });
    chart.resize();
  }, [mergedOption, effectiveHeight]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={ariaLabel}
      style={{ height: `${effectiveHeight}px` }}
      className={cn(
        "w-full min-w-0 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) p-2",
        className,
      )}
    />
  );
}
