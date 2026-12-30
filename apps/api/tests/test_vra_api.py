# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.models.operations import (
    InputCatalogItem,
    InputCategory,
    InventoryLot,
    MeasurementUnit,
)
from loamgrid_core.models.vra import VraPrescription, VraPrescriptionStatus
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
            password_hash=hash_password("VraApiTest2026!"),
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
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    now = datetime.now(UTC)
    with session_factory() as db:
        zm = ZoneMap(
            farm_id=farm_id,
            parcel_id=parcel_id,
            title="NDMI 3-Zone Map",
            status=ZoneMapStatus.READY,
            clustering_method=ZoneClusteringMethod.KMEANS_QUANTILE_SEEDED,
            target_zone_count=3,
            actual_zone_count=3,
            index_codes_json=["ndmi"],
            start_date=date(2026, 11, 1),
            end_date=date(2026, 12, 20),
            source_scene_count=4,
            source_scene_ids_json=[
                {
                    "scene_id": str(uuid.uuid4()),
                    "stac_item_id": "S2A_MSIL2A_20261215",
                    "acquired_at": "2026-12-15T05:30:00Z",
                    "valid_pixel_fraction": 0.94,
                }
            ],
            effective_native_resolution_m=20,
            output_resolution_m=10,
            resampling_method="bilinear",
            created_by_user_id=user_id,
            completed_at=now,
        )
        db.add(zm)
        db.flush()

        specs = [
            (1, "Z1", "Zone 1 — Low", "#C96D4B", 3.5, 35.0, 350, 70.800, 70.8035),
            (2, "Z2", "Zone 2 — Mid", "#D9A441", 4.0, 40.0, 400, 70.8035, 70.8075),
            (3, "Z3", "Zone 3 — High", "#155734", 2.5, 25.0, 250, 70.8075, 70.810),
        ]
        zone_ids: list[uuid.UUID] = []
        for rank, code, label, color, area_ha, area_pct, px, x0, x1 in specs:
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
                primary_index_mean=0.3,
                primary_index_std=0.05,
            )
            db.add(z)
            db.flush()
            zone_ids.append(z.id)
        db.commit()
        return zm.id, zone_ids


