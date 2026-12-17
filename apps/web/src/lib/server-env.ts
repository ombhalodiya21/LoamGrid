// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import "server-only";
import { z } from "zod";

const ServerEnvSchema = z.object({
  API_INTERNAL_URL: z.string().url().optional(),
  NEXT_PUBLIC_API_BASE_URL: z.string().url().default("http://localhost:8000"),
});

const parsed = ServerEnvSchema.parse({
  API_INTERNAL_URL: process.env.API_INTERNAL_URL || undefined,
  NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000",
});

export const serverEnv = {
  apiBaseUrl: parsed.API_INTERNAL_URL ?? parsed.NEXT_PUBLIC_API_BASE_URL,
};
