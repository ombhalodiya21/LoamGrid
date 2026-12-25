# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime
from enum import Enum
from typing import Any

_FORMULA_PREFIX_CHARS = ("=", "+", "@", "\t", "\r")


def _neutralize_formula_string(raw: str) -> str:
    cleaned = raw.replace("\x00", "")
    if not cleaned:
        return ""

    if cleaned[0] in _FORMULA_PREFIX_CHARS:
        return f"'{cleaned}"

    trimmed_non_tab = cleaned.lstrip(" \n")
    if trimmed_non_tab and trimmed_non_tab[0] in ("\t", "\r"):
        return f"'{cleaned}"

    trimmed = cleaned.lstrip(" \t\r\n")
    if trimmed and trimmed[0] in _FORMULA_PREFIX_CHARS:
        return f"'{cleaned}"

    if trimmed.startswith("-"):
        candidate = trimmed.strip()
        if "_" in candidate:
            return f"'{cleaned}"
        try:
            parsed = float(candidate)
        except ValueError:
            return f"'{cleaned}"
        if not math.isfinite(parsed):
            return f"'{cleaned}"

    return cleaned


def sanitize_csv_cell(value: Any) -> str:
    """Format a cell safely for CSV output while neutralizing spreadsheet formula injection.

    - None -> "" (never "0" or "None")
    - bool -> "true" / "false"
    - datetime -> UTC ISO-8601 with 'Z'
    - date -> ISO-8601 YYYY-MM-DD
    - int / float -> finite string representation (non-finite -> "")
    - dict / list -> compact deterministic JSON passed through formula neutralization
    - str -> strips null bytes and prefixes dangerous leading '=', '+', '@', '\\t', '\\r',
      or non-numeric '-' tokens with a single quote "'".
    """
    if value is None:
        return ""
    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return dt.isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return str(value)
    if isinstance(value, (dict, list, tuple)):
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return _neutralize_formula_string(encoded)
    return _neutralize_formula_string(str(value))
