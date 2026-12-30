// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ShieldAlert, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type InputCatalogItemSchema,
  type ManagementZoneItem,
  type MeasurementUnit,
  type VraOperationType,
  type VraPrescriptionDetailResponse,
  type VraRateUnit,
  type ZoneMapSummaryItem,
} from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface VraPrescriptionDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  farmId: string;
  parcelId: string;
  readyZoneMaps: ZoneMapSummaryItem[];
  defaultZoneMapId?: string | null;
  onCreated: (detail: VraPrescriptionDetailResponse) => void;
}

const RATE_UNIT_OPTIONS: Array<{ value: VraRateUnit; label: string; totalUnit: string }> = [
  { value: "kg_ha", label: "kg/ha", totalUnit: "kg" },
  { value: "g_ha", label: "g/ha", totalUnit: "g" },
  { value: "l_ha", label: "L/ha", totalUnit: "l" },
  { value: "ml_ha", label: "mL/ha", totalUnit: "ml" },
  { value: "seeds_ha", label: "seeds/ha", totalUnit: "unit" },
  { value: "units_ha", label: "units/ha", totalUnit: "unit" },
];

function matchRateUnitForCatalogUnit(unit: MeasurementUnit): VraRateUnit | null {
  switch (unit) {
    case "kg":
      return "kg_ha";
    case "g":
      return "g_ha";
    case "l":
      return "l_ha";
    case "ml":
      return "ml_ha";
    case "unit":
      return "units_ha";
    default:
      return null;
  }
}

export function VraPrescriptionDialog(props: VraPrescriptionDialogProps) {
  if (!props.open) return null;
  return <VraPrescriptionDialogInner {...props} />;
}

