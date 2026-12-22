# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.services.geometry_service import (
    _point_on_surface_from_rings,
    validate_and_measure_polygon,
)
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.security import create_access_token, hash_password

# 0.01 deg x 0.01 deg reference square centered at (3.0 E, 45.0 N) -> UTM Zone 31N (EPSG:32631).
# True WGS84 geodesic area ~ 87.624 ha; UTM perimeter ~ 3798.1 m.
REF_POLYGON_45N = {
    "type": "Polygon",
    "coordinates": [
        [
            [2.995, 44.995],
            [3.005, 44.995],
            [3.005, 45.005],
            [2.995, 45.005],
            [2.995, 44.995],
        ]
    ],
}

SMALL_POLYGON = {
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
    display_name: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=email.lower(),
            password_hash=hash_password("ParcelTest2026!"),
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


def test_geodesic_area_utm_perimeter_and_parcel_crud(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="parcel-admin@example.org", display_name="Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Geodesy Farm", "country_code": "FR", "timezone": "Europe/Paris"},
    ).json()["id"]

    create_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={
            "name": "Reference 45N Block",
            "boundary": REF_POLYGON_45N,
            "initial_season": {
                "season_year": 2026,
                "crop_name": "Winter Wheat",
                "irrigation_method": "rainfed",
            },
        },
    )
    assert create_resp.status_code == 201
    parcel = create_resp.json()
    assert parcel["parcel_code"] == "P-001"
    assert parcel["perimeter_crs_epsg"] == 32631
    assert abs(parcel["area_ha"] - 87.624) / 87.624 < 0.005
    assert abs(parcel["perimeter_m"] - 3798.1) / 3798.1 < 0.005
    assert abs(parcel["centroid"]["lon"] - 3.0) < 1e-4
    assert abs(parcel["centroid"]["lat"] - 45.0) < 1e-4
    assert parcel["active_season"]["crop_name"] == "Winter Wheat"

    detail_resp = client.get(
        f"/api/v1/parcels/{parcel['id']}",
        headers=_headers(admin_token),
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["geometry_provenance"]["area_method"] == "PostGIS GEOGRAPHY geodesic"
    assert detail["geometry_provenance"]["perimeter_crs"] == "EPSG:32631"

    patch_resp = client.patch(
        f"/api/v1/parcels/{parcel['id']}",
        headers=_headers(admin_token),
        json={"name": "Reference 45N Renamed", "boundary": SMALL_POLYGON},
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["name"] == "Reference 45N Renamed"
    assert updated["perimeter_crs_epsg"] == 32615
    assert updated["area_ha"] < parcel["area_ha"]
    assert len(updated["bbox"]) == 4
    assert updated["label_point"]["longitude"] != 0.0
    assert updated["label_point"]["latitude"] != 0.0


def test_l_shaped_label_point_polar_fallback_and_archived_code_allocator(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="lshape-polar@example.org", display_name="Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Polar & Concave Farm", "country_code": "NO", "timezone": "UTC"},
    ).json()["id"]

    # Concave L-shaped polygon whose centroid & bbox center lie OUTSIDE the arms:
    # Vertical arm: lon [0.00, 0.01], lat [0.00, 0.05]
    # Horizontal arm: lon [0.00, 0.05], lat [0.00, 0.01]
    l_shape = {
        "type": "Polygon",
        "coordinates": [
            [
                [0.00, 0.00],
                [0.05, 0.00],
                [0.05, 0.01],
                [0.01, 0.01],
                [0.01, 0.05],
                [0.00, 0.05],
                [0.00, 0.00],
            ]
        ],
    }

    l_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Concave L-Block", "boundary": l_shape},
    )
    assert l_resp.status_code == 201
    l_parcel = l_resp.json()
    assert l_parcel["parcel_code"] == "P-001"
    assert l_parcel["bbox"] == [0.0, 0.0, 0.05, 0.05]
    lp_lon = l_parcel["label_point"]["longitude"]
    lp_lat = l_parcel["label_point"]["latitude"]
    in_vertical_arm = 0.0 < lp_lon < 0.01 and 0.0 < lp_lat < 0.05
    in_horizontal_arm = 0.0 < lp_lon < 0.05 and 0.0 < lp_lat < 0.01
    assert in_vertical_arm or in_horizontal_arm

    # Archive P-001, then create a new parcel -> must receive P-002 (no unique collision)
    arch_resp = client.delete(
        f"/api/v1/parcels/{l_parcel['id']}",
        headers=_headers(admin_token),
    )
    assert arch_resp.status_code == 200

    # Polar polygon above 84 deg N -> must fall back cleanly to perimeter_crs_epsg = 4326
    polar_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [10.0, 85.0],
                [10.05, 85.0],
                [10.05, 85.01],
                [10.0, 85.01],
                [10.0, 85.0],
            ]
        ],
    }
    polar_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "High Arctic Block", "boundary": polar_poly},
    )
    assert polar_resp.status_code == 201
    polar = polar_resp.json()
    assert polar["parcel_code"] == "P-002"
    assert polar["perimeter_crs_epsg"] == 4326
    assert polar["perimeter_m"] > 100.0


