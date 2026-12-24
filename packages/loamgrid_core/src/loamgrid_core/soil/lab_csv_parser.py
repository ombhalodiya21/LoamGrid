# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime

LAB_CSV_METHOD_VERSION = "soil-lab-csv-v1.0"
LAB_CSV_MAX_BYTES = 2 * 1024 * 1024
LAB_CSV_MAX_ROWS = 250

REQUIRED_CSV_COLUMNS: tuple[str, ...] = (
    "sample_code",
    "sampled_at",
    "longitude",
    "latitude",
    "depth_top_cm",
    "depth_bottom_cm",
)

OPTIONAL_META_COLUMNS: tuple[str, ...] = (
    "lab_name",
    "lab_report_id",
    "lab_method",
    "notes",
)

TEXT_METADATA_COLUMNS: tuple[str, ...] = (
    "sample_code",
    *OPTIONAL_META_COLUMNS,
)

_FORMULA_TRIGGER_CHARS: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")


def has_csv_formula_injection(raw_value: str | None) -> bool:
    """Return True if a text metadata value starts with a spreadsheet formula trigger."""
    if not raw_value:
        return False
    if raw_value[0] in _FORMULA_TRIGGER_CHARS:
        return True
    stripped_spaces = raw_value.lstrip(" ")
    return bool(stripped_spaces) and stripped_spaces[0] in _FORMULA_TRIGGER_CHARS


@dataclass(frozen=True, slots=True)
class AnalyteSpec:
    """Validation bounds and canonical unit for a laboratory soil analyte."""

    code: str
    unit: str
    min_val: float
    max_val: float | None = None


ANALYTE_SPECS: dict[str, AnalyteSpec] = {
    "ph": AnalyteSpec(code="ph", unit="pH", min_val=0.0, max_val=14.0),
    "organic_carbon_pct": AnalyteSpec(code="organic_carbon_pct", unit="%", min_val=0.0, max_val=60.0),
    "clay_pct": AnalyteSpec(code="clay_pct", unit="%", min_val=0.0, max_val=100.0),
    "sand_pct": AnalyteSpec(code="sand_pct", unit="%", min_val=0.0, max_val=100.0),
    "silt_pct": AnalyteSpec(code="silt_pct", unit="%", min_val=0.0, max_val=100.0),
    "bulk_density_g_cm3": AnalyteSpec(
        code="bulk_density_g_cm3", unit="g/cm3", min_val=0.3, max_val=2.65
    ),
    "cec_cmol_kg": AnalyteSpec(code="cec_cmol_kg", unit="cmol(c)/kg", min_val=0.0, max_val=None),
    "nitrogen_ppm": AnalyteSpec(code="nitrogen_ppm", unit="ppm", min_val=0.0, max_val=None),
    "phosphorus_ppm": AnalyteSpec(code="phosphorus_ppm", unit="ppm", min_val=0.0, max_val=None),
    "potassium_ppm": AnalyteSpec(code="potassium_ppm", unit="ppm", min_val=0.0, max_val=None),
    "ec_ds_m": AnalyteSpec(code="ec_ds_m", unit="dS/m", min_val=0.0, max_val=None),
}

LAB_CSV_TEMPLATE_HEADERS: tuple[str, ...] = (
    *REQUIRED_CSV_COLUMNS,
    *OPTIONAL_META_COLUMNS,
    *ANALYTE_SPECS.keys(),
)


@dataclass(frozen=True, slots=True)
class CsvRowError:
    """Structured row/column validation error from bulk lab CSV import."""

    row_number: int
    column: str
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class ParsedLabSampleRow:
    """Validated physical soil sample and measured analyte map parsed from CSV."""

    row_number: int
    sample_code: str
    sampled_at: date
    longitude: float
    latitude: float
    depth_top_cm: int
    depth_bottom_cm: int
    lab_name: str | None
    lab_report_id: str | None
    lab_method: str | None
    notes: str | None
    analytes: dict[str, float]


@dataclass(frozen=True, slots=True)
class CsvParseResult:
    """Result of validating and parsing a laboratory soil CSV payload."""

    valid_rows: list[ParsedLabSampleRow]
    errors: list[CsvRowError]
    total_rows: int


