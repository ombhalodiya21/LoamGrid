// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import type { FarmRole } from "@/lib/api/client";
import { useOptionalFarms } from "@/lib/workspace/farm-context";

/**
 * Frontend capability flags mirroring `apps/api/src/loamgrid_api/dependencies/farms.py`
 * (`FarmPermission` / `PERMISSION_ROLES`) 1-to-1.
 */
export interface FarmPermissions {
  canRead: boolean;
  canTriggerAnalysis: boolean;
  canExport: boolean;
  canWriteOperations: boolean;
  canWriteParcels: boolean;
  canManageFarm: boolean;
}

const EMPTY_PERMISSIONS: FarmPermissions = {
  canRead: false,
  canTriggerAnalysis: false,
  canExport: false,
  canWriteOperations: false,
  canWriteParcels: false,
  canManageFarm: false,
};

const ROLE_PERMISSION_MAP: Record<FarmRole, FarmPermissions> = {
  admin: {
    canRead: true,
    canTriggerAnalysis: true,
    canExport: true,
    canWriteOperations: true,
    canWriteParcels: true,
    canManageFarm: true,
  },
  farmer: {
    canRead: true,
    canTriggerAnalysis: true,
    canExport: true,
    canWriteOperations: true,
    canWriteParcels: true,
    canManageFarm: false,
  },
  agronomist: {
    canRead: true,
    canTriggerAnalysis: true,
    canExport: true,
    canWriteOperations: true,
    canWriteParcels: false,
    canManageFarm: false,
  },
  researcher: {
    canRead: true,
    canTriggerAnalysis: true,
    canExport: true,
    canWriteOperations: false,
    canWriteParcels: false,
    canManageFarm: false,
  },
};

export function getFarmPermissions(role: FarmRole | null | undefined): FarmPermissions {
  if (!role) {
    return EMPTY_PERMISSIONS;
  }
  return ROLE_PERMISSION_MAP[role] ?? EMPTY_PERMISSIONS;
}

export function useFarmPermissions(overrideRole?: FarmRole | null): FarmPermissions {
  const farmCtx = useOptionalFarms();
  const resolvedRole = overrideRole !== undefined ? overrideRole : (farmCtx?.activeFarm?.my_role ?? null);
  return React.useMemo(() => getFarmPermissions(resolvedRole), [resolvedRole]);
}
