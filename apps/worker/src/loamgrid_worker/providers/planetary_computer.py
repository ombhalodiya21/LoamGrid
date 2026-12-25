# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import httpx
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.providers.base_client import BaseProviderClient
from loamgrid_core.providers.cache_keys import stac_discovery_cache_key
from loamgrid_core.providers.cache_service import ProviderCacheService
from loamgrid_core.providers.policies import get_provider_policy

PLANETARY_COMPUTER_STAC_SEARCH_URL = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PLANETARY_COMPUTER_SAS_TOKEN_URL = (
    "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-2-l2a"
)
SENTINEL2_COLLECTION = "sentinel-2-l2a"
SAS_TOKEN_CACHE_KEY = "sas:planetary_computer:sentinel-2-l2a"
SAS_TOKEN_TTL_SECONDS = 30 * 60
REQUIRED_BAND_ASSETS: tuple[str, ...] = ("B02", "B04", "B05", "B08", "B11", "SCL")

_STAC_ID_BASELINE_RE = re.compile(r"_N([0-9]{4})_")


@dataclass(frozen=True, slots=True)
class StacSceneCandidate:
    """Normalized Sentinel-2 L2A STAC item candidate."""

    stac_item_id: str
    collection: str
    acquired_at: datetime
    processing_baseline: str | None
    stac_cloud_cover_pct: float | None
    raw_assets: dict[str, dict[str, Any]]


@dataclass(frozen=True, slots=True)
class StacSearchBundle:
    """STAC discovery results paired with cache provenance."""

    items: list[StacSceneCandidate]
    cache_key: str
    from_cache: bool
    is_stale_cache: bool
    retrieved_at: datetime


@dataclass(frozen=True, slots=True)
class SignedBandAssets:
    """Signed band hrefs and optional STAC raster:bands scale/offset metadata."""

    band_hrefs: dict[str, str]
    band_raster_meta: dict[str, tuple[float | None, float | None]]


def _parse_iso_datetime(raw: object) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("STAC item is missing properties.datetime.")
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _extract_processing_baseline(item_id: str, props: dict[str, Any]) -> str | None:
    raw = props.get("s2:processing_baseline")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    match = _STAC_ID_BASELINE_RE.search(item_id)
    if match:
        digits = match.group(1)
        return f"{digits[:2]}.{digits[2:]}"
    return None


def _parse_stac_item(raw_item: dict[str, Any]) -> StacSceneCandidate | None:
    item_id = raw_item.get("id")
    if not isinstance(item_id, str) or not item_id.strip():
        return None
    props = raw_item.get("properties")
    assets = raw_item.get("assets")
    if not isinstance(props, dict) or not isinstance(assets, dict):
        return None

    acquired_at = _parse_iso_datetime(props.get("datetime"))
    cloud_raw = props.get("eo:cloud_cover")
    cloud_pct = float(cloud_raw) if isinstance(cloud_raw, (int, float)) else None
    baseline = _extract_processing_baseline(item_id, props)

    normalized_assets: dict[str, dict[str, Any]] = {}
    for band in REQUIRED_BAND_ASSETS:
        asset_obj = assets.get(band)
        if isinstance(asset_obj, dict) and isinstance(asset_obj.get("href"), str):
            normalized_assets[band] = asset_obj

    if len(normalized_assets) < len(REQUIRED_BAND_ASSETS):
        return None

    return StacSceneCandidate(
        stac_item_id=item_id.strip(),
        collection=str(raw_item.get("collection") or SENTINEL2_COLLECTION),
        acquired_at=acquired_at,
        processing_baseline=baseline,
        stac_cloud_cover_pct=cloud_pct,
        raw_assets=normalized_assets,
    )


def _append_sas_token(href: str, token: str) -> str:
    if not href.startswith(("http://", "https://")):
        return href
    if "sig=" in href or not token:
        return href
    clean_token = token.lstrip("?")
    separator = "&" if "?" in href else "?"
    return f"{href}{separator}{clean_token}"


