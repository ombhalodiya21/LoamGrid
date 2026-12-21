// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useParams } from "next/navigation";
import { LivingMapWorkspace } from "@/components/parcels/LivingMapWorkspace";

export default function FarmDetailPage() {
  const params = useParams<{ farmId: string }>();
  const farmId = typeof params?.farmId === "string" ? params.farmId : "";
  return <LivingMapWorkspace farmId={farmId} />;
}