function VraPrescriptionDialogInner({
  open,
  onOpenChange,
  farmId,
  parcelId,
  readyZoneMaps,
  defaultZoneMapId,
  onCreated,
}: VraPrescriptionDialogProps) {
  const tb = useTranslations("vraBuilder");
  const tv = useTranslations("vra");
  const tc = useTranslations("common");

  const initialZoneMapId =
    (defaultZoneMapId && readyZoneMaps.some((z) => z.id === defaultZoneMapId)
      ? defaultZoneMapId
      : readyZoneMaps[0]?.id) ?? "";

  const [selectedZoneMapId, setSelectedZoneMapId] = React.useState<string>(initialZoneMapId);
  const [zones, setZones] = React.useState<ManagementZoneItem[]>([]);
  const [catalogItems, setCatalogItems] = React.useState<InputCatalogItemSchema[]>([]);
  const [title, setTitle] = React.useState("");
  const [operationType, setOperationType] = React.useState<VraOperationType>("fertilization");
  const [rateUnit, setRateUnit] = React.useState<VraRateUnit>("kg_ha");
  const [selectedCatalogId, setSelectedCatalogId] = React.useState<string>("");
  const [productName, setProductName] = React.useState("");
  const [defaultOutRate, setDefaultOutRate] = React.useState("0");
  const [maxAllowedRate, setMaxAllowedRate] = React.useState("");
  const [notes, setNotes] = React.useState("");
  // Explicitly blank initial rates — NEVER auto-prescribed or pre-filled!
  const [zoneRateValues, setZoneRateValues] = React.useState<Record<string, string>>({});
  const [zoneRationales, setZoneRationales] = React.useState<Record<string, string>>({});
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    void apiClient
      .GET("/api/v1/farms/{farm_id}/catalog", {
        params: { path: { farm_id: farmId }, query: { limit: 200, offset: 0 } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setCatalogItems(res.data.items ?? []);
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [farmId]);

  React.useEffect(() => {
    if (!selectedZoneMapId) return;
    let cancelled = false;
    void apiClient
      .GET("/api/v1/zone-maps/{zone_map_id}", {
        params: { path: { zone_map_id: selectedZoneMapId } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setZones(res.data.data.zones);
          setZoneRateValues({});
          setZoneRationales({});
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [selectedZoneMapId]);

  function handleSelectCatalog(catalogId: string) {
    setSelectedCatalogId(catalogId);
    if (!catalogId) return;
    const item = catalogItems.find((c) => c.id === catalogId);
    if (!item) return;
    setProductName(item.name);
    const matched = matchRateUnitForCatalogUnit(item.unit);
    if (matched) setRateUnit(matched);
    if (item.category === "fertilizer") setOperationType("fertilization");
    else if (item.category === "crop_protection") setOperationType("spraying");
    else if (item.category === "seed") setOperationType("seeding");
    else if (item.category === "soil_amendment") setOperationType("amendment");
  }

  const currentUnitSpec =
    RATE_UNIT_OPTIONS.find((u) => u.value === rateUnit) ?? RATE_UNIT_OPTIONS[0]!;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    if (!selectedZoneMapId) return;

    const trimmedProduct = productName.trim();
    if (!selectedCatalogId && !trimmedProduct) {
      setErrorMsg(tb("productRequiredError"));
      return;
    }

    const capNum = maxAllowedRate.trim() !== "" ? Number(maxAllowedRate) : null;
    const zoneRateInputs = [];
    for (const z of zones) {
      const rawRate = (zoneRateValues[z.id] ?? "").trim();
      const rawRat = (zoneRationales[z.id] ?? "").trim();
      if (rawRate !== "" && capNum !== null && Number(rawRate) > capNum) {
        setErrorMsg(tb("maxRateExceededError", { code: z.zone_code, cap: String(capNum) }));
        return;
      }
      if (rawRate !== "" || rawRat !== "") {
        zoneRateInputs.push({
          management_zone_id: z.id,
          target_rate_per_ha: rawRate !== "" ? Number(rawRate) : null,
          rationale: rawRat !== "" ? rawRat : null,
        });
      }
    }

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/vra-prescriptions", {
        params: { path: { parcel_id: parcelId } },
        body: {
          zone_map_id: selectedZoneMapId,
          title: title.trim() || `${trimmedProduct || "VRA"} Prescription`,
          operation_type: operationType,
          rate_unit: rateUnit,
          input_item_id: selectedCatalogId || null,
          product_name: trimmedProduct || null,
          default_out_of_zone_rate: defaultOutRate.trim() !== "" ? Number(defaultOutRate) : 0,
          max_allowed_rate: capNum,
          notes: notes.trim() || null,
          zone_rates: zoneRateInputs,
        },
      });
      if (res.data) {
        onCreated(res.data);
        onOpenChange(false);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tb("createErrorFallback")));
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90vh] w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4 text-xs text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                {tb("dialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
                {tb("dialogSubtitle")}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3.5">
            <div className="flex items-start gap-2 rounded-[10px] border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) p-2.5 text-[11px] text-(--lg-badge-estimated-text)">
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
              <span>{tb("safetyNotice")}</span>
            </div>

            {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="min-w-0 sm:col-span-2">
                <label
                  htmlFor="vra-rx-zone-map"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("zoneMapLabel")}
                </label>
                <select
                  id="vra-rx-zone-map"
                  value={selectedZoneMapId}
                  onChange={(e) => setSelectedZoneMapId(e.target.value)}
                  className="h-9 w-full min-w-0 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  {readyZoneMaps.map((zm) => (
                    <option key={zm.id} value={zm.id}>
                      {zm.title} ({zm.actual_zone_count} zones)
                    </option>
                  ))}
                </select>
              </div>

              <div className="min-w-0 sm:col-span-2">
                <label
                  htmlFor="vra-rx-title"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("titleLabel")}
                </label>
                <Input
                  id="vra-rx-title"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder={tb("titlePlaceholder")}
                  required
                />
              </div>

              <div className="min-w-0">
                <label
                  htmlFor="vra-rx-operation-type"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("operationTypeLabel")}
                </label>
                <select
                  id="vra-rx-operation-type"
                  value={operationType}
                  onChange={(e) => setOperationType(e.target.value as VraOperationType)}
                  className="h-9 w-full min-w-0 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="fertilization">{tv("operations.fertilization")}</option>
                  <option value="spraying">{tv("operations.spraying")}</option>
                  <option value="seeding">{tv("operations.seeding")}</option>
                  <option value="amendment">{tv("operations.amendment")}</option>
                </select>
              </div>

              <div className="min-w-0">
                <label
                  htmlFor="vra-rx-rate-unit"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("rateUnitLabel")}
                </label>
                <select
                  id="vra-rx-rate-unit"
                  value={rateUnit}
                  onChange={(e) => setRateUnit(e.target.value as VraRateUnit)}
                  className="h-9 w-full min-w-0 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  {RATE_UNIT_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="min-w-0 sm:col-span-2">
                <label
                  htmlFor="vra-rx-catalog-item"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("catalogItemLabel")}
                </label>
                <select
                  id="vra-rx-catalog-item"
                  value={selectedCatalogId}
                  onChange={(e) => handleSelectCatalog(e.target.value)}
                  className="h-9 w-full min-w-0 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="">{tb("catalogUnlinkedOption")}</option>
                  {catalogItems.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} ({item.unit})
                    </option>
                  ))}
                </select>
              </div>

              <div className="min-w-0 sm:col-span-2">
                <label
                  htmlFor="vra-rx-product-name"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("productNameLabel")}
                </label>
                <Input
                  id="vra-rx-product-name"
                  value={productName}
                  onChange={(e) => setProductName(e.target.value)}
                  placeholder={tb("productNamePlaceholder")}
                  required={!selectedCatalogId}
                />
              </div>

              <div className="min-w-0">
                <label
                  htmlFor="vra-rx-default-out-rate"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("defaultOutRateLabel")} ({currentUnitSpec.label})
                </label>
                <Input
                  id="vra-rx-default-out-rate"
                  type="number"
                  min="0"
                  step="any"
                  value={defaultOutRate}
                  onChange={(e) => setDefaultOutRate(e.target.value)}
                />
              </div>

              <div className="min-w-0">
                <label
                  htmlFor="vra-rx-max-allowed-rate"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {tb("maxAllowedRateLabel")} ({currentUnitSpec.label})
                </label>
                <Input
                  id="vra-rx-max-allowed-rate"
                  type="number"
                  min="0"
                  step="any"
                  value={maxAllowedRate}
                  onChange={(e) => setMaxAllowedRate(e.target.value)}
                  placeholder="—"
                />
              </div>
            </div>

            {/* Per-zone rate table — strictly blank initial inputs */}
            <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-(--lg-ink-primary)">
                  {tb("zoneRatesHeading")}
                </span>
                <span className="text-[11px] text-(--lg-ink-muted)">
                  {tb("zoneRateBlankHint")}
                </span>
              </div>

              <div className="space-y-2">
                {zones.map((z) => {
                  const rateVal = zoneRateValues[z.id] ?? "";
                  const parsedRate = rateVal.trim() !== "" ? Number(rateVal) : null;
                  const zoneTotal =
                    parsedRate !== null && Number.isFinite(parsedRate)
                      ? (parsedRate * z.area_ha).toFixed(2)
                      : null;

                  return (
                    <div
                      key={z.id}
                      className="rounded-[8px] border border-(--lg-border) bg-(--lg-surface) p-2.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            aria-hidden="true"
                            style={{ backgroundColor: z.color_hex }}
                            className="h-3 w-3 shrink-0 rounded-[4px] border border-[rgba(20,28,22,0.2)]"
                          />
                          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                            {z.zone_code}
                          </span>
                          <span className="text-(--lg-ink-secondary)">{z.label}</span>
                        </div>
                        <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                          {z.area_ha.toFixed(2)} ha
                          {zoneTotal !== null
                            ? ` · ${zoneTotal} ${currentUnitSpec.totalUnit}`
                            : ""}
                        </span>
                      </div>

                      <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <Input
                          type="number"
                          min="0"
                          step="any"
                          aria-label={`${z.zone_code} ${tb("zoneRatesHeading")}`}
                          value={rateVal}
                          onChange={(e) =>
                            setZoneRateValues((prev) => ({ ...prev, [z.id]: e.target.value }))
                          }
                          placeholder={`${tv("rateInputPlaceholder")} (${currentUnitSpec.label})`}
                        />
                        <Input
                          value={zoneRationales[z.id] ?? ""}
                          onChange={(e) =>
                            setZoneRationales((prev) => ({ ...prev, [z.id]: e.target.value }))
                          }
                          placeholder={tv("rationalePlaceholder")}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div>
              <label
                htmlFor="vra-rx-notes"
                className="mb-1 block font-medium text-(--lg-ink-secondary)"
              >
                {tb("notesLabel")}
              </label>
              <Input
                id="vra-rx-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder={tb("notesPlaceholder")}
              />
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onOpenChange(false)}
                disabled={submitting}
              >
                {tc("cancel")}
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                {submitting ? tb("submittingButton") : tb("submitButton")}
              </Button>
            </div>
          </form>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
