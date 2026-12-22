// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";

export interface MapNoticeCardProps {
  title: string;
  body: string;
  reloadLabel?: string;
  onReload?: () => void;
  testId?: string;
}

export function MapNoticeCard({
  title,
  body,
  reloadLabel,
  onReload,
  testId = "map-error-fallback",
}: MapNoticeCardProps) {
  return (
    <div
      data-testid={testId}
      role="status"
      className="flex h-full w-full flex-col items-center justify-center bg-(--lg-canvas) px-6 text-center"
    >
      <div className="max-w-md rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-5 text-left">
        <div className="flex items-start gap-2.5">
          <AlertTriangle
            className="mt-0.5 h-4 w-4 shrink-0 text-(--lg-pine)"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <div className="min-w-0 flex-1 space-y-1.5">
            <h2 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {title}
            </h2>
            <p className="text-xs leading-relaxed text-(--lg-ink-secondary)">{body}</p>
            {onReload && reloadLabel ? (
              <div className="pt-1.5">
                <Button variant="secondary" size="sm" onClick={onReload}>
                  <RotateCcw className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  {reloadLabel}
                </Button>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

function MapErrorFallbackInner({ onRetry }: { onRetry: () => void }) {
  const tm = useTranslations("map");
  return (
    <MapNoticeCard
      title={tm("mapErrorTitle")}
      body={tm("mapErrorBody")}
      reloadLabel={tm("reloadMapAction")}
      onReload={onRetry}
      testId="map-error-boundary-fallback"
    />
  );
}

export interface MapErrorBoundaryProps {
  children: React.ReactNode;
  resetKey?: string | number;
  onReset?: () => void;
}

interface MapErrorBoundaryState {
  hasError: boolean;
}

export class MapErrorBoundary extends React.Component<
  MapErrorBoundaryProps,
  MapErrorBoundaryState
> {
  constructor(props: MapErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): MapErrorBoundaryState {
    return { hasError: true };
  }

  override componentDidUpdate(prevProps: MapErrorBoundaryProps): void {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false });
    }
  }

  override componentDidCatch(): void {
    // Handled gracefully by daylight fallback notice; sidebar & forms remain active.
  }

  private handleReset = () => {
    this.setState({ hasError: false });
    this.props.onReset?.();
  };

  override render(): React.ReactNode {
    if (this.state.hasError) {
      return <MapErrorFallbackInner onRetry={this.handleReset} />;
    }
    return this.props.children;
  }
}
