// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import dynamic from "next/dynamic";
import type { FarmLivingMapProps } from "./FarmLivingMap";

export const FarmLivingMapDynamic = dynamic<FarmLivingMapProps>(
  () => import("./FarmLivingMap").then((mod) => mod.FarmLivingMap),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full w-full items-center justify-center bg-(--lg-canvas)">
        <div className="h-8 w-44 animate-pulse rounded-[8px] bg-(--lg-surface-muted)" />
      </div>
    ),
  },
);
