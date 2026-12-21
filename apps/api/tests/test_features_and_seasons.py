# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.security import create_access_token, hash_password

PARCEL_POLY = {
    "type": "Polygon",
    "coordinates": [
        [
            [-93.626, 41.586],
            [-93.624, 41.586],
            [-93.624, 41.588],
            [-93.626, 41.588],
            [-93.626, 41.586],
        ]
    ],
}


def _create_verified_user(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=email.lower(),
            password_hash=hash_password("FeaturesSeasons2026!"),
            display_name="Farm Operator",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def test_farm_features_crud_and_geometry_validation(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, token = _create_verified_user(session_factory, settings, email="features@example.org")
    headers = {"Authorization": f"Bearer {token}"}

    farm_id = client.post(
        "/api/v1/farms",
        headers=headers,
        json={"name": "Infra Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    # Point, LineString, and Polygon farm features
    pt_resp = client.post(
        f"/api/v1/farms/{farm_id}/features",
        headers=headers,
        json={
            "name": "East Bore Well",
            "category": "bore_well",
            "geometry": {"type": "Point", "coordinates": [-93.625, 41.587]},
        },
    )
    assert pt_resp.status_code == 201
    assert pt_resp.json()["geometry_type"] == "Point"

    line_resp = client.post(
        f"/api/v1/farms/{farm_id}/features",
        headers=headers,
        json={
            "name": "Main Access Track",
            "category": "access_track",
            "geometry": {
                "type": "LineString",
                "coordinates": [[-93.627, 41.586], [-93.623, 41.588]],
            },
        },
    )
    assert line_resp.status_code == 201
    line_id = line_resp.json()["id"]

    poly_resp = client.post(
        f"/api/v1/farms/{farm_id}/features",
        headers=headers,
        json={
            "name": "Equipment Shed",
            "category": "storage_shed",
            "geometry": PARCEL_POLY,
        },
    )
    assert poly_resp.status_code == 201

    # Invalid LineString (<2 points) and invalid Polygon (bowtie) return 400
    bad_line = client.post(
        f"/api/v1/farms/{farm_id}/features",
        headers=headers,
        json={
            "name": "Bad Track",
            "category": "access_track",
            "geometry": {"type": "LineString", "coordinates": [[-93.627, 41.586]]},
        },
    )
    assert bad_line.status_code == 400
    assert bad_line.json()["error"]["code"] == "invalid_geometry"

    bad_poly = client.post(
        f"/api/v1/farms/{farm_id}/features",
        headers=headers,
        json={
            "name": "Bad Shed",
            "category": "storage_shed",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[0.0, 0.0], [0.02, 0.02], [0.02, 0.0], [0.0, 0.02], [0.0, 0.0]]],
            },
        },
    )
    assert bad_poly.status_code == 400
    assert bad_poly.json()["error"]["code"] == "invalid_geometry"

    # Update & soft-archive
    patch_line = client.patch(
        f"/api/v1/features/{line_id}",
        headers=headers,
        json={"name": "Gravel Access Track"},
    )
    assert patch_line.status_code == 200
    assert patch_line.json()["name"] == "Gravel Access Track"

    del_line = client.delete(f"/api/v1/features/{line_id}", headers=headers)
    assert del_line.status_code == 200

    listed = client.get(f"/api/v1/farms/{farm_id}/features", headers=headers).json()
    assert listed["total"] == 2


def test_crop_presets_and_multi_year_seasons_rotation(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, token = _create_verified_user(session_factory, settings, email="seasons@example.org")
    headers = {"Authorization": f"Bearer {token}"}

    presets_resp = client.get("/api/v1/crop-presets", headers=headers)
    assert presets_resp.status_code == 200
    presets = presets_resp.json()["items"]
    assert len(presets) == 8
    assert all("FAO" in p["source_citation"] for p in presets)
    wheat_preset = next(p for p in presets if p["slug"] == "winter_wheat")
    soy_preset = next(p for p in presets if p["slug"] == "soybean")

    farm_id = client.post(
        "/api/v1/farms",
        headers=headers,
        json={"name": "Rotation Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=headers,
        json={"name": "Rotation Block", "boundary": PARCEL_POLY},
    ).json()["id"]

    # 2025 Soybean + 2026 Winter Wheat
    s2025 = client.post(
        f"/api/v1/parcels/{parcel_id}/seasons",
        headers=headers,
        json={
            "season_year": 2025,
            "crop_name": "Soybean",
            "crop_preset_id": soy_preset["id"],
            "sowing_date": "2025-05-10",
            "expected_harvest_date": "2025-09-25",
            "status": "harvested",
        },
    )
    assert s2025.status_code == 201

    s2026 = client.post(
        f"/api/v1/parcels/{parcel_id}/seasons",
        headers=headers,
        json={
            "season_year": 2026,
            "crop_name": "Winter Wheat",
            "crop_preset_id": wheat_preset["id"],
            "sowing_date": "2025-10-15",
            "expected_harvest_date": "2026-06-20",
            "status": "active",
        },
    )
    assert s2026.status_code == 201

    parcels_2026 = client.get(
        f"/api/v1/farms/{farm_id}/parcels?season_year=2026",
        headers=headers,
    ).json()
    item = parcels_2026["items"][0]
    assert item["active_season"]["crop_name"] == "Winter Wheat"
    assert item["active_season"]["season_year"] == 2026
    assert item["previous_season"]["crop_name"] == "Soybean"
    assert item["previous_season"]["season_year"] == 2025

    # Invalid date ordering expected_harvest_date < sowing_date -> 422
    bad_dates = client.post(
        f"/api/v1/parcels/{parcel_id}/seasons",
        headers=headers,
        json={
            "season_year": 2027,
            "crop_name": "Maize",
            "sowing_date": "2027-06-01",
            "expected_harvest_date": "2027-05-01",
        },
    )
    assert bad_dates.status_code == 422
    assert bad_dates.json()["error"]["code"] == "invalid_input"
