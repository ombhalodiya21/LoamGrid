// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type { components } from "./generated";

/** Generated OpenAPI schema types imported directly from packages/contracts/openapi.json. */
export type DataKind = components["schemas"]["DataKind"];
export type ErrorDetail = components["schemas"]["ErrorDetail"];
export type ErrorEnvelope = components["schemas"]["ErrorEnvelope"];
export type HealthResponse = components["schemas"]["HealthResponse"];
export type MethodologyFormula = components["schemas"]["MethodologyFormula"];
export type MethodologyResponse = components["schemas"]["MethodologyResponse"];
export type DatasetAttribution = components["schemas"]["DatasetAttribution"];

/** Canonical 6 epistemic badge states from docs/PROVENANCE_CONTRACT.md. */
export type EpistemicBadgeState =
  | "ESTIMATED"
  | "MEASURED"
  | "SYNTHETIC"
  | "PROVISIONAL"
  | "INSUFFICIENT_INPUTS"
  | "UNAVAILABLE";

/** EpistemicBadge plus alert chip state used for actionable threshold flags. */
export type EpistemicBadgeVariant = EpistemicBadgeState | "INSPECT";

export interface ObservedTimeRange {
  start: string;
  end: string;
}

export interface UncertaintyBounds {
  lower: number;
  upper: number;
}

export interface UncertaintySpec {
  metric: string | null;
  value: number | UncertaintyBounds | null;
  unit: string | null;
  valid_pixel_fraction: number | null;
  missing_days: number | null;
  notes: string | null;
}

export interface ProvenanceEnvelope {
  data_kind: DataKind;
  epistemic_badge: EpistemicBadgeState;
  source_name: string;
  source_identifier: string;
  source_citation: string;
  retrieved_at: string;
  observed_at: string | ObservedTimeRange;
  method_name: string;
  method_version: string;
  spatial_resolution_m: number | null;
  resampling_method: string | null;
  uncertainty: UncertaintySpec;
  assumptions: string[];
  missing_inputs: string[];
  advisory_boundary_note: string;
}

export type AsyncJobStatus = "queued" | "running" | "succeeded" | "failed" | "dead_letter";
