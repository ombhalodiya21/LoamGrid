# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta

ALLOWED_IMAGE_MIME_TYPES: frozenset[str] = frozenset(
    {"image/jpeg", "image/png", "image/webp"}
)

MAX_GPS_ACCURACY_M = 50_000.0
MAX_OBSERVED_FUTURE_SKEW_MINUTES = 10
MAX_TAGS_PER_EVENT = 10
MAX_TAG_LENGTH = 32

_SAFE_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_SAFE_NAME_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def sniff_image_mime_type(header_bytes: bytes) -> str | None:
    """Strictly sniff JPEG, PNG, or WebP from leading binary magic bytes.

    Rejects SVG, HTML, PDF, GIF, scripts, and disguised text/executables by returning None.
    """
    if not header_bytes:
        return None
    if len(header_bytes) >= 3 and header_bytes[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(header_bytes) >= 8 and header_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if (
        len(header_bytes) >= 12
        and header_bytes[:4] == b"RIFF"
        and header_bytes[8:12] == b"WEBP"
    ):
        return "image/webp"
    return None


def mime_to_extension(mime_type: str) -> str:
    """Map a verified image MIME type to a canonical file extension."""
    if mime_type == "image/jpeg":
        return "jpg"
    if mime_type == "image/png":
        return "png"
    if mime_type == "image/webp":
        return "webp"
    raise ValueError(f"Unsupported image MIME type: {mime_type}")


def sanitize_attachment_filename(name: str) -> str:
    """Strip path traversal, control characters, and unsafe characters from upload filenames."""
    cleaned = _CONTROL_CHARS_RE.sub("", name or "").replace("\\", "/")
    basename = cleaned.rsplit("/", 1)[-1].strip()
    basename = basename.replace("..", "")
    safe = _SAFE_NAME_CHARS_RE.sub("_", basename).lstrip("._").rstrip(".")
    if not safe or not safe.strip("._-"):
        return "photo.bin"
    if len(safe) > 160:
        if "." in safe:
            stem, ext = safe.rsplit(".", 1)
            ext = ext[:10]
            stem = stem[: max(1, 160 - len(ext) - 1)].rstrip(".") or "photo"
            safe = f"{stem}.{ext}"
        else:
            safe = safe[:160]
    return safe


def validate_gps_accuracy_m(value: float | None) -> float | None:
    """Validate optional GPS horizontal accuracy radius in meters [0.0, 50000.0]."""
    if value is None:
        return None
    if not math.isfinite(value) or value < 0.0 or value > MAX_GPS_ACCURACY_M:
        raise ValueError(
            f"gps_accuracy_m must be finite and within [0.0, {MAX_GPS_ACCURACY_M:.0f}] meters."
        )
    return round(float(value), 2)


def validate_observed_at_utc(
    value: datetime,
    *,
    now: datetime | None = None,
) -> datetime:
    """Ensure observed_at is timezone-aware UTC and not > 10 minutes in the future."""
    if value.tzinfo is None:
        raise ValueError("observed_at must include an explicit timezone offset (UTC recommended).")
    utc_val = value.astimezone(UTC)
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    if utc_val > ref_now + timedelta(minutes=MAX_OBSERVED_FUTURE_SKEW_MINUTES):
        raise ValueError(
            f"observed_at cannot be more than {MAX_OBSERVED_FUTURE_SKEW_MINUTES} minutes in the future."
        )
    return utc_val


def validate_scouting_tags(raw_tags: list[str] | None) -> list[str]:
    """Normalize and bound up to 10 short lowercase scouting tags."""
    if not raw_tags:
        return []
    if len(raw_tags) > MAX_TAGS_PER_EVENT:
        raise ValueError(f"At most {MAX_TAGS_PER_EVENT} tags are allowed per field event.")
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in raw_tags:
        candidate = raw.strip().lower().replace(" ", "_")
        if not candidate:
            continue
        if len(candidate) > MAX_TAG_LENGTH:
            raise ValueError(f"Each tag must be at most {MAX_TAG_LENGTH} characters.")
        if not _SAFE_TAG_RE.match(candidate):
            raise ValueError(
                f"Tag {raw!r} must start with [a-z0-9] and use only [a-z0-9_-]."
            )
        if candidate not in seen:
            seen.add(candidate)
            normalized.append(candidate)
    return normalized
