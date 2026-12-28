# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from loamgrid_core.exports.domains import EXPORT_DOMAIN_REGISTRY

EXPORT_SCHEMA_VERSION = "1.0"
EXPORT_METHOD_VERSION = "research-export-v1.0"

NOTICE_ATTRIBUTIONS: tuple[dict[str, str], ...] = (
    {
        "provider": "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
        "attribution": "Contains modified Copernicus Sentinel data [2026].",
        "license": "Copernicus Sentinel Data Policy (free, full, and open access)",
        "terms_note": "EU, ESA, and Copernicus do not endorse LoamGrid or derivative outputs.",
    },
    {
        "provider": "Open-Meteo",
        "attribution": "Weather data by Open-Meteo.com (https://open-meteo.com/).",
        "license": "CC BY 4.0",
        "terms_note": (
            "Hosted free public API is strictly non-commercial; commercial deployments "
            "require a paid Open-Meteo license or self-hosting."
        ),
    },
    {
        "provider": "NASA POWER",
        "attribution": (
            "NASA Langley Research Center (LaRC) POWER Project funded through the "
            "NASA Earth Science/Applied Science Program (https://power.larc.nasa.gov/)."
        ),
        "license": "Public domain / U.S. Government work",
        "terms_note": "Acknowledgment requested in scientific outputs.",
    },
    {
        "provider": "ISRIC SoilGrids v2.0",
        "attribution": (
            "SoilGrids v2.0, ISRIC - World Soil Information "
            "(Poggio et al. 2021, https://soilgrids.org/)."
        ),
        "license": "CC BY 4.0",
        "terms_note": "250 m modeled global prediction; not a field laboratory assay.",
    },
    {
        "provider": "OpenStreetMap",
        "attribution": "© OpenStreetMap contributors (https://www.openstreetmap.org/copyright).",
        "license": "ODbL v1.0",
        "terms_note": "Visible attribution required in every map viewport.",
    },
    {
        "provider": "FAO Irrigation and Drainage Paper No. 56",
        "attribution": "Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). FAO-56 Crop Evapotranspiration.",
        "license": "Scientific methodological reference",
        "terms_note": "Reference Penman-Monteith ET0 and single crop coefficient methodology.",
    },
)


def _format_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.isoformat().replace("+00:00", "Z")


