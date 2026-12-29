# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.schemas.zones import MergeZonesRequest
from loamgrid_api.services.zone_service import merge_management_zones
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.models.parcels import Parcel, ParcelStatus
from loamgrid_core.models.zones import (
    ManagementZone,
    ZoneClusteringMethod,
    ZoneMap,
    ZoneMapStatus,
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
            password_hash=hash_password("ZonesApiTest2026!"),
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


def _seed_ready_zone_map(
    session_factory: sessionmaker[Session],
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID,
    user_id: uuid.UUID,
    index_codes: list[str] | None = None,
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    codes = index_codes or ["ndvi", "ndmi"]
    native_res = 20 if ("ndmi" in codes or "ndre" in codes) else 10
    resampling = "bilinear" if native_res == 20 else "native_10m"
    now = datetime.now(UTC)

    with session_factory() as db:
        zm = ZoneMap(
            farm_id=farm_id,
            parcel_id=parcel_id,
            title="Seeded NDMI+NDVI 3-Zone Map",
            status=ZoneMapStatus.READY,
            clustering_method=ZoneClusteringMethod.KMEANS_QUANTILE_SEEDED,
            target_zone_count=3,
            actual_zone_count=3,
            index_codes_json=codes,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 12, 20),
            source_scene_count=4,
            source_scene_ids_json=[
                {
                    "scene_id": str(uuid.uuid4()),
                    "stac_item_id": "S2A_MSIL2A_20261215",
                    "acquired_at": "2026-12-15T05:30:00+00:00",
                    "valid_pixel_fraction": 0.94,
                }
            ],
            effective_native_resolution_m=native_res,
            output_resolution_m=10,
            resampling_method=resampling,
            valid_composite_pixel_fraction=0.96,
            assumptions_json=["Contains modified Copernicus Sentinel data [2026]."],
            created_by_user_id=user_id,
            completed_at=now,
        )
        db.add(zm)
        db.flush()

        zone_specs = [
            (1, "Z1", "Zone 1 — Low NDVI", "#C96D4B", 3.5, 35.0, 350, 0.24, 0.03, 0.20, 0.28, 70.800, 70.8035),
            (2, "Z2", "Zone 2 — Moderate NDVI", "#D9A441", 4.0, 40.0, 400, 0.50, 0.04, 0.45, 0.55, 70.8035, 70.8075),
            (3, "Z3", "Zone 3 — High NDVI", "#155734", 2.5, 25.0, 250, 0.76, 0.02, 0.73, 0.79, 70.8075, 70.810),
        ]
        zone_ids: list[uuid.UUID] = []
        for rank, code, label, color, area_ha, area_pct, px, mean_v, std_v, p10_v, p90_v, x0, x1 in zone_specs:
            ewkt = (
                f"SRID=4326;MULTIPOLYGON((({x0} 22.300, {x1} 22.300, "
                f"{x1} 22.310, {x0} 22.310, {x0} 22.300)))"
            )
            z = ManagementZone(
                zone_map_id=zm.id,
                parcel_id=parcel_id,
                farm_id=farm_id,
                zone_rank=rank,
                zone_code=code,
                label=label,
                color_hex=color,
                geometry=ewkt,
                area_ha=area_ha,
                area_pct=area_pct,
                pixel_count=px,
                primary_index_mean=mean_v,
                primary_index_std=std_v,
                primary_index_p10=p10_v,
                primary_index_p90=p90_v,
                index_stats_json={
                    "ndvi": {"mean": mean_v, "std": std_v, "p10": p10_v, "p90": p90_v},
                    "ndmi": {"mean": mean_v - 0.1, "std": std_v, "p10": p10_v - 0.1, "p90": p90_v - 0.1},
                },
            )
            db.add(z)
            db.flush()
            zone_ids.append(z.id)
        db.commit()
        return zm.id, zone_ids


def test_zones_api_lifecycle_merge_provenance_and_methodology(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    admin_id, admin_token = _create_user(
        session_factory, settings, email="zones-admin@example.org", display_name="Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Zones Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Zone Parcel", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    # 1. Enqueue zone map with NDMI -> 202 Accepted + 20m bilinear disclosure
    create_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/zone-maps",
        headers=_headers(admin_token),
        json={
            "title": "Rabi Canopy Water Zones",
            "target_zone_count": 3,
            "index_codes": ["ndmi"],
            "start_date": "2026-11-01",
            "end_date": "2026-12-20",
        },
    )
    assert create_resp.status_code == 202
    c_body = create_resp.json()
    assert c_body["data"]["deduplicated"] is False
    assert c_body["data"]["zone_map"]["status"] == "queued"
    assert c_body["data"]["zone_map"]["effective_native_resolution_m"] == 20
    assert c_body["data"]["zone_map"]["resampling_method"] == "bilinear"
    assert c_body["provenance"]["data_kind"] == "satellite_derived"
    assert c_body["provenance"]["spatial_resolution_m"] == 20.0
    assert "Contains modified Copernicus Sentinel data [2026]" in c_body["provenance"]["source_citation"]

    # Duplicate active request deduplicates cleanly
    dup_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/zone-maps",
        headers=_headers(admin_token),
        json={
            "title": "Rabi Canopy Water Zones",
            "target_zone_count": 3,
            "index_codes": ["ndmi"],
            "start_date": "2026-11-01",
            "end_date": "2026-12-20",
        },
    )
    assert dup_resp.status_code == 202
    assert dup_resp.json()["data"]["deduplicated"] is True
    assert dup_resp.json()["data"]["zone_map"]["id"] == c_body["data"]["zone_map"]["id"]

    # 2. Seed ready 3-zone map and inspect GET /zone-maps/{id}
    zm_id, zone_ids = _seed_ready_zone_map(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
        user_id=admin_id,
    )

    list_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/zone-maps",
        headers=_headers(admin_token),
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["data"]["total"] == 2

    detail_resp = client.get(
        f"/api/v1/zone-maps/{zm_id}",
        headers=_headers(admin_token),
    )
    assert detail_resp.status_code == 200
    d_body = detail_resp.json()
    assert d_body["provenance"]["epistemic_badge"] == "ESTIMATED"
    assert d_body["provenance"]["spatial_resolution_m"] == 20.0
    assert (
        "NOT field measurements or variable-rate application prescriptions"
        in d_body["provenance"]["advisory_boundary_note"]
    )
    assert d_body["data"]["feature_collection"]["type"] == "FeatureCollection"
    assert len(d_body["data"]["feature_collection"]["features"]) == 3
    for feat in d_body["data"]["feature_collection"]["features"]:
        assert feat["geometry"]["type"] == "MultiPolygon"
        props = feat["properties"]
        assert set(props.keys()) >= {
            "zone_id",
            "zone_rank",
            "zone_code",
            "label",
            "color_hex",
            "area_ha",
            "area_pct",
            "primary_index_mean",
            "is_user_edited",
        }
        assert props["area_ha"] > 0
    assert [z["zone_code"] for z in d_body["data"]["zones"]] == ["Z1", "Z2", "Z3"]

    # 3. PATCH single zone (relabel + recolor) -> sets is_user_edited = True
    bad_color = client.patch(
        f"/api/v1/zone-maps/{zm_id}/zones/{zone_ids[0]}",
        headers=_headers(admin_token),
        json={"color_hex": "invalid"},
    )
    assert bad_color.status_code == 422

    patch_zone = client.patch(
        f"/api/v1/zone-maps/{zm_id}/zones/{zone_ids[0]}",
        headers=_headers(admin_token),
        json={"label": "Sandy Ridge Low Vigor", "color_hex": "#b45309", "notes": "Check drip pressure"},
    )
    assert patch_zone.status_code == 200
    pz_data = patch_zone.json()["data"]
    assert pz_data["zone_map"]["is_user_edited"] is True
    assert pz_data["zones"][0]["label"] == "Sandy Ridge Low Vigor"
    assert pz_data["zones"][0]["color_hex"] == "#B45309"
    assert pz_data["zones"][0]["is_user_edited"] is True

    # 4. POST /merge-zones -> 3 zones become 2, summed area_ha, renumbered Z1/Z2
    merge_resp = client.post(
        f"/api/v1/zone-maps/{zm_id}/merge-zones",
        headers=_headers(admin_token),
        json={
            "source_zone_id": str(zone_ids[0]),
            "target_zone_id": str(zone_ids[1]),
            "merged_label": "Low-Moderate Combined",
            "merged_color_hex": "#D9A441",
        },
    )
    assert merge_resp.status_code == 200
    m_data = merge_resp.json()["data"]
    assert m_data["zone_map"]["actual_zone_count"] == 2
    assert m_data["zone_map"]["is_user_edited"] is True
    zones_after = m_data["zones"]
    assert len(zones_after) == 2
    assert [z["zone_code"] for z in zones_after] == ["Z1", "Z2"]
    assert zones_after[0]["area_ha"] == pytest.approx(7.5, abs=1e-4)
    assert zones_after[0]["area_pct"] == pytest.approx(75.0, abs=0.05)
    assert zones_after[0]["pixel_count"] == 750
    expected_mean = (350 * 0.24 + 400 * 0.50) / 750
    expected_std = (
        (350 * (0.03**2 + (0.24 - expected_mean) ** 2) + 400 * (0.04**2 + (0.50 - expected_mean) ** 2))
        / 750
    ) ** 0.5
    assert zones_after[0]["primary_index_mean"] == pytest.approx(expected_mean, abs=1e-5)
    assert zones_after[0]["primary_index_std"] == pytest.approx(expected_std, abs=1e-5)
    assert zones_after[0]["primary_index_p10"] is None
    assert zones_after[0]["primary_index_p90"] is None
    assert zones_after[0]["index_stats"]["ndvi"]["p10"] is None
    assert zones_after[0]["index_stats"]["ndvi"]["p90"] is None
    assert (
        "Quantiles (p10/p90) omitted after manual polygon merge to avoid approximate quantile averaging"
        in m_data["zone_map"]["assumptions"]
    )
    assert zones_after[0]["merged_from_codes"] == ["Z2", "Z1"]

    # Attempting to merge 2 zones down to 1 -> 422 minimum_two_zones_required
    blocked_merge = client.post(
        f"/api/v1/zone-maps/{zm_id}/merge-zones",
        headers=_headers(admin_token),
        json={
            "source_zone_id": zones_after[0]["id"],
            "target_zone_id": zones_after[1]["id"],
        },
    )
    assert blocked_merge.status_code == 422
    assert blocked_merge.json()["error"]["code"] == "minimum_two_zones_required"

    # 5. Archive zone map -> requesting fresh map with identical params succeeds (not blocked by dedupe)
    del_resp = client.delete(f"/api/v1/zone-maps/{zm_id}", headers=_headers(admin_token))
    assert del_resp.status_code == 200
    assert del_resp.json()["archived"] is True
    assert client.get(f"/api/v1/zone-maps/{zm_id}", headers=_headers(admin_token)).status_code == 404

    # Also test archiving the active queued job map allows immediate re-enqueue with identical payload
    first_queued_id = c_body["data"]["zone_map"]["id"]
    assert (
        client.delete(f"/api/v1/zone-maps/{first_queued_id}", headers=_headers(admin_token)).status_code
        == 200
    )
    regen_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/zone-maps",
        headers=_headers(admin_token),
        json={
            "title": "Rabi Canopy Water Zones",
            "target_zone_count": 3,
            "index_codes": ["ndmi"],
            "start_date": "2026-11-01",
            "end_date": "2026-12-20",
        },
    )
    assert regen_resp.status_code == 202
    assert regen_resp.json()["data"]["deduplicated"] is False
    assert regen_resp.json()["data"]["zone_map"]["id"] != first_queued_id

    # Non-adjacent merge (Z1 + Z3) cleanly re-numbers Z1/Z2 and preserves combined area
    zm2_id, z2_ids = _seed_ready_zone_map(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
        user_id=admin_id,
    )
    non_adj_merge = client.post(
        f"/api/v1/zone-maps/{zm2_id}/merge-zones",
        headers=_headers(admin_token),
        json={
            "source_zone_id": str(z2_ids[0]),
            "target_zone_id": str(z2_ids[2]),
            "merged_label": "Split Extremes",
        },
    )
    assert non_adj_merge.status_code == 200
    na_zones = non_adj_merge.json()["data"]["zones"]
    assert [z["zone_code"] for z in na_zones] == ["Z1", "Z2"]
    assert [z["zone_rank"] for z in na_zones] == [1, 2]
    assert na_zones[1]["area_ha"] == pytest.approx(6.0, abs=1e-4)
    assert na_zones[1]["primary_index_p10"] is None
    assert na_zones[1]["primary_index_p90"] is None

    meth_resp = client.get("/api/v1/methodology")
    assert meth_resp.status_code == 200
    formula_ids = {f["id"] for f in meth_resp.json()["formulas"]}
    assert "management_zones_kmeans" in formula_ids


