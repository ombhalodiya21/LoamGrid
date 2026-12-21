// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useParams } from "next/navigation";
import { LivingMapWorkspace } from "@/components/parcels/LivingMapWorkspace";

export default function ParcelMapPage() {
  const params = useParams<{ parcelId: string }>();
  const parcelId = typeof params?.parcelId === "string" ? params.parcelId : "";
  return (
    <LivingMapWorkspace
      initialParcelId={parcelId}
      defaultSidebarCollapsed
      showDeepLinkMapButton={false}
    />
  );
}
