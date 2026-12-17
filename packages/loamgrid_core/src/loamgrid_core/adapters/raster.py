# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import RasterDeliveryMode, Settings


class RasterLayerDescriptor(BaseModel):
    """Typed MapLibre raster layer delivery descriptor."""

    model_config = ConfigDict(extra="forbid")

    mode: RasterDeliveryMode
    url: str
    bounds: tuple[float, float, float, float] = Field(
        description="WGS84 [west, south, east, north] bounds for MapLibre ImageSource",
    )
    mime_type: str
    native_resolution_m: float
    resampling_method: str | None = None


class RasterDeliveryAdapter:
    """Delivers clipped WebP presigned URLs or external TiTiler XYZ templates."""

    def __init__(
        self,
        *,
        mode: RasterDeliveryMode,
        storage_adapter: StorageAdapter,
        titiler_url: str | None = None,
    ) -> None:
        self.mode = mode
        self.storage_adapter = storage_adapter
        self.titiler_url = titiler_url.rstrip("/") if titiler_url else None

    def describe_layer(
        self,
        *,
        object_key: str,
        bounds: tuple[float, float, float, float],
        native_resolution_m: float,
        resampling_method: str | None = None,
        expires_in: int = 300,
    ) -> RasterLayerDescriptor:
        """Build a typed layer descriptor for MapLibre ImageSource or RasterTileSource."""
        if self.mode == "titiler":
            if not self.titiler_url:
                raise ValueError("TITILER_URL must be configured for titiler delivery mode.")
            cog_url = self.storage_adapter.presign_get(object_key, expires_in=expires_in)
            encoded_cog = quote(cog_url, safe="")
            tile_url = f"{self.titiler_url}/cog/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}.png?url={encoded_cog}"
            return RasterLayerDescriptor(
                mode="titiler",
                url=tile_url,
                bounds=bounds,
                mime_type="image/png",
                native_resolution_m=native_resolution_m,
                resampling_method=resampling_method,
            )

        presigned_url = self.storage_adapter.presign_get(object_key, expires_in=expires_in)
        return RasterLayerDescriptor(
            mode="webp_overlay",
            url=presigned_url,
            bounds=bounds,
            mime_type="image/webp",
            native_resolution_m=native_resolution_m,
            resampling_method=resampling_method,
        )


def create_raster_delivery_adapter(
    settings: Settings,
    storage_adapter: StorageAdapter,
) -> RasterDeliveryAdapter:
    """Construct RasterDeliveryAdapter from settings and storage adapter."""
    return RasterDeliveryAdapter(
        mode=settings.RASTER_DELIVERY_MODE,
        storage_adapter=storage_adapter,
        titiler_url=settings.TITILER_URL,
    )
