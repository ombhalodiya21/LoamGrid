# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.security import create_access_token, hash_password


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
            password_hash=hash_password("ImportTest2026!"),
            display_name="Importer",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def test_geojson_import_valid_feature_collection_and_mixed_error_report(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, token = _create_verified_user(session_factory, settings, email="importer@example.org")
    headers = {"Authorization": f"Bearer {token}"}

    farm_id = client.post(
        "/api/v1/farms",
        headers=headers,
        json={"name": "Import Coop", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    valid_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "North Block", "parcel_code": "NB-01"},
                "geometry": {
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
                },
            },
            {
                "type": "Feature",
                "properties": {"name": "South Block"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [-93.630, 41.582],
                            [-93.628, 41.582],
                            [-93.628, 41.584],
                            [-93.630, 41.584],
                            [-93.630, 41.582],
                        ]
                    ],
                },
            },
        ],
    }

    ok_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels/import",
        headers=headers,
        json={"geojson": valid_fc, "all_or_nothing": True},
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["imported_count"] == 2
    assert body["rejected_count"] == 0
    assert len(body["created_parcel_ids"]) == 2
    assert body["errors"] == []

    # Mixed FeatureCollection: 1 valid + 1 self-intersecting bowtie -> structured error report
    mixed_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "East Block", "parcel_code": "EB-01"},
                "geometry": valid_fc["features"][0]["geometry"],
            },
            {
                "type": "Feature",
                "properties": {"name": "Bad Bowtie Block"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[0.0, 0.0], [0.02, 0.02], [0.02, 0.0], [0.0, 0.02], [0.0, 0.0]]
                    ],
                },
            },
        ],
    }
    mixed_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels/import",
        headers=headers,
        json={"geojson": mixed_fc, "all_or_nothing": True},
    )
    assert mixed_resp.status_code == 200
    mixed_body = mixed_resp.json()
    assert mixed_body["imported_count"] == 0
    assert mixed_body["rejected_count"] == 2
    assert len(mixed_body["errors"]) == 1
    assert mixed_body["errors"][0]["feature_index"] == 1
    assert mixed_body["errors"][0]["feature_name"] == "Bad Bowtie Block"
    assert mixed_body["errors"][0]["code"] == "invalid_geometry"
    assert "Self-intersection" in mixed_body["errors"][0]["message"]