def test_zones_bola_matrix_across_roles_and_non_members(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    admin_id, admin_token = _create_user(
        session_factory, settings, email="zb-admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_token = _create_user(
        session_factory, settings, email="zb-farmer@example.org", display_name="Farmer"
    )
    ag_id, ag_token = _create_user(
        session_factory, settings, email="zb-ag@example.org", display_name="Agronomist"
    )
    res_id, res_token = _create_user(
        session_factory, settings, email="zb-res@example.org", display_name="Researcher"
    )
    _, outsider_token = _create_user(
        session_factory, settings, email="zb-out@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Zones BOLA Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=farmer_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.ACTIVE,
                ),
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
        json={"name": "BOLA Zone Block", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    zm_id, zone_ids = _seed_ready_zone_map(
        session_factory,
        farm_id=farm_uuid,
        parcel_id=uuid.UUID(parcel_id),
        user_id=admin_id,
    )

    # Researcher can read (200)
    assert client.get(f"/api/v1/parcels/{parcel_id}/zone-maps", headers=_headers(res_token)).status_code == 200
    assert client.get(f"/api/v1/zone-maps/{zm_id}", headers=_headers(res_token)).status_code == 200

    # Researcher receives 403 insufficient_scope on all write/edit/merge/archive endpoints
    res_create = client.post(
        f"/api/v1/parcels/{parcel_id}/zone-maps",
        headers=_headers(res_token),
        json={"target_zone_count": 3, "index_codes": ["ndvi"]},
    )
    assert res_create.status_code == 403
    assert res_create.json()["error"]["code"] == "insufficient_scope"

    res_title = client.patch(
        f"/api/v1/zone-maps/{zm_id}",
        headers=_headers(res_token),
        json={"title": "Blocked"},
    )
    assert res_title.status_code == 403
    assert res_title.json()["error"]["code"] == "insufficient_scope"

    res_edit = client.patch(
        f"/api/v1/zone-maps/{zm_id}/zones/{zone_ids[0]}",
        headers=_headers(res_token),
        json={"label": "Blocked"},
    )
    assert res_edit.status_code == 403
    assert res_edit.json()["error"]["code"] == "insufficient_scope"

    res_merge = client.post(
        f"/api/v1/zone-maps/{zm_id}/merge-zones",
        headers=_headers(res_token),
        json={"source_zone_id": str(zone_ids[0]), "target_zone_id": str(zone_ids[1])},
    )
    assert res_merge.status_code == 403
    assert res_merge.json()["error"]["code"] == "insufficient_scope"

    res_del = client.delete(f"/api/v1/zone-maps/{zm_id}", headers=_headers(res_token))
    assert res_del.status_code == 403
    assert res_del.json()["error"]["code"] == "insufficient_scope"

    # Agronomist and Farmer succeed on create & edit
    assert (
        client.patch(
            f"/api/v1/zone-maps/{zm_id}/zones/{zone_ids[0]}",
            headers=_headers(ag_token),
            json={"label": "Agronomist Label"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/parcels/{parcel_id}/zone-maps",
            headers=_headers(farmer_token),
            json={"target_zone_count": 4, "index_codes": ["ndvi"]},
        ).status_code
        == 202
    )

    # Non-member receives 403 everywhere
    assert client.get(f"/api/v1/parcels/{parcel_id}/zone-maps", headers=_headers(outsider_token)).status_code == 403
    assert client.get(f"/api/v1/zone-maps/{zm_id}", headers=_headers(outsider_token)).status_code == 403
    assert client.delete(f"/api/v1/zone-maps/{zm_id}", headers=_headers(outsider_token)).status_code == 403


def test_live_postgis_st_union_merge_when_integration_enabled() -> None:
    if os.environ.get("LOAMGRID_RUN_INTEGRATION") != "1":
        pytest.skip("Set LOAMGRID_RUN_INTEGRATION=1 with live PostGIS to run PostGIS ST_Union merge test.")

    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
    )
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)
    created_user_id: uuid.UUID | None = None
    created_farm_id: uuid.UUID | None = None
    try:
        with session_factory() as db:
            user = User(
                email=f"pg-merge-{uuid.uuid4().hex[:8]}@example.org",
                password_hash=hash_password("PgMerge2026!"),
                display_name="PG Merge",
                is_active=True,
                email_verified_at=datetime.now(UTC),
            )
            db.add(user)
            db.flush()
            created_user_id = user.id

            farm = Farm(name="PG Merge Farm", country_code="IN", timezone="UTC", owner_user_id=user.id)
            db.add(farm)
            db.flush()
            created_farm_id = farm.id

            parcel = Parcel(
                farm_id=farm.id,
                parcel_code="P-MRG1",
                name="Merge Block",
                boundary=(
                    "SRID=4326;POLYGON((70.800 22.300, 70.810 22.300, "
                    "70.810 22.310, 70.800 22.310, 70.800 22.300))"
                ),
                area_ha=114.0,
                perimeter_m=4200.0,
                perimeter_crs_epsg=32642,
                centroid="SRID=4326;POINT(70.805 22.305)",
                status=ParcelStatus.ACTIVE,
                created_by_user_id=user.id,
            )
            db.add(parcel)
            db.flush()

            zm = ZoneMap(
                farm_id=farm.id,
                parcel_id=parcel.id,
                title="PG Merge Map",
                status=ZoneMapStatus.READY,
                target_zone_count=3,
                actual_zone_count=3,
                index_codes_json=["ndvi"],
                start_date=date(2026, 11, 1),
                end_date=date(2026, 12, 20),
                created_by_user_id=user.id,
            )
            db.add(zm)
            db.flush()

            z1 = ManagementZone(
                zone_map_id=zm.id,
                parcel_id=parcel.id,
                farm_id=farm.id,
                zone_rank=1,
                zone_code="Z1",
                label="Zone 1",
                color_hex="#C96D4B",
                geometry=(
                    "SRID=4326;MULTIPOLYGON(((70.800 22.300, 70.803 22.300, "
                    "70.803 22.310, 70.800 22.310, 70.800 22.300)))"
                ),
                area_ha=34.2,
                area_pct=30.0,
                pixel_count=300,
                primary_index_mean=0.25,
            )
            z2 = ManagementZone(
                zone_map_id=zm.id,
                parcel_id=parcel.id,
                farm_id=farm.id,
                zone_rank=2,
                zone_code="Z2",
                label="Zone 2",
                color_hex="#D9A441",
                geometry=(
                    "SRID=4326;MULTIPOLYGON(((70.803 22.300, 70.807 22.300, "
                    "70.807 22.310, 70.803 22.310, 70.803 22.300)))"
                ),
                area_ha=45.6,
                area_pct=40.0,
                pixel_count=400,
                primary_index_mean=0.50,
            )
            z3 = ManagementZone(
                zone_map_id=zm.id,
                parcel_id=parcel.id,
                farm_id=farm.id,
                zone_rank=3,
                zone_code="Z3",
                label="Zone 3",
                color_hex="#155734",
                geometry=(
                    "SRID=4326;MULTIPOLYGON(((70.807 22.300, 70.810 22.300, "
                    "70.810 22.310, 70.807 22.310, 70.807 22.300)))"
                ),
                area_ha=34.2,
                area_pct=30.0,
                pixel_count=300,
                primary_index_mean=0.75,
            )
            db.add_all([z1, z2, z3])
            db.commit()

            detail = merge_management_zones(
                db,
                zone_map=zm,
                farm=farm,
                actor=user,
                payload=MergeZonesRequest(source_zone_id=z1.id, target_zone_id=z3.id),
                request_id="req-pg-merge",
                ip_address=None,
            )
            assert detail.data.zone_map.actual_zone_count == 2
            assert len(detail.data.zones) == 2
            assert [z.zone_code for z in detail.data.zones] == ["Z1", "Z2"]
            assert [z.zone_rank for z in detail.data.zones] == [1, 2]
            merged_zone = detail.data.zones[1]
            assert merged_zone.area_ha == pytest.approx(34.2 + 34.2, abs=0.3)
            assert merged_zone.primary_index_p10 is None
            assert merged_zone.primary_index_p90 is None

            valid_flags = db.execute(
                text(
                    "SELECT ST_IsValid(geometry), ST_GeometryType(geometry) "
                    "FROM management_zones WHERE zone_map_id = :zm_id ORDER BY zone_rank"
                ),
                {"zm_id": zm.id},
            ).all()
            assert valid_flags == [(True, "ST_MultiPolygon"), (True, "ST_MultiPolygon")]
    finally:
        if created_farm_id is not None:
            with session_factory() as db:
                farm_obj = db.get(Farm, created_farm_id)
                if farm_obj is not None:
                    db.delete(farm_obj)
                    db.commit()
        if created_user_id is not None:
            with session_factory() as db:
                user_obj = db.get(User, created_user_id)
                if user_obj is not None:
                    db.delete(user_obj)
                    db.commit()
        engine.dispose()