def render_lab_csv_template() -> str:
    """Render a clean downloadable UTF-8 CSV template with one illustrative sample row."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(LAB_CSV_TEMPLATE_HEADERS)
    writer.writerow(
        [
            "S-2026-01",
            "2026-03-15",
            "70.80500",
            "22.30500",
            "0",
            "15",
            "Regional Soil Testing Lab",
            "LAB-2026-0412",
            "1:2.5 H2O pH; Walkley-Black OC; Olsen P",
            "Topsoil composite (5 sub-cores)",
            "7.4",
            "0.85",
            "32.0",
            "41.0",
            "27.0",
            "1.38",
            "21.4",
            "185.0",
            "18.5",
            "240.0",
            "0.42",
        ]
    )
    return buf.getvalue()


def _parse_float(raw: str) -> float | None:
    try:
        val = float(raw)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    return val


def _parse_int(raw: str) -> int | None:
    try:
        return int(raw)
    except ValueError:
        return None


def parse_lab_csv(
    csv_text: str,
    *,
    reference_date: date | None = None,
) -> CsvParseResult:
    """Parse and strictly validate a laboratory soil CSV string using Python stdlib csv."""
    raw_bytes = csv_text.encode("utf-8")
    if len(raw_bytes) > LAB_CSV_MAX_BYTES:
        return CsvParseResult(
            valid_rows=[],
            errors=[
                CsvRowError(
                    row_number=0,
                    column="file",
                    code="file_too_large",
                    message="CSV payload exceeds the 2 MB maximum size limit.",
                )
            ],
            total_rows=0,
        )

    cleaned_text = csv_text.lstrip("\ufeff")
    if not cleaned_text.strip():
        return CsvParseResult(
            valid_rows=[],
            errors=[
                CsvRowError(
                    row_number=1,
                    column="header",
                    code="empty_csv",
                    message="CSV payload is empty.",
                )
            ],
            total_rows=0,
        )

    reader = csv.DictReader(io.StringIO(cleaned_text))
    raw_fieldnames = reader.fieldnames
    if not raw_fieldnames:
        return CsvParseResult(
            valid_rows=[],
            errors=[
                CsvRowError(
                    row_number=1,
                    column="header",
                    code="missing_header",
                    message="CSV header row is missing.",
                )
            ],
            total_rows=0,
        )

    normalized_headers = [h.strip() for h in raw_fieldnames]
    allowed_headers = set(LAB_CSV_TEMPLATE_HEADERS)
    header_errors: list[CsvRowError] = []

    if len(set(normalized_headers)) != len(normalized_headers):
        header_errors.append(
            CsvRowError(
                row_number=1,
                column="header",
                code="duplicate_header",
                message="CSV contains duplicate column headers.",
            )
        )

    for req_col in REQUIRED_CSV_COLUMNS:
        if req_col not in normalized_headers:
            header_errors.append(
                CsvRowError(
                    row_number=1,
                    column=req_col,
                    code="missing_required_column",
                    message=f"Required column '{req_col}' is missing from CSV header.",
                )
            )

    for col in normalized_headers:
        if not col:
            header_errors.append(
                CsvRowError(
                    row_number=1,
                    column="header",
                    code="blank_header",
                    message="CSV header contains an empty column name.",
                )
            )
        elif col not in allowed_headers:
            header_errors.append(
                CsvRowError(
                    row_number=1,
                    column=col,
                    code="unrecognized_column",
                    message=f"Unrecognized CSV column '{col}'.",
                )
            )

    if header_errors:
        return CsvParseResult(valid_rows=[], errors=header_errors, total_rows=0)

    reader.fieldnames = normalized_headers
    today_utc = reference_date or datetime.now(UTC).date()
    valid_rows: list[ParsedLabSampleRow] = []
    errors: list[CsvRowError] = []
    seen_codes: set[str] = set()
    total_rows = 0

    for row_idx, raw_row in enumerate(reader, start=2):
        if None in raw_row:
            total_rows += 1
            errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="row",
                    code="extra_columns",
                    message="Row has more comma-separated values than header columns.",
                )
            )
            continue

        row = {k: (v.strip() if v is not None else "") for k, v in raw_row.items()}
        if not any(row.values()):
            continue

        total_rows += 1
        if total_rows > LAB_CSV_MAX_ROWS:
            errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="file",
                    code="too_many_rows",
                    message=f"CSV exceeds maximum {LAB_CSV_MAX_ROWS} data rows.",
                )
            )
            break

        row_errors: list[CsvRowError] = []

        for text_col in TEXT_METADATA_COLUMNS:
            raw_text_val = raw_row.get(text_col)
            if has_csv_formula_injection(raw_text_val):
                row_errors.append(
                    CsvRowError(
                        row_number=row_idx,
                        column=text_col,
                        code="formula_injection",
                        message=(
                            f"{text_col} cannot start with spreadsheet formula trigger "
                            "characters (=, +, -, @, tab, CR)."
                        ),
                    )
                )

        sample_code = row.get("sample_code", "")
        if not sample_code:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="sample_code",
                    code="missing_value",
                    message="sample_code is required.",
                )
            )
        elif len(sample_code) > 64:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="sample_code",
                    code="too_long",
                    message="sample_code exceeds 64 characters.",
                )
            )
        elif sample_code in seen_codes:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="sample_code",
                    code="duplicate_sample_code",
                    message=f"Duplicate sample_code '{sample_code}' in CSV.",
                )
            )
        else:
            seen_codes.add(sample_code)

        sampled_at_raw = row.get("sampled_at", "")
        sampled_at_val: date | None = None
        if not sampled_at_raw:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="sampled_at",
                    code="missing_value",
                    message="sampled_at (YYYY-MM-DD) is required.",
                )
            )
        else:
            try:
                sampled_at_val = date.fromisoformat(sampled_at_raw)
                if sampled_at_val > today_utc:
                    row_errors.append(
                        CsvRowError(
                            row_number=row_idx,
                            column="sampled_at",
                            code="future_date",
                            message="sampled_at cannot be in the future.",
                        )
                    )
            except ValueError:
                row_errors.append(
                    CsvRowError(
                        row_number=row_idx,
                        column="sampled_at",
                        code="invalid_date",
                        message="sampled_at must be an ISO YYYY-MM-DD date.",
                    )
                )

        lon_raw = row.get("longitude", "")
        lon_val = _parse_float(lon_raw) if lon_raw else None
        if lon_val is None or lon_val < -180.0 or lon_val > 180.0:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="longitude",
                    code="invalid_longitude",
                    message="longitude must be a finite number within [-180, 180].",
                )
            )

        lat_raw = row.get("latitude", "")
        lat_val = _parse_float(lat_raw) if lat_raw else None
        if lat_val is None or lat_val < -90.0 or lat_val > 90.0:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="latitude",
                    code="invalid_latitude",
                    message="latitude must be a finite number within [-90, 90].",
                )
            )

        top_raw = row.get("depth_top_cm", "")
        bottom_raw = row.get("depth_bottom_cm", "")
        top_val = _parse_int(top_raw) if top_raw else None
        bottom_val = _parse_int(bottom_raw) if bottom_raw else None
        if top_val is None or top_val < 0 or top_val >= 300:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="depth_top_cm",
                    code="invalid_depth",
                    message="depth_top_cm must be an integer in [0, 299].",
                )
            )
        if bottom_val is None or bottom_val <= 0 or bottom_val > 300:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="depth_bottom_cm",
                    code="invalid_depth",
                    message="depth_bottom_cm must be an integer in [1, 300].",
                )
            )
        if top_val is not None and bottom_val is not None and top_val >= bottom_val:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="depth_bottom_cm",
                    code="inverted_depth",
                    message="depth_bottom_cm must be strictly greater than depth_top_cm.",
                )
            )

        analytes: dict[str, float] = {}
        had_any_analyte_input = False
        for analyte_code, spec in ANALYTE_SPECS.items():
            raw_val = row.get(analyte_code, "")
            if not raw_val:
                continue
            had_any_analyte_input = True
            parsed_val = _parse_float(raw_val)
            if parsed_val is None:
                row_errors.append(
                    CsvRowError(
                        row_number=row_idx,
                        column=analyte_code,
                        code="invalid_number",
                        message=f"{analyte_code} must be a finite number.",
                    )
                )
                continue
            if parsed_val < spec.min_val or (
                spec.max_val is not None and parsed_val > spec.max_val
            ):
                bound_desc = (
                    f"[{spec.min_val}, {spec.max_val}]"
                    if spec.max_val is not None
                    else f">= {spec.min_val}"
                )
                row_errors.append(
                    CsvRowError(
                        row_number=row_idx,
                        column=analyte_code,
                        code="out_of_range",
                        message=f"{analyte_code} ({parsed_val}) must be {bound_desc} {spec.unit}.",
                    )
                )
                continue
            analytes[analyte_code] = parsed_val

        if not analytes and not had_any_analyte_input:
            row_errors.append(
                CsvRowError(
                    row_number=row_idx,
                    column="analytes",
                    code="missing_analytes",
                    message="At least one measured soil analyte value is required per row.",
                )
            )

        if "clay_pct" in analytes and "sand_pct" in analytes and "silt_pct" in analytes:
            texture_sum = analytes["clay_pct"] + analytes["sand_pct"] + analytes["silt_pct"]
            if texture_sum < 97.0 or texture_sum > 103.0:
                row_errors.append(
                    CsvRowError(
                        row_number=row_idx,
                        column="clay_pct",
                        code="invalid_texture_sum",
                        message=(
                            f"clay_pct + sand_pct + silt_pct sums to {texture_sum:.1f}%, "
                            "which must lie within [97.0, 103.0]%."
                        ),
                    )
                )

        if row_errors:
            errors.extend(row_errors)
            continue

        assert sampled_at_val is not None
        assert lon_val is not None
        assert lat_val is not None
        assert top_val is not None
        assert bottom_val is not None

        valid_rows.append(
            ParsedLabSampleRow(
                row_number=row_idx,
                sample_code=sample_code,
                sampled_at=sampled_at_val,
                longitude=lon_val,
                latitude=lat_val,
                depth_top_cm=top_val,
                depth_bottom_cm=bottom_val,
                lab_name=(row.get("lab_name") or None),
                lab_report_id=(row.get("lab_report_id") or None),
                lab_method=(row.get("lab_method") or None),
                notes=(row.get("notes") or None),
                analytes=analytes,
            )
        )

    return CsvParseResult(valid_rows=valid_rows, errors=errors, total_rows=total_rows)