def test_invalid_geometries_return_actionable_400_or_422(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="geom-invalid@example.org", display_name="Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Validation Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    # Self-intersecting bowtie polygon -> 400 invalid_geometry
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[0.0, 0.0], [0.02, 0.02], [0.02, 0.0], [0.0, 0.02], [0.0, 0.0]]],
    }
    bowtie_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Bowtie", "boundary": bowtie},
    )
    assert bowtie_resp.status_code == 400
    assert bowtie_resp.json()["error"]["code"] == "invalid_geometry"
    assert "Self-intersection" in bowtie_resp.json()["error"]["message"]

    # Unclosed ring, < 4 points, out-of-range latitude, and degenerate zero-area polygon
    bad_geoms = [
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01]]],
        },
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.0, 0.0]]],
        },
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 95.0], [0.01, 95.0], [0.01, 95.01], [0.0, 95.0]]],
        },
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [0.00001, 0.0], [0.00001, 0.00001], [0.0, 0.0]]],
        },
    ]
    for idx, geom in enumerate(bad_geoms):
        resp = client.post(
            f"/api/v1/farms/{farm_id}/parcels",
            headers=_headers(admin_token),
            json={"name": f"Bad {idx}", "boundary": geom},
        )
        assert resp.status_code in (400, 422)


def test_live_quota_enforcement_and_archive_release(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="quota-parcel@example.org", display_name="Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Quota Parcel Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        quota = db.execute(select(FarmQuota).where(FarmQuota.farm_id == farm_uuid)).scalar_one()
        quota.max_parcels = 1
        quota.max_parcel_area_ha = 50.0
        quota.max_total_area_ha = 60.0
        db.commit()

    # Over single-parcel cap (~78.8 ha > 50 ha) -> 422 quota_exceeded
    over_area = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Too Large", "boundary": REF_POLYGON_45N},
    )
    assert over_area.status_code == 422
    assert over_area.json()["error"]["code"] == "quota_exceeded"

    # Valid small parcel (~3.7 ha) succeeds and updates live GET /quotas
    ok_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Small Block", "boundary": SMALL_POLYGON},
    )
    assert ok_resp.status_code == 201
    parcel_id = ok_resp.json()["id"]
    area_ha = ok_resp.json()["area_ha"]

    q1 = client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_headers(admin_token)).json()
    assert q1["parcels_used"] == 1
    assert abs(q1["total_area_ha_used"] - area_ha) < 1e-4

    # Second parcel exceeds max_parcels=1 -> 422 quota_exceeded
    second_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Second Block", "boundary": SMALL_POLYGON},
    )
    assert second_resp.status_code == 422
    assert second_resp.json()["error"]["code"] == "quota_exceeded"

    # Soft-archiving releases quota immediately
    del_resp = client.delete(f"/api/v1/parcels/{parcel_id}", headers=_headers(admin_token))
    assert del_resp.status_code == 200
    q2 = client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_headers(admin_token)).json()
    assert q2["parcels_used"] == 0
    assert q2["total_area_ha_used"] == 0.0


