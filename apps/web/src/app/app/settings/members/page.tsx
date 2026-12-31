// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { MailPlus, Plus, ShieldAlert, ShieldCheck, Trash2, UserCheck, UserMinus } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type BenchmarkOptInResponse,
  type ErrorEnvelope,
  type FarmInvitationSummary,
  type FarmMemberSummary,
  type FarmQuotaStatusResponse,
  type FarmRole,
  type FarmSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { useFarms } from "@/lib/workspace/farm-context";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import {
  COUNTRY_OPTIONS,
  FARM_ROLE_ORDER,
  getSupportedTimezones,
} from "@/lib/workspace/constants";
import { CreateFarmDialog } from "@/components/workspace/CreateFarmDialog";
import { QuotaUsageCard } from "@/components/workspace/QuotaUsageCard";
import { SettingsSubNav } from "@/components/workspace/SettingsSubNav";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { formatUtcTimestamp } from "@/lib/utils";

type PendingConfirm =
  | { kind: "role"; member: FarmMemberSummary; nextRole: FarmRole }
  | { kind: "remove"; member: FarmMemberSummary; isSelf: boolean }
  | { kind: "transfer"; member: FarmMemberSummary }
  | { kind: "revoke"; invitation: FarmInvitationSummary }
  | { kind: "archive"; farm: FarmSummary };

interface MembersSnapshot {
  status: DataPanelStatus;
  farm: FarmSummary | null;
  members: FarmMemberSummary[];
  invitations: FarmInvitationSummary[];
  quotas: FarmQuotaStatusResponse | null;
  benchmarkOptIn: BenchmarkOptInResponse | null;
  error: string | null;
  requestId: string | null;
}

