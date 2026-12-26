# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.security import create_access_token, hash_password

PARCEL_POLY = {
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
            password_hash=hash_password("EconBola2026!"),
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


def test_economics_phi_warning_cross_farm_rejection_and_4_role_bola(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    _admin_id, admin_token = _create_user(
        session_factory, settings, email="econ-admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_token = _create_user(
        session_factory, settings, email="econ-farmer@example.org", display_name="Farmer"
    )
    agro_id, agro_token = _create_user(
        session_factory, settings, email="econ-agro@example.org", display_name="Agronomist"
    )
    researcher_id, researcher_token = _create_user(
        session_factory, settings, email="econ-res@example.org", display_name="Researcher"
    )
    _outsider_id, outsider_token = _create_user(
        session_factory, settings, email="econ-out@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Economics & Compliance Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    other_farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(outsider_token),
        json={"name": "Outsider Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    with session_factory() as db:
        for uid, role in (
            (farmer_id, FarmRole.FARMER),
            (agro_id, FarmRole.AGRONOMIST),
            (researcher_id, FarmRole.RESEARCHER),
        ):
            db.add(
                FarmMembership(
                    farm_id=uuid.UUID(farm_id),
                    user_id=uid,
                    role=role,
                    status=MembershipStatus.ACTIVE,
                )
            )
        db.commit()

    parcel_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "South Soy Block", "boundary": PARCEL_POLY},
    ).json()
    parcel_id = parcel_resp["id"]
    parcel_area = Decimal(str(parcel_resp["area_ha"]))

    # Cross-farm catalog item for isolation check
    other_item_id = client.post(
        f"/api/v1/farms/{other_farm_id}/catalog",
        headers=_headers(outsider_token),
        json={"name": "Other Spray", "category": "crop_protection", "unit": "l"},
    ).json()["id"]

    # 1. Farmer creates catalog item (PHI=21 days, REI=12 hours) & inventory lot
    fungicide_resp = client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(farmer_token),
        json={
            "name": "Azoxystrobin Fungicide",
            "category": "crop_protection",
            "unit": "l",
            "phi_days": 21,
            "rei_hours": 12,
        },
    )
    assert fungicide_resp.status_code == 201
    fungicide_id = fungicide_resp.json()["id"]

    lot_resp = client.post(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(farmer_token),
        json={
            "input_item_id": fungicide_id,
            "batch_code": "AZO-88",
            "quantity_initial": "20.0",
            "unit_cost": "45.00",
            "currency_code": "USD",
            "purchased_at": "2026-07-01",
        },
    )
    assert lot_resp.status_code == 201
    lot_id = lot_resp.json()["id"]

    # 2. Cross-farm input_item_id rejected with 403
    cross_app = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(farmer_token),
        json={
            "operation_type": "spraying",
            "input_item_id": other_item_id,
            "applied_at": "2026-07-10T07:00:00Z",
        },
    )
    assert cross_app.status_code == 403

    # 3. Agronomist logs spray application (OPERATIONS_WRITE allowed) -> earliest_safe_harvest_date = 2026-07-31
    spray_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(agro_token),
        json={
            "operation_type": "spraying",
            "input_item_id": fungicide_id,
            "inventory_lot_id": lot_id,
            "applied_at": "2026-07-10T07:00:00Z",
            "quantity_total": "2.0",
            "unit": "l",
            "area_treated_ha": "2.0",
        },
    )
    assert spray_resp.status_code == 201
    spray_data = spray_resp.json()["data"]
    assert spray_data["earliest_safe_harvest_date"] == "2026-07-31"
    assert spray_data["earliest_reentry_at"] == "2026-07-10T19:00:00Z"
    assert "Informational interval" in spray_data["safety_interval_disclaimer"]

    # 4. Economics before harvest returns INSUFFICIENT_INPUTS
    econ_before = client.get(f"/api/v1/farms/{farm_id}/economics", headers=_headers(researcher_token))
    assert econ_before.status_code == 200
    eb_json = econ_before.json()
    assert eb_json["provenance"]["epistemic_badge"] == "INSUFFICIENT_INPUTS"
    assert eb_json["data"]["status"] == "insufficient_inputs"
    assert "harvest_records" in eb_json["data"]["missing_inputs"]
    assert Decimal(eb_json["data"]["currencies"][0]["total_cost"]) == Decimal("90.00")

    # 5. Harvest recorded BEFORE 2026-07-31 triggers phi_warning_flag = True
    harvest_early = client.post(
        f"/api/v1/parcels/{parcel_id}/harvests",
        headers=_headers(farmer_token),
        json={
            "harvested_at": "2026-07-25",
            "crop_name": "Soybean",
            "harvested_area_ha": "2.0",
            "gross_quantity_kg": "6000.00",
            "sale_price_per_kg": "0.50",
            "currency_code": "USD",
        },
    )
    assert harvest_early.status_code == 201
    h_body = harvest_early.json()
    assert h_body["phi_warning_flag"] is True
    assert "2026-07-31" in h_body["phi_warning_message"]
    assert Decimal(h_body["gross_revenue"]) == Decimal("3000.00")

    # Direct cost entry ($110.00)
    cost_resp = client.post(
        f"/api/v1/farms/{farm_id}/costs",
        headers=_headers(farmer_token),
        json={
            "parcel_id": parcel_id,
            "category": "labor",
            "description": "Combine operator",
            "incurred_on": "2026-07-25",
            "amount": "110.00",
            "currency_code": "USD",
        },
    )
    assert cost_resp.status_code == 201
    cost_id = cost_resp.json()["id"]

    # Economics now computes exact margin ($3000 - $200 = $2800) and cost/ha
    econ_after = client.get(f"/api/v1/farms/{farm_id}/economics", headers=_headers(researcher_token))
    assert econ_after.status_code == 200
    ea_json = econ_after.json()
    assert ea_json["provenance"]["epistemic_badge"] == "MEASURED"
    assert ea_json["data"]["status"] == "computed"
    usd_cur = ea_json["data"]["currencies"][0]
    assert Decimal(usd_cur["total_cost"]) == Decimal("200.00")
    assert Decimal(usd_cur["total_gross_revenue"]) == Decimal("3000.00")
    assert Decimal(usd_cur["net_margin"]) == Decimal("2800.00")
    expected_cost_per_ha = (Decimal("200.00") / parcel_area).quantize(Decimal("0.01"))
    assert Decimal(usd_cur["cost_per_ha"]) == expected_cost_per_ha

    # 6. Full 4-Role BOLA Matrix
    # Researcher: reads 200, writes 403 everywhere
    assert client.get(f"/api/v1/farms/{farm_id}/catalog", headers=_headers(researcher_token)).status_code == 200
    assert client.get(f"/api/v1/farms/{farm_id}/inventory-lots", headers=_headers(researcher_token)).status_code == 200
    assert (
        client.get(f"/api/v1/parcels/{parcel_id}/applications", headers=_headers(researcher_token)).status_code == 200
    )
    assert client.get(f"/api/v1/farms/{farm_id}/costs", headers=_headers(researcher_token)).status_code == 200
    assert client.get(f"/api/v1/parcels/{parcel_id}/harvests", headers=_headers(researcher_token)).status_code == 200

    assert client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(researcher_token),
        json={"name": "Res Item", "category": "other", "unit": "unit"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(researcher_token),
        json={
            "input_item_id": fungicide_id,
            "batch_code": "R1",
            "quantity_initial": "5",
            "purchased_at": "2026-07-02",
        },
    ).status_code == 403
    assert client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(researcher_token),
        json={"operation_type": "tillage", "applied_at": "2026-07-12T08:00:00Z"},
    ).status_code == 403
    assert client.delete(
        f"/api/v1/applications/{spray_data['id']}",
        headers=_headers(researcher_token),
    ).status_code == 403
    assert client.post(
        f"/api/v1/farms/{farm_id}/costs",
        headers=_headers(researcher_token),
        json={"category": "other", "description": "x", "incurred_on": "2026-07-12", "amount": "1.00"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/parcels/{parcel_id}/harvests",
        headers=_headers(researcher_token),
        json={"harvested_at": "2026-08-01", "crop_name": "Soy", "gross_quantity_kg": "100"},
    ).status_code == 403

    # Agronomist: OPERATIONS_WRITE succeeds, PARCEL_WRITE returns 403
    agro_app = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(agro_token),
        json={"operation_type": "tillage", "applied_at": "2026-07-12T08:00:00Z"},
    )
    assert agro_app.status_code == 201
    assert client.delete(
        f"/api/v1/applications/{agro_app.json()['data']['id']}",
        headers=_headers(agro_token),
    ).status_code == 200
    assert client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(agro_token),
        json={"name": "Agro Item", "category": "other", "unit": "unit"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(agro_token),
        json={
            "input_item_id": fungicide_id,
            "batch_code": "A1",
            "quantity_initial": "5",
            "purchased_at": "2026-07-02",
        },
    ).status_code == 403
    assert client.post(
        f"/api/v1/farms/{farm_id}/costs",
        headers=_headers(agro_token),
        json={"category": "other", "description": "x", "incurred_on": "2026-07-12", "amount": "1.00"},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/costs/{cost_id}",
        headers=_headers(agro_token),
        json={"description": "Edited"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/parcels/{parcel_id}/harvests",
        headers=_headers(agro_token),
        json={"harvested_at": "2026-08-01", "crop_name": "Soy", "gross_quantity_kg": "100"},
    ).status_code == 403

    # Outsider non-member: 403 everywhere
    assert client.get(f"/api/v1/farms/{farm_id}/catalog", headers=_headers(outsider_token)).status_code == 403
    assert client.get(f"/api/v1/farms/{farm_id}/economics", headers=_headers(outsider_token)).status_code == 403
    assert (
        client.get(
            f"/api/v1/parcels/{parcel_id}/applied-nutrients",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/costs/{cost_id}", headers=_headers(outsider_token)).status_code == 403

    # Admin can archive harvest & cost
    assert client.delete(f"/api/v1/harvests/{h_body['id']}", headers=_headers(admin_token)).status_code == 200
    assert client.delete(f"/api/v1/costs/{cost_id}", headers=_headers(admin_token)).status_code == 200

    # Sync /api/v1/methodology includes farm-economics-v1.0
    meth = client.get("/api/v1/methodology").json()
    versions = {f["method_version"] for f in meth["formulas"]}
    assert "farm-economics-v1.0" in versions
