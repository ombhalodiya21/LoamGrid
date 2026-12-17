# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ErrorDetail,
    ErrorEnvelope,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)


def test_canonical_enums_match_contract() -> None:
    assert [e.value for e in DataKind] == [
        "observed",
        "forecast",
        "reanalysis",
        "satellite_derived",
        "global_model",
        "lab_measured",
        "simulated",
    ]
    assert [e.value for e in EpistemicBadge] == [
        "ESTIMATED",
        "MEASURED",
        "SYNTHETIC",
        "PROVISIONAL",
        "INSUFFICIENT_INPUTS",
        "UNAVAILABLE",
    ]


def test_provenance_envelope_forbids_unknown_fields() -> None:
    now = datetime(2026, 7, 14, 11, 4, 22, tzinfo=UTC)
    valid = ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.ESTIMATED,
        source_name="Copernicus Sentinel-2 L2A",
        source_identifier="S2A_MSIL2A_20260714T052651",
        source_citation="Contains modified Copernicus Sentinel data [2026].",
        retrieved_at=now,
        observed_at=ObservedTimeRange(start=now, end=now),
        method_name="Sentinel-2 L2A NDMI with SCL cloud/shadow masking",
        method_version="ndmi-scl-v1.0.0",
        spatial_resolution_m=20.0,
        resampling_method="bilinear",
        uncertainty=UncertaintySpec(
            metric="iqr",
            value=0.118,
            unit="index_units",
            valid_pixel_fraction=0.9587,
        ),
        assumptions=["Minimum valid_pixel_fraction threshold of 0.60 satisfied."],
        missing_inputs=[],
        advisory_boundary_note="Remote-sensing indicator only.",
    )
    assert valid.spatial_resolution_m == 20.0

    with pytest.raises(ValidationError):
        ProvenanceEnvelope(
            **valid.model_dump(),
            unexpected_extra_field="forbidden",  # type: ignore[call-arg]
        )


def test_error_envelope_forbids_unknown_fields() -> None:
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code="invalid_input",
            message="Invalid field",
            request_id="req-123",
            details={"field": "sowing_date"},
        )
    )
    assert envelope.error.code == "invalid_input"

    with pytest.raises(ValidationError):
        ErrorEnvelope(
            error=ErrorDetail(
                code="invalid_input",
                message="Invalid field",
                request_id="req-123",
                extra_key="nope",  # type: ignore[call-arg]
            )
        )