async function fetchMembersSnapshot(
  targetFarmId: string,
  fallbackError: string,
): Promise<MembersSnapshot> {
  try {
    const [farmRes, membersRes, quotaRes, optInRes] = await Promise.all([
      apiClient.GET("/api/v1/farms/{farm_id}", {
        params: { path: { farm_id: targetFarmId } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/members", {
        params: { path: { farm_id: targetFarmId }, query: { limit: 100, offset: 0 } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/quotas", {
        params: { path: { farm_id: targetFarmId } },
      }),
      apiClient
        .GET("/api/v1/farms/{farm_id}/benchmark-opt-in", {
          params: { path: { farm_id: targetFarmId } },
        })
        .catch(() => ({ data: undefined })),
    ]);

    if (!farmRes.data || !membersRes.data || !quotaRes.data) {
      const errPayload = farmRes.error ?? membersRes.error ?? quotaRes.error;
      const errObj = errPayload as Partial<ErrorEnvelope> | undefined;
      return {
        status: "error",
        farm: null,
        members: [],
        invitations: [],
        quotas: null,
        benchmarkOptIn: null,
        error: extractErrorMessage(errPayload, fallbackError),
        requestId: errObj?.error?.request_id ?? null,
      };
    }

    let invitations: FarmInvitationSummary[] = [];
    if (farmRes.data.my_role === "admin") {
      const invRes = await apiClient.GET("/api/v1/farms/{farm_id}/invitations", {
        params: { path: { farm_id: targetFarmId }, query: { limit: 100, offset: 0 } },
      });
      invitations = invRes.data ? invRes.data.items : [];
    }

    return {
      status: "ready",
      farm: farmRes.data,
      members: membersRes.data.items,
      invitations,
      quotas: quotaRes.data,
      benchmarkOptIn: optInRes.data ?? null,
      error: null,
      requestId: null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      farm: null,
      members: [],
      invitations: [],
      quotas: null,
      benchmarkOptIn: null,
      error: extractErrorMessage(err, fallbackError),
      requestId: null,
    };
  }
}

function MembersSettingsInner() {
  const tm = useTranslations("members");
  const tf = useTranslations("farms");
  const tb = useTranslations("benchmarks");
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user } = useAuth();
  const {
    farms,
    activeFarmId,
    isLoading: farmsLoading,
    selectFarm,
    refreshFarms,
  } = useFarms();

  const queryFarmId = searchParams?.get("farmId")?.trim() ?? "";
  const managedFarmId = React.useMemo(() => {
    if (queryFarmId && farms.some((f) => f.id === queryFarmId)) {
      return queryFarmId;
    }
    return activeFarmId;
  }, [queryFarmId, farms, activeFarmId]);

  const [createOpen, setCreateOpen] = React.useState(false);

  const [loadStatus, setLoadStatus] = React.useState<DataPanelStatus>("loading");
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);

  const [farm, setFarm] = React.useState<FarmSummary | null>(null);
  const [members, setMembers] = React.useState<FarmMemberSummary[]>([]);
  const [invitations, setInvitations] = React.useState<FarmInvitationSummary[]>([]);
  const [quotas, setQuotas] = React.useState<FarmQuotaStatusResponse | null>(null);
  const [benchmarkOptIn, setBenchmarkOptIn] = React.useState<BenchmarkOptInResponse | null>(null);

  const [inviteEmail, setInviteEmail] = React.useState("");
  const [inviteRole, setInviteRole] = React.useState<FarmRole>("agronomist");
  const [inviting, setInviting] = React.useState(false);
  const [inviteSuccess, setInviteSuccess] = React.useState<string | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const allTimezones = React.useMemo(() => getSupportedTimezones(), []);
  const [editName, setEditName] = React.useState("");
  const [editCountry, setEditCountry] = React.useState("US");
  const [editTimezone, setEditTimezone] = React.useState("UTC");
  const [savingFarm, setSavingFarm] = React.useState(false);
  const [farmSavedMsg, setFarmSavedMsg] = React.useState<string | null>(null);

  const [confirmState, setConfirmState] = React.useState<PendingConfirm | null>(null);
  const [confirmLoading, setConfirmLoading] = React.useState(false);

  const fallbackError = tm("actionErrorFallback");

  const applyMembersSnapshot = React.useCallback((snapshot: MembersSnapshot) => {
    setLoadStatus(snapshot.status);
    setLoadError(snapshot.error);
    setRequestId(snapshot.requestId);
    setFarm(snapshot.farm);
    setMembers(snapshot.members);
    setInvitations(snapshot.invitations);
    setQuotas(snapshot.quotas);
    setBenchmarkOptIn(snapshot.benchmarkOptIn);
    if (snapshot.farm) {
      setEditName(snapshot.farm.name);
      setEditCountry(snapshot.farm.country_code);
      setEditTimezone(snapshot.farm.timezone);
    }
  }, []);

  const loadFarmWorkspaceData = React.useCallback(
    async (targetFarmId: string) => {
      setLoadStatus("loading");
      setLoadError(null);
      setRequestId(null);
      setActionError(null);
      const snapshot = await fetchMembersSnapshot(targetFarmId, fallbackError);
      applyMembersSnapshot(snapshot);
    },
    [fallbackError, applyMembersSnapshot],
  );

  React.useEffect(() => {
    if (farmsLoading || !managedFarmId) {
      return;
    }
    let cancelled = false;
    void fetchMembersSnapshot(managedFarmId, fallbackError).then((snapshot) => {
      if (!cancelled) {
        applyMembersSnapshot(snapshot);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [farmsLoading, managedFarmId, fallbackError, applyMembersSnapshot]);

  const { canManageFarm: isAdmin } = useFarmPermissions(farm?.my_role ?? null);
  const isOwner = farm !== null && farm.owner_user_id === user?.id;
  const activeAdminCount = React.useMemo(
    () => members.filter((m) => m.role === "admin" && m.status === "active").length,
    [members],
  );

  async function handleInviteSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!farm) return;
    setActionError(null);
    setInviteSuccess(null);
    setInviting(true);

    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/invitations", {
        params: { path: { farm_id: farm.id } },
        body: { email: inviteEmail.trim(), role: inviteRole },
      });
      if (res.data) {
        setInviteSuccess(tm("inviteSuccessMessage", { email: res.data.invited_email }));
        setInviteEmail("");
        await loadFarmWorkspaceData(farm.id);
        return;
      }
      setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, tm("actionErrorFallback")));
    } finally {
      setInviting(false);
    }
  }

  async function handleSaveFarmSettings(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!farm) return;
    setActionError(null);
    setFarmSavedMsg(null);
    setSavingFarm(true);

    try {
      const res = await apiClient.PATCH("/api/v1/farms/{farm_id}", {
        params: { path: { farm_id: farm.id } },
        body: {
          name: editName.trim(),
          country_code: editCountry.trim().toUpperCase(),
          timezone: editTimezone,
        },
      });
      if (res.data) {
        setFarm(res.data);
        setFarmSavedMsg(tm("settingsSavedMessage"));
        await refreshFarms();
        return;
      }
      setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, tm("actionErrorFallback")));
    } finally {
      setSavingFarm(false);
    }
  }

  async function executeConfirmedAction() {
    if (!confirmState || !farm) return;
    setConfirmLoading(true);
    setActionError(null);

    try {
      if (confirmState.kind === "role") {
        const res = await apiClient.PATCH("/api/v1/farms/{farm_id}/members/{member_id}", {
          params: { path: { farm_id: farm.id, member_id: confirmState.member.id } },
          body: { role: confirmState.nextRole },
        });
        if (!res.data) {
          setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
          return;
        }
        setConfirmState(null);
        await loadFarmWorkspaceData(farm.id);
        return;
      }

      if (confirmState.kind === "remove") {
        const res = await apiClient.DELETE("/api/v1/farms/{farm_id}/members/{member_id}", {
          params: { path: { farm_id: farm.id, member_id: confirmState.member.id } },
        });
        if (!res.data) {
          setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
          return;
        }
        setConfirmState(null);
        if (confirmState.isSelf) {
          await refreshFarms();
          router.replace("/app");
          return;
        }
        await refreshFarms();
        await loadFarmWorkspaceData(farm.id);
        return;
      }

      if (confirmState.kind === "transfer") {
        const res = await apiClient.POST("/api/v1/farms/{farm_id}/transfer-ownership", {
          params: { path: { farm_id: farm.id } },
          body: { new_owner_user_id: confirmState.member.user_id },
        });
        if (!res.data) {
          setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
          return;
        }
        setConfirmState(null);
        await refreshFarms();
        await loadFarmWorkspaceData(farm.id);
        return;
      }

      if (confirmState.kind === "revoke") {
        const res = await apiClient.DELETE(
          "/api/v1/farms/{farm_id}/invitations/{invitation_id}",
          {
            params: {
              path: { farm_id: farm.id, invitation_id: confirmState.invitation.id },
            },
          },
        );
        if (!res.data) {
          setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
          return;
        }
        setConfirmState(null);
        await loadFarmWorkspaceData(farm.id);
        return;
      }

      if (confirmState.kind === "archive") {
        const res = await apiClient.DELETE("/api/v1/farms/{farm_id}", {
          params: { path: { farm_id: confirmState.farm.id } },
        });
        if (!res.data) {
          setActionError(extractErrorMessage(res.error, tm("actionErrorFallback")));
          return;
        }
        setConfirmState(null);
        selectFarm(null);
        await refreshFarms();
        router.replace("/app");
      }
    } catch (err) {
      setActionError(extractErrorMessage(err, tm("actionErrorFallback")));
    } finally {
      setConfirmLoading(false);
    }
  }

  function renderConfirmCopy(): {
    title: string;
    description: string;
    confirmLabel: string;
    variant: "primary" | "destructive";
  } {
    if (!confirmState) {
      return {
        title: "",
        description: "",
        confirmLabel: "",
        variant: "primary",
      };
    }
    switch (confirmState.kind) {
      case "role":
        return {
          title: tm("confirmRoleTitle"),
          description: tm("confirmRoleBody", {
            name: confirmState.member.display_name,
            email: confirmState.member.email,
            role: tf(`roles.${confirmState.nextRole}`),
            farmName: farm?.name ?? "",
          }),
          confirmLabel: tm("confirmRoleButton"),
          variant: "primary",
        };
      case "remove":
        return {
          title: confirmState.isSelf ? tm("confirmLeaveTitle") : tm("confirmRemoveTitle"),
          description: confirmState.isSelf
            ? tm("confirmLeaveBody", { farmName: farm?.name ?? "" })
            : tm("confirmRemoveBody", {
                name: confirmState.member.display_name,
                email: confirmState.member.email,
                farmName: farm?.name ?? "",
              }),
          confirmLabel: confirmState.isSelf ? tm("confirmLeaveButton") : tm("confirmRemoveButton"),
          variant: "destructive",
        };
      case "transfer":
        return {
          title: tm("confirmTransferTitle"),
          description: tm("confirmTransferBody", {
            farmName: farm?.name ?? "",
            name: confirmState.member.display_name,
            email: confirmState.member.email,
          }),
          confirmLabel: tm("confirmTransferButton"),
          variant: "primary",
        };
      case "revoke":
        return {
          title: tm("confirmRevokeTitle"),
          description: tm("confirmRevokeBody", { email: confirmState.invitation.invited_email }),
          confirmLabel: tm("confirmRevokeButton"),
          variant: "destructive",
        };
      case "archive":
        return {
          title: tm("confirmArchiveTitle", { farmName: confirmState.farm.name }),
          description: tm("confirmArchiveBody", { farmName: confirmState.farm.name }),
          confirmLabel: tm("confirmArchiveButton"),
          variant: "destructive",
        };
    }
  }

  const confirmCopy = renderConfirmCopy();

  return (
    <div className="space-y-6">
      <SettingsSubNav />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
            {tm("pageTitle")}
          </h1>
          <p className="text-sm text-(--lg-ink-secondary)">{tm("pageSubtitle")}</p>
        </div>

        {farms.length > 0 ? (
          <div className="min-w-[220px]">
            <FormField label={tm("farmSelectorLabel")}>
              <select
                aria-label={tm("farmSelectorLabel")}
                value={managedFarmId ?? ""}
                onChange={(e) => {
                  const nextId = e.target.value;
                  selectFarm(nextId);
                  router.replace(`/app/settings/members?farmId=${encodeURIComponent(nextId)}`);
                }}
                className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
              >
                {farms.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name} ({tf(`roles.${f.my_role}`)})
                  </option>
                ))}
              </select>
            </FormField>
          </div>
        ) : null}
      </div>

      {!farmsLoading && farms.length === 0 ? (
        <Card className="max-w-xl">
          <CardHeader>
            <CardTitle>{tm("noFarmsTitle")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-(--lg-ink-secondary)">{tm("noFarmsBody")}</p>
            <Button variant="primary" size="md" onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              {tf("createFarmButton")}
            </Button>
          </CardContent>
        </Card>
      ) : (
        <DataPanel
          status={farmsLoading ? "loading" : loadStatus}
          errorMessage={loadError}
          requestId={requestId}
          onRetry={() => {
            if (managedFarmId) void loadFarmWorkspaceData(managedFarmId);
          }}
          loadingSkeletonCount={4}
        >
          {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

          {farm && quotas ? (
            <div className="space-y-6">
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>{tm("activeMembersTitle")}</CardTitle>
                    <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">
                      {tm("activeMembersSubtitle")}
                    </p>
                  </div>
                </CardHeader>
                <CardContent className="overflow-x-auto p-0">
                  <table className="w-full min-w-[640px] border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-muted)">
                        <th className="px-5 py-2.5 font-semibold">{tm("colMember")}</th>
                        <th className="px-4 py-2.5 font-semibold">{tm("colRole")}</th>
                        <th className="px-4 py-2.5 font-semibold">{tm("colStatus")}</th>
                        <th className="px-5 py-2.5 text-right font-semibold">{tm("colActions")}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-(--lg-border)">
                      {members.map((member) => {
                        const isSelf = member.user_id === user?.id;
                        const isSoleActiveAdmin =
                          member.role === "admin" &&
                          member.status === "active" &&
                          activeAdminCount <= 1;
                        const removalDisabled = member.is_owner || isSoleActiveAdmin;

                        return (
                          <tr key={member.id}>
                            <td className="px-5 py-3">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-semibold text-(--lg-ink-primary)">
                                  {member.display_name}
                                </span>
                                {isSelf ? <Badge variant="neutral">{tm("youBadge")}</Badge> : null}
                                {member.is_owner ? (
                                  <Badge variant="pine">{tf("ownerBadge")}</Badge>
                                ) : null}
                              </div>
                              <div className="tabular-data mt-0.5 text-(--lg-ink-muted)">
                                {member.email}
                              </div>
                            </td>

                            <td className="px-4 py-3">
                              {isAdmin && !member.is_owner ? (
                                <select
                                  aria-label={`${tm("colRole")} ${member.display_name}`}
                                  value={member.role}
                                  disabled={isSoleActiveAdmin}
                                  title={isSoleActiveAdmin ? tm("soleAdminGuardHint") : undefined}
                                  onChange={(e) => {
                                    const nextRole = e.target.value as FarmRole;
                                    if (nextRole !== member.role) {
                                      setConfirmState({ kind: "role", member, nextRole });
                                    }
                                  }}
                                  className="h-8 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine) disabled:opacity-55"
                                >
                                  {FARM_ROLE_ORDER.map((r) => (
                                    <option key={r} value={r}>
                                      {tf(`roles.${r}`)}
                                    </option>
                                  ))}
                                </select>
                              ) : (
                                <Badge variant={member.role === "admin" ? "pine" : "neutral"}>
                                  {tf(`roles.${member.role}`)}
                                </Badge>
                              )}
                            </td>

                            <td className="px-4 py-3">
                              <Badge variant={member.status === "active" ? "pine" : "neutral"}>
                                {member.status === "active"
                                  ? tm("statusActive")
                                  : tm("statusSuspended")}
                              </Badge>
                            </td>

                            <td className="px-5 py-3 text-right">
                              <div className="inline-flex flex-wrap items-center justify-end gap-2">
                                {isOwner && !member.is_owner && member.status === "active" ? (
                                  <Button
                                    variant="secondary"
                                    size="sm"
                                    onClick={() =>
                                      setConfirmState({ kind: "transfer", member })
                                    }
                                  >
                                    <UserCheck className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                                    {tm("transferOwnershipButton")}
                                  </Button>
                                ) : null}

                                {(isAdmin && !member.is_owner) || (isSelf && !member.is_owner) ? (
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    disabled={removalDisabled}
                                    title={removalDisabled ? tm("soleAdminGuardHint") : undefined}
                                    onClick={() =>
                                      setConfirmState({
                                        kind: "remove",
                                        member,
                                        isSelf,
                                      })
                                    }
                                  >
                                    <UserMinus className="h-3.5 w-3.5 text-(--lg-destructive)" strokeWidth={1.75} aria-hidden="true" />
                                    {isSelf ? tm("leaveButton") : tm("removeButton")}
                                  </Button>
                                ) : null}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </CardContent>
              </Card>

              {isAdmin ? (
                <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
                  <Card className="lg:col-span-5">
                    <CardHeader>
                      <div>
                        <CardTitle>{tm("inviteCardTitle")}</CardTitle>
                        <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">
                          {tm("inviteCardSubtitle")}
                        </p>
                      </div>
                    </CardHeader>
                    <CardContent className="space-y-4">
                      {inviteSuccess ? (
                        <InlineAlert variant="success">{inviteSuccess}</InlineAlert>
                      ) : null}

                      <form onSubmit={(e) => void handleInviteSubmit(e)} className="space-y-4">
                        <FormField label={tm("inviteEmailLabel")} required>
                          <Input
                            type="email"
                            required
                            placeholder={tm("inviteEmailPlaceholder")}
                            value={inviteEmail}
                            onChange={(e) => setInviteEmail(e.target.value)}
                            disabled={inviting}
                          />
                        </FormField>

                        <FormField label={tm("inviteRoleLabel")} required>
                          <select
                            aria-label={tm("inviteRoleLabel")}
                            value={inviteRole}
                            onChange={(e) => setInviteRole(e.target.value as FarmRole)}
                            disabled={inviting}
                            className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                          >
                            {FARM_ROLE_ORDER.map((r) => (
                              <option key={r} value={r}>
                                {tf(`roles.${r}`)}
                              </option>
                            ))}
                          </select>
                        </FormField>

                        <Button
                          type="submit"
                          variant="primary"
                          size="md"
                          className="w-full"
                          disabled={inviting}
                        >
                          <MailPlus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                          {inviting ? tm("inviteSubmitting") : tm("inviteSubmit")}
                        </Button>
                      </form>
                    </CardContent>
                  </Card>

                  <Card className="lg:col-span-7">
                    <CardHeader>
                      <CardTitle>{tm("pendingInvitationsTitle")}</CardTitle>
                    </CardHeader>
                    <CardContent>
                      {invitations.length === 0 ? (
                        <p className="text-xs text-(--lg-ink-secondary)">
                          {tm("noInvitationsText")}
                        </p>
                      ) : (
                        <div className="divide-y divide-(--lg-border)">
                          {invitations.map((inv) => (
                            <div
                              key={inv.id}
                              className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                            >
                              <div className="min-w-0 space-y-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="tabular-data text-xs font-semibold text-(--lg-ink-primary)">
                                    {inv.invited_email}
                                  </span>
                                  <Badge variant="neutral">{tf(`roles.${inv.role}`)}</Badge>
                                  <Badge variant={inv.status === "pending" ? "pine" : "neutral"}>
                                    {tm(`invitationStatus.${inv.status}`)}
                                  </Badge>
                                </div>
                                <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                                  {tm("expiresAtLabel")}: {formatUtcTimestamp(inv.expires_at)}
                                </div>
                              </div>

                              {inv.status === "pending" ? (
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  onClick={() =>
                                    setConfirmState({ kind: "revoke", invitation: inv })
                                  }
                                >
                                  {tm("revokeButton")}
                                </Button>
                              ) : null}
                            </div>
                          ))}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
                <div className="space-y-5 lg:col-span-5">
                  <QuotaUsageCard quotas={quotas} />

                  <Card>
                    <CardHeader>
                      <div className="flex items-center gap-2">
                        <ShieldCheck
                          className="h-4 w-4 text-(--lg-pine)"
                          strokeWidth={1.75}
                          aria-hidden="true"
                        />
                        <CardTitle>{tb("membersCardTitle")}</CardTitle>
                      </div>
                    </CardHeader>
                    <CardContent className="space-y-3 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={benchmarkOptIn?.is_opted_in ? "pine" : "neutral"}>
                          {benchmarkOptIn?.is_opted_in
                            ? tb("membersCardOptedIn", { region: benchmarkOptIn.region_code })
                            : tb("membersCardOptedOut")}
                        </Badge>
                        {benchmarkOptIn?.is_opted_in ? (
                          <Badge variant="neutral">
                            {benchmarkOptIn.share_economics
                              ? tb("membersCardEconShared")
                              : tb("membersCardEconWithheld")}
                          </Badge>
                        ) : null}
                      </div>
                      <div>
                        <Link
                          href="/app/research?tab=benchmarks"
                          className="inline-flex h-8 items-center rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
                        >
                          {tb("membersCardLink")}
                        </Link>
                      </div>
                    </CardContent>
                  </Card>
                </div>

                <Card className="lg:col-span-7">
                  <CardHeader>
                    <CardTitle>{tm("farmSettingsTitle")}</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-5">
                    {!isAdmin ? (
                      <InlineAlert variant="info">{tm("farmSettingsAdminNote")}</InlineAlert>
                    ) : null}

                    {farmSavedMsg ? (
                      <InlineAlert variant="success">{farmSavedMsg}</InlineAlert>
                    ) : null}

                    <form onSubmit={(e) => void handleSaveFarmSettings(e)} className="space-y-4">
                      <FormField label={tf("createDialog.nameLabel")} required>
                        <Input
                          type="text"
                          required
                          minLength={2}
                          maxLength={140}
                          value={editName}
                          onChange={(e) => setEditName(e.target.value)}
                          disabled={!isAdmin || savingFarm}
                        />
                      </FormField>

                      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                        <FormField label={tf("countryLabel")} required>
                          <select
                            aria-label={tf("countryLabel")}
                            value={
                              COUNTRY_OPTIONS.some((c) => c.code === editCountry)
                                ? editCountry
                                : "OTHER"
                            }
                            onChange={(e) => {
                              if (e.target.value !== "OTHER") setEditCountry(e.target.value);
                            }}
                            disabled={!isAdmin || savingFarm}
                            className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine) disabled:opacity-65"
                          >
                            {COUNTRY_OPTIONS.map((c) => (
                              <option key={c.code} value={c.code}>
                                {c.name} ({c.code})
                              </option>
                            ))}
                            {!COUNTRY_OPTIONS.some((c) => c.code === editCountry) ? (
                              <option value="OTHER">{editCountry}</option>
                            ) : null}
                          </select>
                        </FormField>

                        <FormField label={tf("timezoneLabel")} required>
                          <select
                            aria-label={tf("timezoneLabel")}
                            value={editTimezone}
                            onChange={(e) => setEditTimezone(e.target.value)}
                            disabled={!isAdmin || savingFarm}
                            className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine) disabled:opacity-65"
                          >
                            {allTimezones.map((tz) => (
                              <option key={tz} value={tz}>
                                {tz}
                              </option>
                            ))}
                          </select>
                        </FormField>
                      </div>

                      {isAdmin ? (
                        <div className="flex justify-end">
                          <Button type="submit" variant="primary" size="sm" disabled={savingFarm}>
                            {savingFarm ? tm("savingSettingsButton") : tm("saveSettingsButton")}
                          </Button>
                        </div>
                      ) : null}
                    </form>

                    {isAdmin ? (
                      <div className="border-t border-(--lg-border) pt-4">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex items-center gap-1.5 text-xs font-semibold text-(--lg-destructive)">
                              <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                              <span>{tm("archiveSectionTitle")}</span>
                            </div>
                            <p className="text-xs text-(--lg-ink-secondary)">
                              {tm("archiveSectionBody")}
                            </p>
                          </div>
                          <Button
                            variant="destructive"
                            size="sm"
                            onClick={() => setConfirmState({ kind: "archive", farm })}
                          >
                            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                            {tm("archiveButton")}
                          </Button>
                        </div>
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              </div>
            </div>
          ) : null}
        </DataPanel>
      )}

      <ConfirmDialog
        open={confirmState !== null}
        onOpenChange={(nextOpen) => {
          if (!nextOpen && !confirmLoading) {
            setConfirmState(null);
          }
        }}
        title={confirmCopy.title}
        description={confirmCopy.description}
        confirmLabel={confirmCopy.confirmLabel}
        variant={confirmCopy.variant}
        loading={confirmLoading}
        onConfirm={executeConfirmedAction}
      />

      <CreateFarmDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}

export default function MembersSettingsPage() {
  return (
    <React.Suspense fallback={null}>
      <MembersSettingsInner />
    </React.Suspense>
  );
}
