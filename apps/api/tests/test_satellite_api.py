# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import tomllib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.deps import get_raster_delivery_adapter
from loamgrid_core.adapters.raster import RasterDeliveryAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    RasterAssetKind,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.security import create_access_token, hash_password

SAMPLE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [70.800, 22.300],
            [70.810, 22.300],
            [70.810, 22.310],
            [70.800, 22.310],
            [70.800, 22.300],
        ]
    ],
}


def _create_user(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
    display_name: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=email.lower(),
            password_hash=hash_password("SatelliteApi2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_satellite_history(
    session_factory: sessionmaker[Session],
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    now = datetime(2026, 12, 20, 5, 30, 0, tzinfo=UTC)
    t_prev = now - timedelta(days=10)
    t_cloud = now - timedelta(days=5)
    t_curr = now

    with session_factory() as db:
        s_prev = SatelliteScene(
            parcel_id=parcel_id,
            farm_id=farm_id,
            stac_item_id="S2A_MSIL2A_20261210T053000_N0511_R105_T42QWF_20261210T080000",
            acquired_at=t_prev,
            processing_baseline="05.11",
            stac_cloud_cover_pct=4.0,
            scl_mask_version="scl-mask-v1.0",
            scl_excluded_classes=[0, 1, 3, 8, 9, 10, 11],
            total_parcel_pixels=400,
            valid_parcel_pixels=380,
            valid_pixel_fraction=0.95,
            cloud_shadow_fraction=0.05,
            nodata_fraction=0.0,
            min_valid_fraction_threshold=0.50,
            status=SatelliteSceneStatus.READY,
            retrieved_at=t_prev + timedelta(hours=1),
        )
        s_cloud = SatelliteScene(
            parcel_id=parcel_id,
            farm_id=farm_id,
            stac_item_id="S2B_MSIL2A_20261215T053000_N0511_R105_T42QWF_20261215T080000",
            acquired_at=t_cloud,
            processing_baseline="05.11",
            stac_cloud_cover_pct=78.0,
            scl_mask_version="scl-mask-v1.0",
            scl_excluded_classes=[0, 1, 3, 8, 9, 10, 11],
            total_parcel_pixels=400,
            valid_parcel_pixels=88,
            valid_pixel_fraction=0.22,
            cloud_shadow_fraction=0.78,
            nodata_fraction=0.0,
            min_valid_fraction_threshold=0.50,
            status=SatelliteSceneStatus.UNAVAILABLE_CLOUDY,
            unavailable_reason="Valid parcel pixels 22.0% below 50% threshold (78.0% cloud/shadow masked).",
            retrieved_at=t_cloud + timedelta(hours=1),
        )
        s_curr = SatelliteScene(
            parcel_id=parcel_id,
            farm_id=farm_id,
            stac_item_id="S2A_MSIL2A_20261220T053000_N0511_R105_T42QWF_20261220T080000",
            acquired_at=t_curr,
            processing_baseline="05.11",
            stac_cloud_cover_pct=6.0,
            scl_mask_version="scl-mask-v1.0",
            scl_excluded_classes=[0, 1, 3, 8, 9, 10, 11],
            total_parcel_pixels=400,
            valid_parcel_pixels=368,
            valid_pixel_fraction=0.92,
            cloud_shadow_fraction=0.08,
            nodata_fraction=0.0,
            min_valid_fraction_threshold=0.50,
            status=SatelliteSceneStatus.READY,
            retrieved_at=t_curr + timedelta(hours=1),
        )
        db.add_all([s_prev, s_cloud, s_curr])
        db.flush()

        # NDMI dropped -0.14 (0.34 -> 0.20) across the valid passes while ignoring intervening cloud pass
        prev_means = {"ndvi": 0.65, "ndmi": 0.34, "evi": 0.48, "ndre": 0.44}
        curr_means = {"ndvi": 0.61, "ndmi": 0.20, "evi": 0.45, "ndre": 0.41}

        for scene_obj, means_map in ((s_prev, prev_means), (s_curr, curr_means)):
            for idx_code, mean_val in means_map.items():
                native_res = 20 if idx_code in ("ndmi", "ndre") else 10
                resampling = "bilinear" if native_res == 20 else "native_10m"
                db.add(
                    IndexSummary(
                        scene_id=scene_obj.id,
                        parcel_id=parcel_id,
                        farm_id=farm_id,
                        index_code=SpectralIndexCode(idx_code),
                        native_resolution_m=native_res,
                        resampling_method=resampling,
                        method_version=f"{idx_code}-scl-v1.0.0",
                        valid_pixel_count=scene_obj.valid_parcel_pixels,
                        valid_pixel_fraction=scene_obj.valid_pixel_fraction,
                        mean_value=mean_val,
                        median_value=mean_val,
                        std_value=0.03,
                        min_value=mean_val - 0.08,
                        max_value=mean_val + 0.08,
                        p10_value=mean_val - 0.05,
                        p25_value=mean_val - 0.02,
                        p75_value=mean_val + 0.02,
                        p90_value=mean_val + 0.05,
                    )
                )
                for kind, ext, mime, epsg, bytes_sz in (
                    (
                        RasterAssetKind.COG_FLOAT32,
                        "tif",
                        "image/tiff; application=geotiff; profile=cloud-optimized",
                        32642,
                        512 * 1024,
                    ),
                    (
                        RasterAssetKind.OVERLAY_WEBP,
                        "webp",
                        "image/webp",
                        3857,
                        16 * 1024,
                    ),
                ):
                    db.add(
                        RasterAsset(
                            scene_id=scene_obj.id,
                            parcel_id=parcel_id,
                            farm_id=farm_id,
                            index_code=SpectralIndexCode(idx_code),
                            asset_kind=kind,
                            object_key=f"satellite/{farm_id}/{parcel_id}/{scene_obj.stac_item_id}/{idx_code}.{ext}",
                            mime_type=mime,
                            byte_size=bytes_sz,
                            sha256_checksum="a" * 64,
                            crs_epsg=epsg,
                            native_resolution_m=native_res,
                            output_resolution_m=10,
                            resampling_method=resampling,
                            bounds_wgs84=[70.8, 22.3, 70.81, 22.31],
                            width_px=100,
                            height_px=100,
                            nodata_value=-9999.0 if kind == RasterAssetKind.COG_FLOAT32 else None,
                            color_ramp_version=(
                                "daylight-ramp-v1.0" if kind == RasterAssetKind.OVERLAY_WEBP else None
                            ),
                        )
                    )

        db.commit()
        return s_prev.id, s_cloud.id, s_curr.id


def test_satellite_api_provenance_delivery_anomalies_quota_and_bola(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email_adapter, settings = test_context
    _, admin_token = _create_user(
        session_factory, settings, email="sat-admin@example.org", display_name="Admin"
    )
    _, outsider_token = _create_user(
        session_factory, settings, email="sat-outsider@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Sat Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Sat Block A", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    s_prev_id, s_cloud_id, s_curr_id = _seed_satellite_history(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
    )

    # 1. GET /satellite/scenes -> Copernicus citation + chronological newest first
    scenes_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/satellite/scenes",
        headers=_headers(admin_token),
    )
    assert scenes_resp.status_code == 200
    scenes_body = scenes_resp.json()
    assert "Contains modified Copernicus Sentinel data [2026]" in scenes_body["provenance"]["source_citation"]
    items = scenes_body["data"]["items"]
    assert len(items) == 3
    assert items[0]["id"] == str(s_curr_id)
    assert items[0]["epistemic_badge"] == "ESTIMATED"
    assert items[1]["id"] == str(s_cloud_id)
    assert items[1]["status"] == "unavailable_cloudy"
    assert items[1]["epistemic_badge"] == "UNAVAILABLE"
    assert items[1]["summaries"] == []

    # 2. GET /satellite/scenes/{id} -> webp_overlay mode & empty delivery for cloudy scene
    detail_curr = client.get(
        f"/api/v1/parcels/{parcel_id}/satellite/scenes/{s_curr_id}",
        headers=_headers(admin_token),
    )
    assert detail_curr.status_code == 200
    curr_data = detail_curr.json()["data"]
    assert curr_data["delivery"]["ndmi"]["mode"] == "webp_overlay"
    assert curr_data["delivery"]["ndmi"]["native_resolution_m"] == 20
    assert curr_data["delivery"]["ndmi"]["resampling_method"] == "bilinear"
    assert len(curr_data["delivery"]["ndmi"]["image_coordinates"]) == 4
    assert curr_data["delivery"]["ndmi"]["cog_download_url"] is not None

    detail_cloud = client.get(
        f"/api/v1/parcels/{parcel_id}/satellite/scenes/{s_cloud_id}",
        headers=_headers(admin_token),
    )
    assert detail_cloud.status_code == 200
    assert detail_cloud.json()["provenance"]["epistemic_badge"] == "UNAVAILABLE"
    assert detail_cloud.json()["data"]["delivery"] == {}

    # 3. Verify TiTiler mode when TITILER_URL is configured
    class _StubStorage:
        def presign_get(
            self,
            key: str,
            expires_in: int = 300,
            download_filename: str | None = None,
        ) -> str:
            return f"http://localhost:8333/loamgrid-test/{key}?X-Amz-Expires={expires_in}"

    titiler_adapter = RasterDeliveryAdapter(
        mode="titiler",
        storage_adapter=_StubStorage(),  # type: ignore[arg-type]
        titiler_url="https://titiler.example.org",
    )
    client.app.dependency_overrides[get_raster_delivery_adapter] = lambda: titiler_adapter  # type: ignore[union-attr]
    try:
        detail_titiler = client.get(
            f"/api/v1/parcels/{parcel_id}/satellite/scenes/{s_curr_id}",
            headers=_headers(admin_token),
        )
        assert detail_titiler.status_code == 200
        ndmi_tile = detail_titiler.json()["data"]["delivery"]["ndmi"]
        assert ndmi_tile["mode"] == "titiler"
        assert ndmi_tile["overlay_url"].startswith("https://titiler.example.org/cog/tiles/WebMercatorQuad/")
    finally:
        client.app.dependency_overrides.pop(get_raster_delivery_adapter, None)  # type: ignore[union-attr]

    # 4. GET /satellite/timeseries -> includes cloudy gap with null values + 20m disclosure
    ts_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/satellite/timeseries?index_code=ndmi&days=120",
        headers=_headers(admin_token),
    )
    assert ts_resp.status_code == 200
    ts_body = ts_resp.json()
    assert ts_body["data"]["native_resolution_m"] == 20
    assert ts_body["data"]["resampling_method"] == "bilinear"
    assert ts_body["provenance"]["spatial_resolution_m"] == 20.0
    pts = ts_body["data"]["points"]
    assert len(pts) == 3
    assert pts[1]["status"] == "unavailable_cloudy"
    assert pts[1]["mean_value"] is None
    assert pts[2]["mean_value"] == pytest.approx(0.20, abs=1e-4)

    # 5. GET /satellite/anomalies -> catches -0.14 NDMI drop across intervening cloudy scene
    anom_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/satellite/anomalies",
        headers=_headers(admin_token),
    )
    assert anom_resp.status_code == 200
    anom_body = anom_resp.json()
    assert anom_body["provenance"]["epistemic_badge"] == "PROVISIONAL"
    alerts = anom_body["data"]["alerts"]
    assert len(alerts) == 1
    assert alerts[0]["rule_code"] == "ndmi_drop"
    assert alerts[0]["current_scene_id"] == str(s_curr_id)
    assert alerts[0]["previous_scene_id"] == str(s_prev_id)
    assert alerts[0]["delta_value"] == pytest.approx(-0.14, abs=1e-4)
    assert alerts[0]["native_resolution_m"] == 20

    # 6. Live storage_mb_used in GET /farms/{id}/quotas
    # 2 ready scenes * 4 indices * (512 KB + 16 KB) = 8 * 528 KB = 4224 KB = 4.125 MB
    quota_resp = client.get(
        f"/api/v1/farms/{farm_id}/quotas",
        headers=_headers(admin_token),
    )
    assert quota_resp.status_code == 200
    assert quota_resp.json()["storage_mb_used"] == pytest.approx(4.125, abs=1e-3)

    # 7. BOLA denial for non-member on all 4 satellite routes
    for path in (
        f"/api/v1/parcels/{parcel_id}/satellite/scenes",
        f"/api/v1/parcels/{parcel_id}/satellite/scenes/{s_curr_id}",
        f"/api/v1/parcels/{parcel_id}/satellite/timeseries",
        f"/api/v1/parcels/{parcel_id}/satellite/anomalies",
    ):
        denied = client.get(path, headers=_headers(outsider_token))
        assert denied.status_code in (403, 404)


def test_core_and_api_remain_free_of_heavy_raster_dependencies() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    forbidden = {"rasterio", "numpy", "pillow", "pyproj", "shapely", "geopandas", "pandas"}
    for pyproject in (
        repo_root / "packages" / "loamgrid_core" / "pyproject.toml",
        repo_root / "apps" / "api" / "pyproject.toml",
    ):
        parsed = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        deps = parsed.get("project", {}).get("dependencies", [])
        dep_names = {
            d.split(">=")[0].split("==")[0].split("<")[0].split("[")[0].strip().lower()
            for d in deps
        }
        overlap = dep_names & forbidden
        assert not overlap, f"{pyproject} contains forbidden raster dependencies: {overlap}"
