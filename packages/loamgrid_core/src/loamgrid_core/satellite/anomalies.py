# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

SPECTRAL_ANOMALY_METHOD_VERSION = "spectral-change-screen-v1.0"
MAX_CONSECUTIVE_PASS_GAP_DAYS = 45

ANOMALY_INSPECTION_BOUNDARY_NOTE = (
    "Satellite index shift indicates a parcel worth inspecting in the field; "
    "verify irrigation, pests, or harvest activity before acting."
)


@dataclass(frozen=True, slots=True)
class SpectralPassSnapshot:
    """Normalized ready-scene summary snapshot for pure-Python change screening."""

    scene_id: uuid.UUID
    stac_item_id: str
    acquired_at: datetime
    status: str
    valid_pixel_fraction: float
    means_by_index: dict[str, float | None]
    native_resolution_by_index: dict[str, int]


@dataclass(frozen=True, slots=True)
class SpectralAnomalyAlert:
    """Evidence-linked spectral change screening alert across consecutive valid passes."""

    rule_code: Literal["ndmi_drop", "ndvi_drop", "ndre_drop"]
    index_code: Literal["ndmi", "ndvi", "ndre"]
    severity: Literal["inspect", "elevated"]
    title: str
    reason: str
    advisory_boundary_note: str
    current_scene_id: uuid.UUID
    previous_scene_id: uuid.UUID
    current_stac_item_id: str
    previous_stac_item_id: str
    current_acquired_at: datetime
    previous_acquired_at: datetime
    current_valid_pixel_fraction: float
    previous_valid_pixel_fraction: float
    previous_value: float
    current_value: float
    delta_value: float
    threshold_triggered: float
    native_resolution_m: int
    days_between_passes: float
    method_version: str


_SCREENING_RULES: tuple[
    tuple[
        Literal["ndmi_drop", "ndvi_drop", "ndre_drop"],
        Literal["ndmi", "ndvi", "ndre"],
        float,
        float | None,
        int,
        str,
    ],
    ...,
] = (
    (
        "ndmi_drop",
        "ndmi",
        -0.08,
        -0.15,
        20,
        "Canopy Water Stress (NDMI drop)",
    ),
    (
        "ndvi_drop",
        "ndvi",
        -0.10,
        -0.18,
        10,
        "Canopy Vigor Drop (NDVI drop)",
    ),
    (
        "ndre_drop",
        "ndre",
        -0.08,
        None,
        20,
        "Red-Edge Chlorophyll Drop (NDRE drop)",
    ),
)


def screen_spectral_anomalies(
    passes: Sequence[SpectralPassSnapshot],
    *,
    max_gap_days: int = MAX_CONSECUTIVE_PASS_GAP_DAYS,
) -> list[SpectralAnomalyAlert]:
    """Screen consecutive valid Sentinel-2 passes for evidence-linked index drops.

    Cloud-blocked or failed scenes (`status != "ready"`) are excluded strictly before
    pairing consecutive valid acquisitions so cloud gaps never trigger false alerts.
    """
    ready_passes = sorted(
        (p for p in passes if p.status == "ready"),
        key=lambda p: (p.acquired_at, str(p.scene_id)),
    )
    if len(ready_passes) < 2:
        return []

    alerts: list[SpectralAnomalyAlert] = []
    for idx in range(1, len(ready_passes)):
        prev_pass = ready_passes[idx - 1]
        curr_pass = ready_passes[idx]
        gap_days = (curr_pass.acquired_at - prev_pass.acquired_at).total_seconds() / 86400.0
        if gap_days <= 0.0 or gap_days > float(max_gap_days):
            continue

        for (
            rule_code,
            index_code,
            inspect_thresh,
            elevated_thresh,
            default_res_m,
            title,
        ) in _SCREENING_RULES:
            prev_val = prev_pass.means_by_index.get(index_code)
            curr_val = curr_pass.means_by_index.get(index_code)
            if prev_val is None or curr_val is None:
                continue

            delta = round(curr_val - prev_val, 5)
            if delta > inspect_thresh:
                continue

            severity: Literal["inspect", "elevated"] = (
                "elevated"
                if elevated_thresh is not None and delta <= elevated_thresh
                else "inspect"
            )
            native_res = curr_pass.native_resolution_by_index.get(index_code, default_res_m)

            if index_code == "ndmi":
                res_note = (
                    f"Measured on 20 m native SWIR (B11) resampled bilinearly to 10 m; "
                    f"valid pixels {prev_pass.valid_pixel_fraction * 100:.1f}% -> "
                    f"{curr_pass.valid_pixel_fraction * 100:.1f}%."
                )
            elif index_code == "ndre":
                res_note = (
                    f"Measured on 20 m native red-edge (B05) resampled bilinearly to 10 m; "
                    f"valid pixels {prev_pass.valid_pixel_fraction * 100:.1f}% -> "
                    f"{curr_pass.valid_pixel_fraction * 100:.1f}%."
                )
            else:
                res_note = (
                    f"Measured on 10 m native NIR/Red bands; "
                    f"valid pixels {prev_pass.valid_pixel_fraction * 100:.1f}% -> "
                    f"{curr_pass.valid_pixel_fraction * 100:.1f}%."
                )

            threshold_triggered = (
                elevated_thresh
                if severity == "elevated" and elevated_thresh is not None
                else inspect_thresh
            )
            reason = (
                f"{index_code.upper()} shifted {delta:+.3f} ({prev_val:.3f} -> {curr_val:.3f}) "
                f"over {gap_days:.1f} days between {prev_pass.acquired_at.date().isoformat()} and "
                f"{curr_pass.acquired_at.date().isoformat()}, crossing the {threshold_triggered:+.2f} "
                f"screening threshold. {res_note}"
            )

            alerts.append(
                SpectralAnomalyAlert(
                    rule_code=rule_code,
                    index_code=index_code,
                    severity=severity,
                    title=title,
                    reason=reason,
                    advisory_boundary_note=ANOMALY_INSPECTION_BOUNDARY_NOTE,
                    current_scene_id=curr_pass.scene_id,
                    previous_scene_id=prev_pass.scene_id,
                    current_stac_item_id=curr_pass.stac_item_id,
                    previous_stac_item_id=prev_pass.stac_item_id,
                    current_acquired_at=curr_pass.acquired_at,
                    previous_acquired_at=prev_pass.acquired_at,
                    current_valid_pixel_fraction=curr_pass.valid_pixel_fraction,
                    previous_valid_pixel_fraction=prev_pass.valid_pixel_fraction,
                    previous_value=round(prev_val, 5),
                    current_value=round(curr_val, 5),
                    delta_value=delta,
                    threshold_triggered=threshold_triggered,
                    native_resolution_m=native_res,
                    days_between_passes=round(gap_days, 2),
                    method_version=SPECTRAL_ANOMALY_METHOD_VERSION,
                )
            )

    alerts.sort(key=lambda a: (a.current_acquired_at, abs(a.delta_value)), reverse=True)
    return alerts