def test_vra_prescription_lifecycle_safety_immutability_and_quota(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    admin_id, admin_token = _create_user(
        session_factory, settings, email="vra-admin@example.org", display_name="VRA Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "VRA Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "North Block", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    zm_id, zone_ids = _seed_ready_zone_map(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
        user_id=admin_id,
    )

    # Seed Phase 13 input catalog item + stock lot (500 kg)
    with session_factory() as db:
        item = InputCatalogItem(
            farm_id=uuid.UUID(farm_id),
            name="Urea 46%",
            category=InputCategory.FERTILIZER,
            unit=MeasurementUnit.KG,
            n_pct=Decimal("46.00"),
            created_by_user_id=admin_id,
        )
        db.add(item)
        db.flush()
        lot = InventoryLot(
            farm_id=uuid.UUID(farm_id),
            input_item_id=item.id,
            batch_code="UREA-2026-01",
            quantity_initial=Decimal("500.0000"),
            quantity_remaining=Decimal("500.0000"),
            unit_cost=Decimal("0.4500"),
            currency_code="USD",
            purchased_at=date(2026, 11, 10),
        )
        db.add(lot)
        db.commit()
        input_item_id = str(item.id)

    # 1. Create draft prescription WITHOUT zone_rates -> zero auto-prescriptions!
    create_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/vra-prescriptions",
        headers=_headers(admin_token),
        json={
            "zone_map_id": str(zm_id),
            "title": "Urea Split Topdress",
            "operation_type": "fertilization",
            "rate_unit": "kg_ha",
            "input_item_id": input_item_id,
            "default_out_of_zone_rate": "0",
            "max_allowed_rate": "220",
        },
    )
    assert create_resp.status_code == 201
    c_body = create_resp.json()
    rx_id = c_body["data"]["prescription"]["id"]
    assert c_body["data"]["prescription"]["product_name"] == "Urea 46%"
    assert c_body["data"]["prescription"]["effective_native_resolution_m"] == 20
    assert c_body["data"]["prescription"]["total_product_quantity"] is None
    assert c_body["data"]["inventory_check"]["status"] == "incomplete_rates"
    zone_rates = c_body["data"]["zone_rates"]
    assert len(zone_rates) == 3
    for zr in zone_rates:
        assert zr["target_rate_per_ha"] is None
        assert zr["zone_total_quantity"] is None

    # 2. Pre-flight gate: missing rates -> 422 invalid_input
    fail_incomplete = client.post(
        f"/api/v1/vra-prescriptions/{rx_id}/export",
        headers=_headers(admin_token),
        json={"export_format": "both", "label_safety_acknowledged": True},
    )
    assert fail_incomplete.status_code == 422
    assert fail_incomplete.json()["error"]["code"] == "invalid_input"
    assert fail_incomplete.json()["error"]["details"]["reason"] == "incomplete_zone_rates"

    # 3. Assign rate exceeding max_allowed_rate (250 > 220) -> 422
    over_cap = client.patch(
        f"/api/v1/vra-prescriptions/{rx_id}",
        headers=_headers(admin_token),
        json={
            "zone_rates": [
                {"zone_rate_id": zone_rates[0]["id"], "target_rate_per_ha": "250"}
            ]
        },
    )
    assert over_cap.status_code == 422
    assert over_cap.json()["error"]["details"]["reason"] == "rate_exceeds_max_cap"

    # 4. Assign valid explicit human rates: 3.5*200 + 4.0*150 + 2.5*100 = 700 + 600 + 250 = 1550 kg
    patch_resp = client.patch(
        f"/api/v1/vra-prescriptions/{rx_id}",
        headers=_headers(admin_token),
        json={
            "zone_rates": [
                {"zone_rate_id": zone_rates[0]["id"], "target_rate_per_ha": "200", "rationale": "Low vigor zone"},
                {"zone_rate_id": zone_rates[1]["id"], "target_rate_per_ha": "150"},
                {"zone_rate_id": zone_rates[2]["id"], "target_rate_per_ha": "100"},
            ]
        },
    )
    assert patch_resp.status_code == 200
    p_body = patch_resp.json()
    assert Decimal(str(p_body["data"]["prescription"]["total_product_quantity"])) == Decimal("1550.0000")
    assert Decimal(str(p_body["data"]["prescription"]["weighted_avg_rate"])) == Decimal("155.0000")
    # Inventory check shows exact deficit: 1550 needed - 500 available = 1050 shortfall
    assert p_body["data"]["inventory_check"]["status"] == "deficit"
    assert Decimal(str(p_body["data"]["inventory_check"]["shortfall_quantity"])) == Decimal("1050.0000")

    # Add 1200 kg stock -> live GET /inventory-check flips to sufficient!
    with session_factory() as db:
        db.add(
            InventoryLot(
                farm_id=uuid.UUID(farm_id),
                input_item_id=uuid.UUID(input_item_id),
                batch_code="UREA-2026-02",
                quantity_initial=Decimal("1200.0000"),
                quantity_remaining=Decimal("1200.0000"),
                unit_cost=Decimal("0.5000"),
                currency_code="USD",
                purchased_at=date(2026, 12, 1),
            )
        )
        db.commit()

    inv_resp = client.get(
        f"/api/v1/vra-prescriptions/{rx_id}/inventory-check",
        headers=_headers(admin_token),
    )
    assert inv_resp.status_code == 200
    assert inv_resp.json()["data"]["status"] == "sufficient"
    assert Decimal(str(inv_resp.json()["data"]["available_quantity"])) == Decimal("1700.0000")

    # 5. Immutability of snapshotted zones: merge Z1 + Z2 on parent ZoneMap!
    merge_resp = client.post(
        f"/api/v1/zone-maps/{zm_id}/merge-zones",
        headers=_headers(admin_token),
        json={"source_zone_id": str(zone_ids[0]), "target_zone_id": str(zone_ids[1])},
    )
    assert merge_resp.status_code == 200
    assert merge_resp.json()["data"]["zone_map"]["actual_zone_count"] == 2

    # Prescription MUST still have its 3 snapshotted zones untouched!
    rx_detail = client.get(
        f"/api/v1/vra-prescriptions/{rx_id}",
        headers=_headers(admin_token),
    )
    assert rx_detail.status_code == 200
    assert len(rx_detail.json()["data"]["zone_rates"]) == 3
    assert [Decimal(str(z["area_ha"])) for z in rx_detail.json()["data"]["zone_rates"]] == [
        Decimal("3.5000"),
        Decimal("4.0000"),
        Decimal("2.5000"),
    ]

    # 6. Pre-flight gate: label_safety_acknowledged=False -> 422
    fail_ack = client.post(
        f"/api/v1/vra-prescriptions/{rx_id}/export",
        headers=_headers(admin_token),
        json={"export_format": "both", "label_safety_acknowledged": False},
    )
    assert fail_ack.status_code == 422
    assert fail_ack.json()["error"]["details"]["reason"] == "label_acknowledgment_required"

    # 7. Approve & export -> 202 Accepted
    export_resp = client.post(
        f"/api/v1/vra-prescriptions/{rx_id}/export",
        headers=_headers(admin_token),
        json={"export_format": "both", "label_safety_acknowledged": True},
    )
    assert export_resp.status_code == 202
    assert export_resp.json()["data"]["prescription"]["status"] == "approved"

    # Simulate worker finishing export -> status='ready' with artifact byte sizes
    with session_factory() as db:
        rx_row = db.get(VraPrescription, uuid.UUID(rx_id))
        assert rx_row is not None
        rx_row.status = VraPrescriptionStatus.READY
        rx_row.shapefile_object_key = f"vra/{farm_id}/{rx_id}/test_shp.zip"
        rx_row.shapefile_filename = "test_shp.zip"
        rx_row.shapefile_byte_size = 524_288  # 0.5 MB
        rx_row.shapefile_sha256 = "a" * 64
        rx_row.isoxml_object_key = f"vra/{farm_id}/{rx_id}/test_iso.zip"
        rx_row.isoxml_filename = "test_iso.zip"
        rx_row.isoxml_byte_size = 524_288  # 0.5 MB
        rx_row.isoxml_sha256 = "b" * 64
        rx_row.expires_at = datetime.now(UTC) + timedelta(days=7)
        rx_row.completed_at = datetime.now(UTC)
        db.commit()

    # 8. Post-export immutability guard -> 409 prescription_locked_after_export
    locked_resp = client.patch(
        f"/api/v1/vra-prescriptions/{rx_id}",
        headers=_headers(admin_token),
        json={"title": "Attempted Mutation"},
    )
    assert locked_resp.status_code == 409
    assert locked_resp.json()["error"]["code"] == "prescription_locked_after_export"

    # 9. QuotaService live storage_mb_used reflects 1.0 MB
    q_resp = client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_headers(admin_token))
    assert q_resp.status_code == 200
    assert q_resp.json()["storage_mb_used"] == 1.0

    # 10. Presigned downloads work cleanly
    dl_shp = client.get(
        f"/api/v1/vra-prescriptions/{rx_id}/download?artifact=shapefile",
        headers=_headers(admin_token),
    )
    assert dl_shp.status_code == 200
    assert dl_shp.json()["artifact"] == "shapefile"
    assert dl_shp.json()["sha256_checksum"] == "a" * 64

    # 11. Expired download returns 410 export_expired
    with session_factory() as db:
        rx_row = db.get(VraPrescription, uuid.UUID(rx_id))
        assert rx_row is not None
        rx_row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()

    dl_exp = client.get(
        f"/api/v1/vra-prescriptions/{rx_id}/download?artifact=isoxml",
        headers=_headers(admin_token),
    )
    assert dl_exp.status_code == 410
    assert dl_exp.json()["error"]["code"] == "export_expired"

    # Delete frees storage quota back to 0.0
    del_resp = client.delete(
        f"/api/v1/vra-prescriptions/{rx_id}",
        headers=_headers(admin_token),
    )
    assert del_resp.status_code == 200
    q_after = client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_headers(admin_token))
    assert q_after.json()["storage_mb_used"] == 0.0

    # Methodology includes vra-export-v1.0
    meth = client.get("/api/v1/methodology").json()
    assert any(f["method_version"] == "vra-export-v1.0" for f in meth["formulas"])


