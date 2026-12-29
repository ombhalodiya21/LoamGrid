# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
from collections.abc import Sequence

ZONE_METHOD_VERSION = "management-zones-kmeans-v1.0"
ALLOWED_ZONE_INDICES: tuple[str, ...] = ("ndvi", "ndmi", "evi", "ndre")
_ALLOWED_ZONE_INDEX_SET: frozenset[str] = frozenset(ALLOWED_ZONE_INDICES)
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Accessible sequential daylight palettes from low vigor/moisture (terracotta)
# to high vigor/moisture (Deep Field Pine #155734).
DAYLIGHT_ZONE_PALETTES: dict[int, tuple[str, ...]] = {
    2: ("#C96D4B", "#155734"),
    3: ("#C96D4B", "#D9A441", "#155734"),
    4: ("#C96D4B", "#D9A441", "#4F9D54", "#155734"),
    5: ("#C96D4B", "#E08E45", "#D9A441", "#1DB954", "#155734"),
}

_TIER_LABELS: dict[int, tuple[str, ...]] = {
    2: ("Low", "High"),
    3: ("Low", "Moderate", "High"),
    4: ("Low", "Low-Moderate", "Moderate-High", "High"),
    5: ("Very Low", "Low", "Moderate", "High", "Very High"),
}


def validate_hex_color(color_hex: str) -> str:
    """Validate and normalize a #RRGGBB daylight hex color string."""
    cleaned = color_hex.strip()
    if not _HEX_COLOR_RE.match(cleaned):
        raise ValueError(
            f"Invalid color_hex {color_hex!r}; expected #RRGGBB hexadecimal format."
        )
    return cleaned.upper()


def canonical_index_codes(index_codes: Sequence[str]) -> list[str]:
    """Normalize and validate 1..2 allowed Sentinel-2 index codes preserving order."""
    if not index_codes:
        raise ValueError("At least one spectral index code is required.")
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in index_codes:
        code = str(raw).strip().lower()
        if code not in _ALLOWED_ZONE_INDEX_SET:
            raise ValueError(
                f"Unsupported zone index code {raw!r}; allowed: {', '.join(ALLOWED_ZONE_INDICES)}."
            )
        if code not in seen:
            seen.add(code)
            normalized.append(code)
    if len(normalized) > 2:
        raise ValueError("At most two spectral index codes may be combined for management zones.")
    return normalized


def resolve_composite_resolution(index_codes: Sequence[str]) -> tuple[int, str]:
    """Return (effective_native_resolution_m, resampling_method) for a zone composite."""
    normalized = canonical_index_codes(index_codes)
    if "ndmi" in normalized or "ndre" in normalized:
        return 20, "bilinear"
    return 10, "native_10m"


def default_zone_palette(total_zones: int) -> tuple[str, ...]:
    """Return the canonical sequential daylight palette for k in 2..5."""
    if total_zones not in DAYLIGHT_ZONE_PALETTES:
        raise ValueError(f"Supported zone counts are 2..5, got {total_zones}.")
    return DAYLIGHT_ZONE_PALETTES[total_zones]


def default_zone_label(rank: int, total_zones: int, primary_index: str) -> str:
    """Build a calm, factual agronomic label for rank (1..total_zones)."""
    if total_zones not in _TIER_LABELS:
        raise ValueError(f"Supported zone counts are 2..5, got {total_zones}.")
    if rank < 1 or rank > total_zones:
        raise ValueError(f"Zone rank {rank} out of bounds 1..{total_zones}.")
    tier = _TIER_LABELS[total_zones][rank - 1]
    idx_upper = primary_index.strip().upper()
    return f"Zone {rank} — {tier} {idx_upper}"
