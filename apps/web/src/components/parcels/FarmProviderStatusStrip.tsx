// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { apiClient, type ProviderCircuitStatusItem } from "@/lib/api/client";
import { useOptionalAuth } from "@/lib/auth/auth-context";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface FarmProviderStatusStripProps {
  className?: string;
}

export function FarmProviderStatusStrip({ className }: FarmProviderStatusStripProps) {
  const t = useTranslations("providers");
  const auth = useOptionalAuth();
  const isAuthenticated = auth === null || (auth.status === "authenticated" && Boolean(auth.accessToken));
  const [openProviders, setOpenProviders] = React.useState<ProviderCircuitStatusItem[]>([]);

  React.useEffect(() => {
    if (!isAuthenticated) {
      return;
    }
    let cancelled = false;
    void apiClient
      .GET("/api/v1/providers/status")
      .then((res) => {
        if (cancelled) return;
        if (res.data && Array.isArray(res.data.items)) {
          setOpenProviders(res.data.items.filter((item) => item.state === "open"));
        }
      })
      .catch(() => {
        // Non-blocking diagnostic banner; ignore transient lookup failures.
      });
    return () => {
      cancelled = true;
    };
  }, [isAuthenticated]);

  if (openProviders.length === 0) {
    return null;
  }

  const providerLabels = openProviders
    .map((item) => {
      if (
        item.provider === "open_meteo" ||
        item.provider === "nasa_power" ||
        item.provider === "soilgrids" ||
        item.provider === "planetary_computer"
      ) {
        return t(`names.${item.provider}`);
      }
      return item.provider;
    })
    .join(", ");

  return (
    <InlineAlert
      variant="warning"
      title={t("degradedBannerTitle")}
      className={className}
    >
      {t("degradedBannerBody", { providers: providerLabels })}
    </InlineAlert>
  );
}