def test_vra_bola_role_matrix(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    admin_id, admin_token = _create_user(
        session_factory, settings, email="vra-owner@example.org", display_name="Owner"
    )
    res_id, res_token = _create_user(
        session_factory, settings, email="vra-researcher@example.org", display_name="Researcher"
    )
    agro_id, agro_token = _create_user(
        session_factory, settings, email="vra-agro@example.org", display_name="Agronomist"
    )
    _outsider_id, outsider_token = _create_user(
        session_factory, settings, email="vra-outsider@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "BOLA VRA Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "BOLA Parcel", "boundary": SAMPLE_POLYGON},
    ).json()["id"]
    zm_id, _ = _seed_ready_zone_map(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
        user_id=admin_id,
    )

    with session_factory() as db:
        db.add(
            FarmMembership(
                farm_id=uuid.UUID(farm_id),
                user_id=res_id,
                role=FarmRole.RESEARCHER,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.add(
            FarmMembership(
                farm_id=uuid.UUID(farm_id),
                user_id=agro_id,
                role=FarmRole.AGRONOMIST,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.commit()

    # Agronomist creates and assigns rates
    c_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/vra-prescriptions",
        headers=_headers(agro_token),
        json={
            "zone_map_id": str(zm_id),
            "title": "Agronomist VRA",
            "operation_type": "spraying",
            "rate_unit": "l_ha",
            "product_name": "Foliar Spray",
        },
    )
    assert c_resp.status_code == 201
    rx_id = c_resp.json()["data"]["prescription"]["id"]
    zr_id = c_resp.json()["data"]["zone_rates"][0]["id"]

    # Mark ready so download can be tested
    with session_factory() as db:
        rx_row = db.get(VraPrescription, uuid.UUID(rx_id))
        assert rx_row is not None
        rx_row.status = VraPrescriptionStatus.READY
        rx_row.isoxml_object_key = f"vra/{farm_id}/{rx_id}/iso.zip"
        rx_row.isoxml_filename = "iso.zip"
        rx_row.isoxml_byte_size = 1024
        rx_row.isoxml_sha256 = "c" * 64
        rx_row.expires_at = datetime.now(UTC) + timedelta(days=7)
        db.commit()

    # Researcher CAN read list, detail, inventory check, and download ready export (200)
    assert (
        client.get(
            f"/api/v1/parcels/{parcel_id}/vra-prescriptions",
            headers=_headers(res_token),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/vra-prescriptions/{rx_id}",
            headers=_headers(res_token),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/vra-prescriptions/{rx_id}/inventory-check",
            headers=_headers(res_token),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/vra-prescriptions/{rx_id}/download?artifact=isoxml",
            headers=_headers(res_token),
        ).status_code
        == 200
    )

    # Researcher receives 403 insufficient_scope on create, edit, export, delete
    for method, url, body in [
        (
            "POST",
            f"/api/v1/parcels/{parcel_id}/vra-prescriptions",
            {
                "zone_map_id": str(zm_id),
                "title": "Blocked",
                "operation_type": "fertilization",
                "rate_unit": "kg_ha",
                "product_name": "Urea",
            },
        ),
        (
            "PATCH",
            f"/api/v1/vra-prescriptions/{rx_id}",
            {"zone_rates": [{"zone_rate_id": zr_id, "target_rate_per_ha": "10"}]},
        ),
        (
            "POST",
            f"/api/v1/vra-prescriptions/{rx_id}/export",
            {"export_format": "isoxml_zip", "label_safety_acknowledged": True},
        ),
        ("DELETE", f"/api/v1/vra-prescriptions/{rx_id}", None),
    ]:
        r = client.request(method, url, headers=_headers(res_token), json=body)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "insufficient_scope"

    # Outsider receives 403 on every route
    assert (
        client.get(
            f"/api/v1/parcels/{parcel_id}/vra-prescriptions",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/vra-prescriptions/{rx_id}",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/vra-prescriptions/{rx_id}/download?artifact=isoxml",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/vra-prescriptions/{rx_id}/clone",
            headers=_headers(res_token),
            json={},
        ).status_code
        == 403
    )


def test_vra_clone_archived_parent_zonemap_resilience_and_timezone_unpriced_lots(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    admin_id, admin_token = _create_user(
        session_factory, settings, email="vra-clone@example.org", display_name="VRA Clone"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Clone Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Clone Parcel", "boundary": SAMPLE_POLYGON},
    ).json()["id"]
    zm_id, _ = _seed_ready_zone_map(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
        user_id=admin_id,
    )

    today_ist = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date()
    with session_factory() as db:
        item = InputCatalogItem(
            farm_id=uuid.UUID(farm_id),
            name="DAP 18-46-0",
            category=InputCategory.FERTILIZER,
            unit=MeasurementUnit.KG,
            created_by_user_id=admin_id,
        )
        db.add(item)
        db.flush()
        # Lot 1: unpriced, valid today in Asia/Kolkata
        db.add(
            InventoryLot(
                farm_id=uuid.UUID(farm_id),
                input_item_id=item.id,
                batch_code="DAP-UNPRICED",
                quantity_initial=Decimal("200.0000"),
                quantity_remaining=Decimal("200.0000"),
                unit_cost=None,
                currency_code="INR",
                purchased_at=today_ist - timedelta(days=5),
                expires_at=today_ist + timedelta(days=30),
            )
        )
        # Lot 2: priced, valid today
        db.add(
            InventoryLot(
                farm_id=uuid.UUID(farm_id),
                input_item_id=item.id,
                batch_code="DAP-PRICED",
                quantity_initial=Decimal("300.0000"),
                quantity_remaining=Decimal("300.0000"),
                unit_cost=Decimal("27.0000"),
                currency_code="INR",
                purchased_at=today_ist - timedelta(days=2),
                expires_at=today_ist + timedelta(days=10),
            )
        )
        # Lot 3: expired yesterday in Asia/Kolkata
        db.add(
            InventoryLot(
                farm_id=uuid.UUID(farm_id),
                input_item_id=item.id,
                batch_code="DAP-EXPIRED",
                quantity_initial=Decimal("999.0000"),
                quantity_remaining=Decimal("999.0000"),
                unit_cost=Decimal("20.0000"),
                currency_code="INR",
                purchased_at=today_ist - timedelta(days=30),
                expires_at=today_ist - timedelta(days=1),
            )
        )
        db.commit()
        item_id = str(item.id)

    create_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/vra-prescriptions",
        headers=_headers(admin_token),
        json={
            "zone_map_id": str(zm_id),
            "title": "Basal DAP Application",
            "operation_type": "fertilization",
            "rate_unit": "kg_ha",
            "input_item_id": item_id,
            "default_out_of_zone_rate": "0",
            "max_allowed_rate": "150",
        },
    )
    assert create_resp.status_code == 201
    rx_id = create_resp.json()["data"]["prescription"]["id"]
    zr_ids = [zr["id"] for zr in create_resp.json()["data"]["zone_rates"]]

    patch_resp = client.patch(
        f"/api/v1/vra-prescriptions/{rx_id}",
        headers=_headers(admin_token),
        json={
            "zone_rates": [
                {"zone_rate_id": zr_ids[0], "target_rate_per_ha": "100", "rationale": "Zone 1"},
                {"zone_rate_id": zr_ids[1], "target_rate_per_ha": "80"},
                {"zone_rate_id": zr_ids[2], "target_rate_per_ha": "60"},
            ]
        },
    )
    assert patch_resp.status_code == 200
    inv = patch_resp.json()["data"]["inventory_check"]
    assert Decimal(str(inv["available_quantity"])) == Decimal("500.0000")
    assert inv["active_lot_count"] == 2
    assert inv["expiring_soon_lot_count"] == 1
    assert inv["unpriced_lot_count"] == 1

    # Mark ready -> soft-archive parent ZoneMap -> detail, download, and clone MUST ALL succeed!
    with session_factory() as db:
        rx_row = db.get(VraPrescription, uuid.UUID(rx_id))
        assert rx_row is not None
        rx_row.status = VraPrescriptionStatus.READY
        rx_row.label_safety_acknowledged = True
        rx_row.approved_by_user_id = admin_id
        rx_row.approved_at = datetime.now(UTC)
        rx_row.shapefile_object_key = f"vra/{farm_id}/{rx_id}/dap_shp.zip"
        rx_row.shapefile_filename = "dap_shp.zip"
        rx_row.shapefile_byte_size = 2048
        rx_row.shapefile_sha256 = "d" * 64
        rx_row.expires_at = datetime.now(UTC) + timedelta(days=5)
        db.commit()

    del_zm = client.delete(f"/api/v1/zone-maps/{zm_id}", headers=_headers(admin_token))
    assert del_zm.status_code == 200

    assert (
        client.get(f"/api/v1/vra-prescriptions/{rx_id}", headers=_headers(admin_token)).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/vra-prescriptions/{rx_id}/download?artifact=shapefile",
            headers=_headers(admin_token),
        ).status_code
        == 200
    )

    clone_resp = client.post(
        f"/api/v1/vra-prescriptions/{rx_id}/clone",
        headers=_headers(admin_token),
        json={},
    )
    assert clone_resp.status_code == 201
    c_data = clone_resp.json()["data"]
    cloned_rx = c_data["prescription"]
    assert cloned_rx["id"] != rx_id
    assert cloned_rx["title"] == "Basal DAP Application (Copy)"
    assert cloned_rx["status"] == "draft"
    assert cloned_rx["label_safety_acknowledged"] is False
    assert cloned_rx["approved_by_user_id"] is None
    assert cloned_rx["shapefile_ready"] is False
    assert cloned_rx["shapefile_byte_size"] == 0
    assert cloned_rx["isoxml_ready"] is False
    assert len(c_data["zone_rates"]) == 3
    assert [Decimal(str(z["target_rate_per_ha"])) for z in c_data["zone_rates"]] == [
        Decimal("100.0000"),
        Decimal("80.0000"),
        Decimal("60.0000"),
    ]

    # Also test cloning expired and failed prescriptions with custom title
    for extra_status in (VraPrescriptionStatus.EXPIRED, VraPrescriptionStatus.FAILED):
        with session_factory() as db:
            rx_row = db.get(VraPrescription, uuid.UUID(rx_id))
            assert rx_row is not None
            rx_row.status = extra_status
            db.commit()
        r_extra = client.post(
            f"/api/v1/vra-prescriptions/{rx_id}/clone",
            headers=_headers(admin_token),
            json={"title": f"Cloned From {extra_status.value}"},
        )
        assert r_extra.status_code == 201
        assert r_extra.json()["data"]["prescription"]["status"] == "draft"
        assert r_extra.json()["data"]["prescription"]["title"] == f"Cloned From {extra_status.value}"
