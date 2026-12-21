// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { z } from "zod";

const ClientEnvSchema = z.object({
  NEXT_PUBLIC_API_BASE_URL: z.string().url().default("http://localhost:8000"),
  NEXT_PUBLIC_PMTILES_URL: z.string().optional(),
  NEXT_PUBLIC_VECTOR_STYLE_URL: z
    .string()
    .url()
    .default("https://tiles.openfreemap.org/styles/positron"),
  NEXT_PUBLIC_SATELLITE_TILES_URL: z
    .string()
    .min(1)
    .default(
      "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg",
    ),
});

export const clientEnv = ClientEnvSchema.parse({
  NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000",
  NEXT_PUBLIC_PMTILES_URL: process.env.NEXT_PUBLIC_PMTILES_URL || undefined,
  NEXT_PUBLIC_VECTOR_STYLE_URL:
    process.env.NEXT_PUBLIC_VECTOR_STYLE_URL ||
    "https://tiles.openfreemap.org/styles/positron",
  NEXT_PUBLIC_SATELLITE_TILES_URL:
    process.env.NEXT_PUBLIC_SATELLITE_TILES_URL ||
    "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg",
});
