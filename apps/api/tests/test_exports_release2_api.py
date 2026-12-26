# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.security import create_access_token, hash_password

POLYGON_A = {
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


def test_exports_api_accepts_release2_domains_and_keeps_synthetic_opt_in(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    now = datetime.now(UTC)

    with session_factory() as db:
        user = User(
            email="r2-api-exp@example.org",
            password_hash=hash_password("R2ApiExp2026!"),
            display_name="R2 Export API User",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)

    headers = {"Authorization": f"Bearer {token}"}
    farm_id = client.post(
        "/api/v1/farms",
        headers=headers,
        json={"name": "R2 Export API Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=headers,
        json={"name": "Plot R2", "boundary": POLYGON_A},
    ).json()["id"]

    r2_domains = [
        "parcels",
        "field_events",
        "application_logs",
        "cost_entries",
        "harvest_records",
        "advisories",
        "parcel_calibrations",
    ]
    resp = client.post(
        "/api/v1/exports",
        headers=headers,
        json={
            "farm_id": farm_id,
            "format": "csv",
            "title": "Release 2 Operations Bundle",
            "domains": r2_domains,
            "parcel_ids": [parcel_id],
        },
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["domains"] == r2_domains
    assert body["filters"]["include_simulated_telemetry"] is False

    # Default domains when omitted includes Release 2 domains and excludes telemetry_simulated
    default_resp = client.post(
        "/api/v1/exports",
        headers=headers,
        json={
            "farm_id": farm_id,
            "format": "json",
            "parcel_ids": [parcel_id],
        },
    )
    assert default_resp.status_code == 202, default_resp.text
    default_domains = default_resp.json()["domains"]
    for dom in r2_domains:
        assert dom in default_domains
    assert "telemetry_simulated" not in default_domains

    # Public /api/v1/methodology includes calibration-override-v1.0 & research-compare-v1.0
    meth_resp = client.get("/api/v1/methodology")
    assert meth_resp.status_code == 200
    versions = {f["method_version"] for f in meth_resp.json()["formulas"]}
    assert "calibration-override-v1.0" in versions
    assert "research-compare-v1.0" in versions
    assert "soil-lab-csv-v1.0" in versions
    _ = uuid.UUID(body["id"])
