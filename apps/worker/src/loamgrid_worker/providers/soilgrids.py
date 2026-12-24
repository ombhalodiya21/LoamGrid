# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.providers.base_client import BaseProviderClient
from loamgrid_core.providers.cache_keys import soilgrids_cache_key
from loamgrid_core.providers.policies import get_provider_policy
from loamgrid_core.soil.soilgrids_units import (
    SOILGRIDS_DEPTHS,
    SOILGRIDS_PROPERTY_SPECS,
    ParsedSoilEstimate,
    parse_soilgrids_v2_payload,
)

SOILGRIDS_QUERY_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"
SOILGRIDS_PROPERTIES: tuple[str, ...] = tuple(SOILGRIDS_PROPERTY_SPECS.keys())
SOILGRIDS_DEPTHS_LIST: tuple[str, ...] = tuple(label for label, _, _ in SOILGRIDS_DEPTHS)
SOILGRIDS_VALUES_LIST: tuple[str, ...] = ("mean", "Q0.05", "Q0.5", "Q0.95", "uncertainty")


@dataclass(frozen=True, slots=True)
class SoilGridsFetchBundle:
    """Parsed ISRIC SoilGrids v2.0 baseline estimates and cache provenance."""

    estimates: list[ParsedSoilEstimate]
    spatial_cell_key: str
    query_lon: float
    query_lat: float
    from_cache: bool
    is_stale_cache: bool
    retrieved_at: datetime
    source_identifier: str


class SoilGridsProvider:
    """ISRIC SoilGrids v2.0 REST connector backed by Phase 7 BaseProviderClient."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        client: BaseProviderClient | None = None,
        now_fn: Any | None = None,
    ) -> None:
        self._now_fn = now_fn or (lambda: datetime.now(UTC))
        self._owns_client = client is None
        self._client = client or BaseProviderClient(
            policy=get_provider_policy("soilgrids"),
            transport=transport,
            now_fn=self._now_fn,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> SoilGridsProvider:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def fetch_parcel_baseline(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        lat: float,
        lon: float,
        force_refresh: bool = False,
    ) -> SoilGridsFetchBundle:
        """Fetch and parse all 8 SoilGrids v2.0 properties across 6 depths with 90-day cell caching."""
        cell_key = soilgrids_cache_key(
            lat,
            lon,
            SOILGRIDS_PROPERTIES,
            SOILGRIDS_DEPTHS_LIST,
        )
        params: dict[str, Any] = {
            "lon": round(lon, 5),
            "lat": round(lat, 5),
            "property": list(SOILGRIDS_PROPERTIES),
            "depth": list(SOILGRIDS_DEPTHS_LIST),
            "value": list(SOILGRIDS_VALUES_LIST),
        }

        res = self._client.fetch_json(
            db_target,
            cache_key=cell_key,
            method="GET",
            url=SOILGRIDS_QUERY_URL,
            params=params,
            force_refresh=force_refresh,
        )
        estimates = parse_soilgrids_v2_payload(res.data)
        return SoilGridsFetchBundle(
            estimates=estimates,
            spatial_cell_key=cell_key,
            query_lon=round(lon, 5),
            query_lat=round(lat, 5),
            from_cache=res.from_cache,
            is_stale_cache=res.is_stale,
            retrieved_at=res.fetched_at,
            source_identifier=cell_key,
        )
