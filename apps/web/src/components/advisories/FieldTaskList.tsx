// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  CheckCircle2,
  ClipboardCheck,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type FarmMemberSummary,
  type FieldTaskSchema,
  type ParcelSummary,
  type TaskPriority,
  type TaskStatus,
} from "@/lib/api/client";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface FieldTaskListProps {
  farmId: string;
  tasks: FieldTaskSchema[];
  parcels: ParcelSummary[];
  fixedParcelId?: string;
  canWriteOperations?: boolean;
  onChanged?: () => void;
}

const TASK_CATEGORIES = [
  "inspection",
  "irrigation",
  "spraying",
  "fertilization",
  "sampling",
  "maintenance",
  "harvest",
  "other",
] as const;

const TASK_PRIORITIES: TaskPriority[] = ["low", "medium", "high", "urgent"];

export function FieldTaskList({
  farmId,
  tasks,
  parcels,
  fixedParcelId,
  canWriteOperations,
  onChanged,
}: FieldTaskListProps) {
  const t = useTranslations("tasks");
  const tc = useTranslations("common");
  const permissions = useFarmPermissions();
  const canWrite = canWriteOperations ?? permissions.canWriteOperations;

  const [statusFilter, setStatusFilter] = React.useState<string>("all");
  const [parcelFilter, setParcelFilter] = React.useState<string>(fixedParcelId ?? "");
  const [assigneeFilter, setAssigneeFilter] = React.useState<string>("");

  const [members, setMembers] = React.useState<FarmMemberSummary[]>([]);
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [editingTask, setEditingTask] = React.useState<FieldTaskSchema | null>(null);
  const [archivingTask, setArchivingTask] = React.useState<FieldTaskSchema | null>(null);

  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [parcelId, setParcelId] = React.useState(fixedParcelId ?? "");
  const [category, setCategory] = React.useState<(typeof TASK_CATEGORIES)[number]>("inspection");
  const [priority, setPriority] = React.useState<TaskPriority>("medium");
  const [dueDate, setDueDate] = React.useState("");
  const [assignedToUserId, setAssignedToUserId] = React.useState("");
  const [completionNotes, setCompletionNotes] = React.useState("");

  const [busyId, setBusyId] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [formError, setFormError] = React.useState<string | null>(null);
  const [listError, setListError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    void apiClient
      .GET("/api/v1/farms/{farm_id}/members", {
        params: { path: { farm_id: farmId }, query: { limit: 100, offset: 0 } },
      })
      .then((res) => {
        if (!cancelled && res.data?.items) {
          setMembers(res.data.items.filter((m) => m.status === "active"));
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [farmId]);

  const effectiveParcelFilter = fixedParcelId ?? parcelFilter;

  const filteredTasks = React.useMemo(() => {
    return tasks.filter((task) => {
      if (effectiveParcelFilter && task.parcel_id !== effectiveParcelFilter) return false;
      if (assigneeFilter && task.assigned_to_user_id !== assigneeFilter) return false;
      if (statusFilter === "overdue") return task.is_overdue;
      if (statusFilter !== "all" && task.status !== statusFilter) return false;
      return true;
    });
  }, [tasks, effectiveParcelFilter, assigneeFilter, statusFilter]);

  function openCreateDialog() {
    setEditingTask(null);
    setTitle("");
    setDescription("");
    setParcelId(fixedParcelId ?? "");
    setCategory("inspection");
    setPriority("medium");
    setDueDate("");
    setAssignedToUserId("");
    setCompletionNotes("");
    setFormError(null);
    setDialogOpen(true);
  }

  function openEditDialog(task: FieldTaskSchema) {
    setEditingTask(task);
    setTitle(task.title);
    setDescription(task.description ?? "");
    setParcelId(task.parcel_id ?? "");
    setCategory(
      (TASK_CATEGORIES.includes(task.category as (typeof TASK_CATEGORIES)[number])
        ? task.category
        : "other") as (typeof TASK_CATEGORIES)[number],
    );
    setPriority(task.priority);
    setDueDate(task.due_date ?? "");
    setAssignedToUserId(task.assigned_to_user_id ?? "");
    setCompletionNotes(task.completion_notes ?? "");
    setFormError(null);
    setDialogOpen(true);
  }

  async function handleSaveTask(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setFormError(null);

    try {
      if (editingTask) {
        const res = await apiClient.PATCH("/api/v1/tasks/{task_id}", {
          params: { path: { task_id: editingTask.id } },
          body: {
            title: title.trim(),
            description: description.trim() || null,
            parcel_id: parcelId || null,
            category,
            priority,
            due_date: dueDate || null,
            assigned_to_user_id: assignedToUserId || null,
            completion_notes: completionNotes.trim() || null,
          },
        });
        if (res.data) {
          setDialogOpen(false);
          onChanged?.();
          return;
        }
        setFormError(extractErrorMessage(res.error, t("saveErrorFallback")));
      } else {
        const res = await apiClient.POST("/api/v1/farms/{farm_id}/tasks", {
          params: { path: { farm_id: farmId } },
          body: {
            title: title.trim(),
            description: description.trim() || null,
            parcel_id: parcelId || null,
            advisory_id: null,
            category,
            priority,
            due_date: dueDate || null,
            assigned_to_user_id: assignedToUserId || null,
          },
        });
        if (res.data) {
          setDialogOpen(false);
          onChanged?.();
          return;
        }
        setFormError(extractErrorMessage(res.error, t("saveErrorFallback")));
      }
    } catch (err) {
      setFormError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setSaving(false);
    }
  }

  async function handleStatusTransition(task: FieldTaskSchema, nextStatus: TaskStatus) {
    setBusyId(task.id);
    setListError(null);
    try {
      const res = await apiClient.PATCH("/api/v1/tasks/{task_id}", {
        params: { path: { task_id: task.id } },
        body: { status: nextStatus },
      });
      if (res.data) {
        onChanged?.();
        return;
      }
      setListError(extractErrorMessage(res.error, t("saveErrorFallback")));
    } catch (err) {
      setListError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setBusyId(null);
    }
  }

  async function handleArchiveTask() {
    if (!archivingTask) return;
    setBusyId(archivingTask.id);
    setListError(null);
    try {
      const res = await apiClient.DELETE("/api/v1/tasks/{task_id}", {
        params: { path: { task_id: archivingTask.id } },
      });
      if (res.data) {
        setArchivingTask(null);
        onChanged?.();
        return;
      }
      setListError(extractErrorMessage(res.error, t("saveErrorFallback")));
    } catch (err) {
      setListError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-(--lg-ink-primary)">
          <ClipboardCheck className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{t("sectionTitle")}</span>
        </div>

        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          <select
            aria-label={t("filterStatusLabel")}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-9 min-w-0 max-w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
          >
            <option value="all">{t("allStatuses")}</option>
            <option value="todo">{t("statusOpenOnly")}</option>
            <option value="in_progress">{t("statusInProgress")}</option>
            <option value="overdue">{t("statusOverdue")}</option>
            <option value="done">{t("statusDone")}</option>
          </select>

          {!fixedParcelId ? (
            <select
              aria-label={t("filterParcelLabel")}
              value={parcelFilter}
              onChange={(e) => setParcelFilter(e.target.value)}
              className="h-9 min-w-0 max-w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
            >
              <option value="">{t("allParcels")}</option>
              {parcels.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          ) : null}

          <select
            aria-label={t("filterAssigneeLabel")}
            value={assigneeFilter}
            onChange={(e) => setAssigneeFilter(e.target.value)}
            className="h-9 min-w-0 max-w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
          >
            <option value="">{t("allAssignees")}</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.display_name}
              </option>
            ))}
          </select>

          {canWrite ? (
            <Button type="button" variant="primary" size="sm" onClick={openCreateDialog}>
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {t("addButton")}
            </Button>
          ) : null}
        </div>
      </div>

      {listError ? <InlineAlert variant="error">{listError}</InlineAlert> : null}

      {filteredTasks.length === 0 ? (
        <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-center">
          <p className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("emptyTitle")}
          </p>
          <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-(--lg-ink-secondary)">
            {t("emptyBody")}
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {filteredTasks.map((task) => (
            <div
              key={task.id}
              data-testid={`field-task-${task.id}`}
              className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={task.status === "done" ? "pine" : "neutral"}>
                      {t(`status.${task.status}`)}
                    </Badge>
                    <span
                      style={
                        task.priority === "urgent" || task.priority === "high"
                          ? {
                              backgroundColor: "var(--lg-badge-inspect-bg)",
                              borderColor: "var(--lg-badge-inspect-border)",
                              color: "var(--lg-badge-inspect-text)",
                            }
                          : {
                              backgroundColor: "var(--lg-surface-muted)",
                              borderColor: "var(--lg-border)",
                              color: "var(--lg-ink-secondary)",
                            }
                      }
                      className="inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium tracking-[0.03em]"
                    >
                      {t(`priority.${task.priority}`)}
                    </span>
                    <Badge variant="neutral">{t(`category.${task.category}`)}</Badge>
                    {task.is_overdue ? (
                      <span
                        style={{
                          backgroundColor: "var(--lg-badge-inspect-bg)",
                          borderColor: "var(--lg-badge-inspect-border)",
                          color: "var(--lg-badge-inspect-text)",
                        }}
                        className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase"
                      >
                        {t("overdueBadge")}
                      </span>
                    ) : null}
                  </div>

                  <div className="font-display break-words text-sm font-semibold text-(--lg-ink-primary)">
                    {task.title}
                  </div>

                  {task.description ? (
                    <p className="break-words leading-relaxed text-(--lg-ink-secondary)">{task.description}</p>
                  ) : null}

                  <div className="tabular-data flex min-w-0 flex-wrap gap-x-3 gap-y-1 pt-0.5 text-[11px] text-(--lg-ink-muted)">
                    {task.parcel_name ? <span className="min-w-0 break-words">{task.parcel_name}</span> : null}
                    {task.due_date ? (
                      <span>
                        {t("dueDatePrefix")}: {task.due_date}
                      </span>
                    ) : null}
                    {task.assignee_display_name ? (
                      <span className="min-w-0 break-words">
                        {t("assigneePrefix")}: {task.assignee_display_name}
                      </span>
                    ) : null}
                    {task.advisory_title ? (
                      <span className="min-w-0 break-words text-(--lg-pine)">
                        {t("linkedAdvisoryPrefix")}: {task.advisory_title}
                      </span>
                    ) : null}
                  </div>
                </div>

                {canWrite ? (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {task.status === "todo" ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={busyId === task.id}
                        onClick={() => void handleStatusTransition(task, "in_progress")}
                      >
                        <Play className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                        {t("startButton")}
                      </Button>
                    ) : null}

                    {task.status === "todo" || task.status === "in_progress" ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={busyId === task.id}
                        onClick={() => void handleStatusTransition(task, "done")}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                        {t("markDoneButton")}
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={busyId === task.id}
                        onClick={() => void handleStatusTransition(task, "todo")}
                      >
                        <RotateCcw className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                        {t("reopenButton")}
                      </Button>
                    )}

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={busyId === task.id}
                      onClick={() => openEditDialog(task)}
                      aria-label={t("editButton")}
                    >
                      <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    </Button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={busyId === task.id}
                      onClick={() => setArchivingTask(task)}
                      aria-label={t("archiveButton")}
                    >
                      <Trash2 className="h-3.5 w-3.5 text-(--lg-destructive)" strokeWidth={1.75} aria-hidden="true" />
                    </Button>
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Create / Edit Task Dialog */}
      <DialogPrimitive.Root open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-start justify-between gap-3">
              <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                {editingTask ? t("editDialogTitle") : t("createDialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Close
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            {formError ? (
              <InlineAlert variant="error" className="mt-3">
                {formError}
              </InlineAlert>
            ) : null}

            <form onSubmit={(e) => void handleSaveTask(e)} className="mt-4 space-y-3.5">
              <FormField label={t("titleLabel")} required>
                <Input
                  type="text"
                  required
                  minLength={2}
                  maxLength={160}
                  placeholder={t("titlePlaceholder")}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </FormField>

              <FormField label={t("descriptionLabel")}>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 py-2 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                />
              </FormField>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("categoryLabel")}>
                  <select
                    aria-label={t("categoryLabel")}
                    value={category}
                    onChange={(e) => setCategory(e.target.value as (typeof TASK_CATEGORIES)[number])}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    {TASK_CATEGORIES.map((cat) => (
                      <option key={cat} value={cat}>
                        {t(`category.${cat}`)}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("priorityLabel")}>
                  <select
                    aria-label={t("priorityLabel")}
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as TaskPriority)}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    {TASK_PRIORITIES.map((prio) => (
                      <option key={prio} value={prio}>
                        {t(`priority.${prio}`)}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("parcelLabel")}>
                  <select
                    aria-label={t("parcelLabel")}
                    value={parcelId}
                    disabled={Boolean(fixedParcelId)}
                    onChange={(e) => setParcelId(e.target.value)}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    <option value="">{t("farmWideOption")}</option>
                    {parcels.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("dueDateLabel")}>
                  <Input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
              </div>

              <FormField label={t("assigneeLabel")}>
                <select
                  aria-label={t("assigneeLabel")}
                  value={assignedToUserId}
                  onChange={(e) => setAssignedToUserId(e.target.value)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                >
                  <option value="">{t("unassignedOption")}</option>
                  {members.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.display_name} ({m.role})
                    </option>
                  ))}
                </select>
              </FormField>

              {editingTask ? (
                <FormField label={t("completionNotesLabel")}>
                  <Input
                    type="text"
                    value={completionNotes}
                    onChange={(e) => setCompletionNotes(e.target.value)}
                  />
                </FormField>
              ) : null}

              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setDialogOpen(false)}
                >
                  {tc("cancel")}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={saving}>
                  {saving ? t("savingButton") : t("saveButton")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <ConfirmDialog
        open={Boolean(archivingTask)}
        onOpenChange={(open) => {
          if (!open) setArchivingTask(null);
        }}
        title={t("archiveTitle")}
        description={t("archiveBody", { title: archivingTask?.title ?? "" })}
        confirmLabel={t("archiveButton")}
        variant="destructive"
        loading={busyId !== null}
        onConfirm={() => void handleArchiveTask()}
      />
    </div>
  );
}