def build_provenance_manifest(
    *,
    export_id: uuid.UUID | str,
    farm_meta: Mapping[str, Any],
    requested_domains: Sequence[str],
    filters: Mapping[str, Any],
    domain_sources: Mapping[str, Sequence[str]],
    row_counts: Mapping[str, int],
    domain_metadata: Mapping[str, Mapping[str, Any]] | None = None,
    generated_at_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build the canonical provenance manifest embedded in GeoJSON, JSON, and CSV-ZIP exports."""
    resolved_dt = generated_at_utc or datetime.now(UTC)

    domain_entries: dict[str, Any] = {}
    for domain_key in requested_domains:
        desc = EXPORT_DOMAIN_REGISTRY.get(domain_key)
        if desc is None:
            continue
        source_ids = sorted({str(item) for item in domain_sources.get(domain_key, ()) if item})
        entry: dict[str, Any] = {
            "label": desc.label,
            "data_kind": desc.data_kind.value,
            "epistemic_badge": desc.epistemic_badge.value,
            "method_versions": list(desc.method_versions),
            "units": dict(desc.units),
            "source_ids": source_ids,
            "uncertainty_notes": desc.uncertainty_notes,
            "resampling_notes": desc.resampling_notes,
            "row_count": int(row_counts.get(domain_key, 0)),
        }
        extra_meta = domain_metadata.get(domain_key) if domain_metadata else None
        if extra_meta:
            for k, v in extra_meta.items():
                if k == "method_versions" and isinstance(v, (list, tuple)):
                    merged_versions = list(dict.fromkeys([*entry["method_versions"], *v]))
                    entry["method_versions"] = merged_versions
                else:
                    entry[k] = v
        domain_entries[domain_key] = entry

    return {
        "export_id": str(export_id),
        "schema_version": EXPORT_SCHEMA_VERSION,
        "method_version": EXPORT_METHOD_VERSION,
        "generated_at_utc": _format_utc(resolved_dt),
        "unit_system": "SI (canonical)",
        "crs": "EPSG:4326 (WGS84)",
        "farm": {
            "id": str(farm_meta.get("id", "")),
            "name": str(farm_meta.get("name", "")),
            "country_code": str(farm_meta.get("country_code", "")),
            "timezone": str(farm_meta.get("timezone", "")),
        },
        "filters": dict(filters),
        "requested_domains": list(requested_domains),
        "row_counts": {k: int(v) for k, v in sorted(row_counts.items())},
        "domains": domain_entries,
        "epistemic_guarantees": {
            "modeled_vs_measured_separation": (
                "ISRIC SoilGrids v2.0 global_model baselines (ESTIMATED) are strictly separated "
                "from verified soil_samples/soil_lab_results assays (MEASURED) and never blended."
            ),
            "unavailable_cloudy_null_preservation": (
                "Sentinel-2 L2A scenes below the SCL valid_pixel_fraction threshold remain "
                "UNAVAILABLE with null/blank spectral metrics rather than 0.0 or interpolated fills."
            ),
            "missing_inputs_null_preservation": (
                "FAO-56 water balance rows missing sowing_date, crop_preset, or weather records "
                "emit insufficient_inputs with null values and explicit missing_inputs lists."
            ),
            "synthetic_telemetry_isolation": (
                "Virtual simulator readings (data_kind='simulated', SYNTHETIC) are excluded by "
                "default and isolated into a dedicated file/key only when include_simulated_telemetry=true."
            ),
            "csv_formula_safety": (
                "String CSV cells beginning with '=', '+', '@', tab, CR, or non-numeric '-' are "
                "neutralized with a leading single quote to prevent spreadsheet formula execution."
            ),
        },
        "attributions": [dict(item) for item in NOTICE_ATTRIBUTIONS],
        "advisory_boundary_note": (
            "LoamGrid outputs support deciding what to inspect or calculate next. Modeled baselines, "
            "satellite spectral indices, and water-balance estimates must not be presented as "
            "physical field measurements or replace certified local agronomic advice."
        ),
    }


def render_attributions_txt(manifest: Mapping[str, Any]) -> str:
    """Render human-readable ATTRIBUTIONS.txt companion text for CSV-ZIP research bundles."""
    farm = manifest.get("farm", {})
    lines: list[str] = [
        "LoamGrid Reproducible Research Export — Provenance & Attributions",
        "==================================================================",
        f"Export ID:      {manifest.get('export_id', '')}",
        f"Schema Version: {manifest.get('schema_version', EXPORT_SCHEMA_VERSION)}",
        f"Method Version: {manifest.get('method_version', EXPORT_METHOD_VERSION)}",
        f"Generated UTC:  {manifest.get('generated_at_utc', '')}",
        f"Unit System:    {manifest.get('unit_system', 'SI (canonical)')}",
        f"CRS:            {manifest.get('crs', 'EPSG:4326 (WGS84)')}",
        f"Farm:           {farm.get('name', '')} ({farm.get('id', '')})",
        "",
        "EPISTEMIC INTEGRITY GUARANTEES",
        "------------------------------",
    ]
    guarantees = manifest.get("epistemic_guarantees", {})
    if isinstance(guarantees, Mapping):
        for key, desc in guarantees.items():
            lines.append(f"- {key}: {desc}")

    lines.extend(["", "EXTERNAL DATA ATTRIBUTIONS (NOTICE)", "-----------------------------------"])
    for idx, attr in enumerate(manifest.get("attributions", []), start=1):
        if not isinstance(attr, Mapping):
            continue
        lines.append(f"{idx}. {attr.get('provider', '')}")
        lines.append(f"   Attribution: {attr.get('attribution', '')}")
        lines.append(f"   License:     {attr.get('license', '')}")
        lines.append(f"   Notes:       {attr.get('terms_note', '')}")

    lines.extend(
        [
            "",
            "DECISION-SUPPORT BOUNDARY",
            "-------------------------",
            str(manifest.get("advisory_boundary_note", "")),
            "",
        ]
    )
    return "\n".join(lines)