def test_parcel_bola_matrix_across_roles_and_non_members(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="bola-admin@example.org", display_name="Admin"
    )
    ag_id, ag_token = _create_verified_user(
        session_factory, settings, email="bola-ag@example.org", display_name="Agronomist"
    )
    res_id, res_token = _create_verified_user(
        session_factory, settings, email="bola-res@example.org", display_name="Researcher"
    )
    _, outsider_token = _create_verified_user(
        session_factory, settings, email="bola-out@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "BOLA Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=ag_id,
                    role=FarmRole.AGRONOMIST,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=res_id,
                    role=FarmRole.RESEARCHER,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "BOLA Block", "boundary": SMALL_POLYGON},
    ).json()["id"]

    # Agronomist & researcher can read (200), but cannot write (403 insufficient_scope)
    for role_token in (ag_token, res_token):
        assert (
            client.get(f"/api/v1/farms/{farm_id}/parcels", headers=_headers(role_token)).status_code
            == 200
        )
        assert (
            client.get(f"/api/v1/parcels/{parcel_id}", headers=_headers(role_token)).status_code
            == 200
        )
        write_resp = client.post(
            f"/api/v1/farms/{farm_id}/parcels",
            headers=_headers(role_token),
            json={"name": "Forbidden", "boundary": SMALL_POLYGON},
        )
        assert write_resp.status_code == 403
        assert write_resp.json()["error"]["code"] == "insufficient_scope"

        patch_resp = client.patch(
            f"/api/v1/parcels/{parcel_id}",
            headers=_headers(role_token),
            json={"name": "Forbidden Edit"},
        )
        assert patch_resp.status_code == 403
        assert patch_resp.json()["error"]["code"] == "insufficient_scope"

    # Non-member receives 403 on all parcel endpoints
    assert (
        client.get(f"/api/v1/farms/{farm_id}/parcels", headers=_headers(outsider_token)).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/parcels/{parcel_id}", headers=_headers(outsider_token)).status_code
        == 403
    )
    assert (
        client.delete(f"/api/v1/parcels/{parcel_id}", headers=_headers(outsider_token)).status_code
        == 403
    )


def test_live_postgis_geometry_service_when_integration_enabled() -> None:
    if os.environ.get("LOAMGRID_RUN_INTEGRATION") != "1":
        pytest.skip("Set LOAMGRID_RUN_INTEGRATION=1 with live PostGIS to run PostGIS geodesy test.")

    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
    )
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)
    with session_factory() as db:
        metrics = validate_and_measure_polygon(db, REF_POLYGON_45N)
        assert metrics.perimeter_crs_epsg == 32631
        assert abs(metrics.area_ha - 87.624) / 87.624 < 0.005
        assert abs(metrics.perimeter_m - 3798.1) / 3798.1 < 0.005

        bowtie = {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [0.02, 0.02], [0.02, 0.0], [0.0, 0.02], [0.0, 0.0]]],
        }
        with pytest.raises(Exception) as exc_info:
            validate_and_measure_polygon(db, bowtie)
        assert "Self-intersection" in str(exc_info.value)

        # L-shaped polygon ST_PointOnSurface must lie strictly inside one of the two arms
        l_shape = {
            "type": "Polygon",
            "coordinates": [
                [
                    [0.00, 0.00],
                    [0.00, 0.05],
                    [0.01, 0.05],
                    [0.01, 0.01],
                    [0.05, 0.01],
                    [0.05, 0.00],
                    [0.00, 0.00],
                ]
            ],
        }
        l_metrics = validate_and_measure_polygon(db, l_shape)
        assert l_metrics.bbox == [0.0, 0.0, 0.05, 0.05]
        in_vert = 0.0 < l_metrics.label_point_lon < 0.01 and 0.0 < l_metrics.label_point_lat < 0.05
        in_horiz = 0.0 < l_metrics.label_point_lon < 0.05 and 0.0 < l_metrics.label_point_lat < 0.01
        assert in_vert or in_horiz
        # Verify ST_ForcePolygonCCW normalized CW input to CCW exterior ring
        ring = l_metrics.geojson["coordinates"][0]
        signed_area = sum(
            ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
            for i in range(len(ring) - 1)
        )
        assert signed_area > 0

        # Polar latitude > 84 N falls back to EPSG:4326 geodesic perimeter without crashing ST_Transform
        polar_metrics = validate_and_measure_polygon(
            db,
            {
                "type": "Polygon",
                "coordinates": [[[10.0, 85.0], [10.05, 85.0], [10.05, 85.01], [10.0, 85.01], [10.0, 85.0]]],
            },
        )
        assert polar_metrics.perimeter_crs_epsg == 4326
        assert polar_metrics.perimeter_m > 100.0
    engine.dispose()
    _ = _point_on_surface_from_rings