class PlanetaryComputerProvider:
    """Microsoft Planetary Computer STAC + SAS connector built on BaseProviderClient."""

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
            policy=get_provider_policy("planetary_computer"),
            transport=transport,
            now_fn=self._now_fn,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> PlanetaryComputerProvider:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def search_sentinel2_scenes(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        parcel_bbox: Sequence[float],
        start_date: date,
        end_date: date,
        max_cloud_pct: float = 80.0,
        max_items: int = 6,
        force_refresh: bool = False,
    ) -> StacSearchBundle:
        """Search Planetary Computer STAC API for Sentinel-2 L2A scenes covering parcel_bbox."""
        cache_key = stac_discovery_cache_key(
            parcel_bbox,
            start_date,
            end_date,
            SENTINEL2_COLLECTION,
        )
        body: dict[str, Any] = {
            "collections": [SENTINEL2_COLLECTION],
            "bbox": [float(c) for c in parcel_bbox],
            "datetime": f"{start_date.isoformat()}T00:00:00Z/{end_date.isoformat()}T23:59:59Z",
            "query": {"eo:cloud_cover": {"lte": float(max_cloud_pct)}},
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
            "limit": int(max_items),
        }

        res = self._client.fetch_json(
            db_target,
            cache_key=cache_key,
            method="POST",
            url=PLANETARY_COMPUTER_STAC_SEARCH_URL,
            json_body=body,
            force_refresh=force_refresh,
        )

        raw_features = res.data.get("features")
        items: list[StacSceneCandidate] = []
        if isinstance(raw_features, list):
            for feat in raw_features:
                if not isinstance(feat, dict):
                    continue
                parsed = _parse_stac_item(feat)
                if parsed is not None:
                    items.append(parsed)

        items.sort(key=lambda item: item.acquired_at, reverse=True)
        return StacSearchBundle(
            items=items[:max_items],
            cache_key=cache_key,
            from_cache=res.from_cache,
            is_stale_cache=res.is_stale,
            retrieved_at=res.fetched_at,
        )

    def get_sas_token(
        self,
        db_target: Session | sessionmaker[Session],
        *,
        force_refresh: bool = False,
    ) -> str:
        """Fetch and cache the Planetary Computer SAS token with a 5-minute safety margin."""
        safety_margin_s = 300
        now_utc = self._now_fn()
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=UTC)

        res = self._client.fetch_json(
            db_target,
            cache_key=SAS_TOKEN_CACHE_KEY,
            method="GET",
            url=PLANETARY_COMPUTER_SAS_TOKEN_URL,
            ttl_seconds=SAS_TOKEN_TTL_SECONDS,
            force_refresh=force_refresh,
        )

        def _parse_expiry_ttl(payload: dict[str, Any]) -> tuple[datetime | None, int]:
            raw_expiry = payload.get("msft:expiry") or payload.get("expiry")
            if not isinstance(raw_expiry, str) or not raw_expiry.strip():
                return None, SAS_TOKEN_TTL_SECONDS
            try:
                expiry_dt = _parse_iso_datetime(raw_expiry)
            except ValueError:
                return None, SAS_TOKEN_TTL_SECONDS
            remaining = int((expiry_dt - now_utc).total_seconds())
            return expiry_dt, remaining

        expiry_dt, remaining_seconds = _parse_expiry_ttl(res.data)
        if res.from_cache and expiry_dt is not None and remaining_seconds <= safety_margin_s:
            res = self._client.fetch_json(
                db_target,
                cache_key=SAS_TOKEN_CACHE_KEY,
                method="GET",
                url=PLANETARY_COMPUTER_SAS_TOKEN_URL,
                ttl_seconds=SAS_TOKEN_TTL_SECONDS,
                force_refresh=True,
            )
            now_utc = self._now_fn()
            if now_utc.tzinfo is None:
                now_utc = now_utc.replace(tzinfo=UTC)
            expiry_dt, remaining_seconds = _parse_expiry_ttl(res.data)

        if not res.from_cache and expiry_dt is not None:
            safe_ttl = max(60, remaining_seconds - safety_margin_s)
            cache_svc = ProviderCacheService(now_fn=self._now_fn)
            self._client._run_db_tx(  # noqa: SLF001
                db_target,
                lambda s: cache_svc.set_cached(
                    s,
                    cache_key=SAS_TOKEN_CACHE_KEY,
                    provider="planetary_computer",
                    payload=res.data,
                    status_code=res.status_code,
                    ttl_seconds=safe_ttl,
                    metadata_json={"method": "GET"},
                    now=res.fetched_at,
                    commit=True,
                ),
            )

        token = res.data.get("token")
        return str(token).strip() if isinstance(token, str) else ""

    def sign_asset_hrefs(
        self,
        db_target: Session | sessionmaker[Session],
        item: StacSceneCandidate,
        *,
        force_refresh_sas: bool = False,
    ) -> SignedBandAssets:
        """Attach SAS tokens to remote Azure asset hrefs while keeping local paths untouched."""
        has_remote_href = any(
            str(asset.get("href", "")).startswith(("http://", "https://"))
            for asset in item.raw_assets.values()
        )
        token = (
            self.get_sas_token(db_target, force_refresh=force_refresh_sas)
            if has_remote_href
            else ""
        )

        band_hrefs: dict[str, str] = {}
        band_raster_meta: dict[str, tuple[float | None, float | None]] = {}

        for band in REQUIRED_BAND_ASSETS:
            asset = item.raw_assets[band]
            raw_href = str(asset["href"])
            band_hrefs[band] = _append_sas_token(raw_href, token) if has_remote_href else raw_href

            scale_val: float | None = None
            offset_val: float | None = None
            raster_bands = asset.get("raster:bands")
            if isinstance(raster_bands, list) and raster_bands and isinstance(raster_bands[0], dict):
                rb0 = raster_bands[0]
                if isinstance(rb0.get("scale"), (int, float)):
                    scale_val = float(rb0["scale"])
                if isinstance(rb0.get("offset"), (int, float)):
                    offset_val = float(rb0["offset"])
            band_raster_meta[band] = (scale_val, offset_val)

        return SignedBandAssets(
            band_hrefs=band_hrefs,
            band_raster_meta=band_raster_meta,
        )
