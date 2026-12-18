// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as echarts from "echarts";
import type { EChartsOption } from "echarts";
import { LOAMGRID_ECHARTS_BASE_OPTION } from "@/lib/charts/loamgrid-echarts-theme";
import { cn } from "@/lib/utils";

export interface LoamGridChartProps {
  option: EChartsOption;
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

  React.useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    setContainerWidth(el.clientWidth || 800);
    const chart = echarts.init(el, undefined, { renderer: "svg" });
    instanceRef.current = chart;

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver((entries) => {
            const width = entries[0]?.contentRect.width ?? el.clientWidth;
            if (width > 0) {
              setContainerWidth(width);
            }
            chart.resize();
          })
        : null;

    observer?.observe(el);

    return () => {
      observer?.disconnect();
      chart.dispose();
      instanceRef.current = null;
    };
  }, []);

  const responsiveGridTop = React.useMemo(() => {
    if (containerWidth < 520) return 112;
    if (containerWidth < 820) return 86;
    return 64;
  }, [containerWidth]);

  const effectiveHeight = containerWidth < 520 ? height + 44 : height;

  React.useEffect(() => {
    const chart = instanceRef.current;
    if (!chart) return;

    const baseGrid =
      typeof LOAMGRID_ECHARTS_BASE_OPTION.grid === "object" &&
      !Array.isArray(LOAMGRID_ECHARTS_BASE_OPTION.grid)
        ? LOAMGRID_ECHARTS_BASE_OPTION.grid
        : {};
    const customGrid =
      typeof option.grid === "object" && !Array.isArray(option.grid)
        ? option.grid
        : {};

    chart.setOption(
      {
        ...LOAMGRID_ECHARTS_BASE_OPTION,
        ...option,
        grid: {
          ...baseGrid,
          top: responsiveGridTop,
          ...customGrid,
        },
        tooltip: {
          ...LOAMGRID_ECHARTS_BASE_OPTION.tooltip,
          ...(typeof option.tooltip === "object" && !Array.isArray(option.tooltip)
            ? option.tooltip
            : {}),
        },
      },
      { notMerge: true },
    );
    chart.resize();
  }, [option, responsiveGridTop, effectiveHeight]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={ariaLabel}
      style={{ height: `${effectiveHeight}px` }}
      className={cn(
        "w-full rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-surface)] p-2",
        className,
      )}
    />
  );
}
