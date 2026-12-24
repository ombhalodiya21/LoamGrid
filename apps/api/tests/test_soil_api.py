# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.soil import (
    SoilDepthInterval,
    SoilEstimate,
    SoilEstimateStatus,
    SoilPropertyCode,
    SoilSample,
)
from loamgrid_core.security import create_access_token, hash_password
from loamgrid_core.soil.soilgrids_units import SOILGRIDS_DEPTHS, SOILGRIDS_PROPERTY_SPECS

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
            password_hash=hash_password("SoilApiTest2026!"),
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


def _seed_soilgrids_48(
    session_factory: sessionmaker[Session],
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID,
) -> None:
    now_utc = datetime.now(UTC)
    base_means = {
        "phh2o": 7.4,
        "soc": 14.5,
        "nitrogen": 1.8,
        "clay": 32.0,
        "sand": 41.0,
        "silt": 27.0,
        "bdod": 1.42,
        "cec": 21.5,
    }
    with session_factory() as db:
        for prop_code, spec in SOILGRIDS_PROPERTY_SPECS.items():
            for idx, (depth_label, top_cm, bottom_cm) in enumerate(SOILGRIDS_DEPTHS):
                mean_v = round(base_means[prop_code] + idx * 0.1, 2)
                db.add(
                    SoilEstimate(
                        parcel_id=parcel_id,
                        farm_id=farm_id,
                        spatial_cell_key="soilgrids:v2:lat=+22.3050:lon=+70.8050:spec=test",
                        query_lon=70.805,
                        query_lat=22.305,
                        property_code=SoilPropertyCode(prop_code),
                        depth_label=SoilDepthInterval(depth_label),
                        depth_top_cm=top_cm,
                        depth_bottom_cm=bottom_cm,
                        mean_value=mean_v,
                        q05_value=round(mean_v - 0.4, 2),
                        q50_value=mean_v,
                        q95_value=round(mean_v + 0.4, 2),
                        uncertainty_value=0.3,
                        unit=spec.conventional_unit,
                        mapped_unit=spec.mapped_unit,
                        conversion_factor=spec.d_factor,
                        status=SoilEstimateStatus.AVAILABLE,
                        source_identifier="soilgrids:v2:test",
                        retrieved_at=now_utc,
                        is_stale_cache=False,
                    )
                )
        db.commit()


def _invite_and_accept_role(
    client: TestClient,
    session_factory: sessionmaker[Session],
    email_adapter: object,
    settings: Settings,
    *,
    farm_id: str,
    admin_token: str,
    invitee_email: str,
    role: str,
) -> str:
    resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers=_headers(admin_token),
        json={"email": invitee_email, "role": role},
    )
    assert resp.status_code == 201
    # Extract token from recorded email
    sent = email_adapter.sent  # type: ignore[attr-defined]
    last_body = sent[-1].text_body
    token_marker = "token="
    raw_token = last_body.split(token_marker, 1)[1].split()[0].strip()

    _, invitee_token = _create_user(
        session_factory,
        settings,
        email=invitee_email,
        display_name=role.title(),
    )
    accept_resp = client.post(
        "/api/v1/invitations/accept",
        headers=_headers(invitee_token),
        json={"token": raw_token},
    )
    assert accept_resp.status_code == 200
    return invitee_token


def test_soil_separation_proximity_csv_import_nutrient_balance_and_bola(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    _, admin_token = _create_user(
        session_factory, settings, email="soil-admin@example.org", display_name="Admin"
    )
    _, outsider_token = _create_user(
        session_factory, settings, email="soil-outsider@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Soil Lab Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Soil Block A", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    # Invite researcher and agronomist members
    researcher_token = _invite_and_accept_role(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        invitee_email="soil-researcher@example.org",
        role="researcher",
    )
    agronomist_token = _invite_and_accept_role(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        invitee_email="soil-agronomist@example.org",
        role="agronomist",
    )

    # 1. Seed 48 SoilGrids rows -> verify GET /soil/estimates returns ONLY global_model/ESTIMATED
    _seed_soilgrids_48(
        session_factory,
        farm_id=uuid.UUID(farm_id),
        parcel_id=uuid.UUID(parcel_id),
    )
    est_resp = client.get(f"/api/v1/parcels/{parcel_id}/soil/estimates", headers=_headers(researcher_token))
    assert est_resp.status_code == 200
    est_body = est_resp.json()
    assert est_body["provenance"]["data_kind"] == "global_model"
    assert est_body["provenance"]["epistemic_badge"] == "ESTIMATED"
    assert est_body["provenance"]["spatial_resolution_m"] == 250.0
    assert est_body["data"]["inferred_topsoil_texture"] == "Clay Loam"
    assert len(est_body["data"]["properties"]) == 8

    # 2. Point 5 km outside parcel -> 422 invalid_input (sample_point_outside_parcel)
    outside_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        headers=_headers(agronomist_token),
        json={
            "sample_code": "OUT-01",
            "longitude": 70.900,
            "latitude": 22.350,
            "sampled_at": "2026-03-10",
            "depth_top_cm": 0,
            "depth_bottom_cm": 15,
            "results": [{"analyte_code": "ph", "measured_value": 7.1}],
        },
    )
    assert outside_resp.status_code == 422
    assert outside_resp.json()["error"]["code"] == "invalid_input"
    assert outside_resp.json()["error"]["details"]["reason"] == "sample_point_outside_parcel"

    # 3. Valid sample inside parcel created by agronomist -> MEASURED, within_parcel_boundary=True
    create_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        headers=_headers(agronomist_token),
        json={
            "sample_code": "LAB-01",
            "longitude": 70.805,
            "latitude": 22.305,
            "sampled_at": "2026-03-10",
            "depth_top_cm": 0,
            "depth_bottom_cm": 15,
            "lab_name": "Gujarat Soil Lab",
            "lab_method": "1:2.5 H2O pH; Walkley-Black OC",
            "results": [
                {"analyte_code": "ph", "measured_value": 7.8},
                {"analyte_code": "organic_carbon_pct", "measured_value": 1.15},
            ],
        },
    )
    assert create_resp.status_code == 201
    created_sample = create_resp.json()["data"]
    assert created_sample["within_parcel_boundary"] is True
    assert create_resp.json()["provenance"]["data_kind"] == "lab_measured"
    assert create_resp.json()["provenance"]["epistemic_badge"] == "MEASURED"
    sample_id = created_sample["id"]

    # 4. Comparison endpoint keeps SoilGrids and Lab strictly separated with clean SOC g/kg conversion
    comp_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/soil/comparison",
        headers=_headers(researcher_token),
    )
    assert comp_resp.status_code == 200
    comp = comp_resp.json()
    assert comp["modeled_baseline"]["provenance"]["epistemic_badge"] == "ESTIMATED"
    assert comp["measured_lab_samples"]["provenance"]["epistemic_badge"] == "MEASURED"
    soc_delta = next(d for d in comp["depth_aligned_deltas"] if d["property_code"] == "soc")
    assert soc_delta["unit"] == "g/kg"
    assert soc_delta["comparison_unit"] == "g/kg"
    assert "organic_carbon_pct" in soc_delta["conversion_note"]
    assert "10.0" in soc_delta["conversion_note"]
    assert soc_delta["lab_measured_value"] == 11.5  # 1.15% * 10 = 11.5 g/kg
    assert soc_delta["matched_soilgrids_depth_label"] == "5-15cm"

    ph_delta = next(d for d in comp["depth_aligned_deltas"] if d["property_code"] == "phh2o")
    assert ph_delta["comparison_unit"] == "pH"
    assert "1:1" in ph_delta["conversion_note"]

    # 5. CSV template download
    tpl_resp = client.get("/api/v1/soil/lab-csv-template", headers=_headers(researcher_token))
    assert tpl_resp.status_code == 200
    assert "text/csv" in tpl_resp.headers["content-type"]
    assert "sample_code,sampled_at,longitude,latitude" in tpl_resp.text

    # 6. Bulk CSV import: dry_run=True writes 0 rows; all_or_nothing=True rolls back on 1 bad row
    bad_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\n"
        "CSV-OK,2026-03-11,70.806,22.306,0,15,7.3\n"
        "CSV-BAD,2026-03-11,70.806,22.306,0,15,17.2\n"
    )
    dry_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
        headers=_headers(admin_token),
        json={"csv_text": bad_csv, "dry_run": True, "all_or_nothing": True},
    )
    assert dry_resp.status_code == 200
    dry_data = dry_resp.json()["data"]
    assert dry_data["dry_run"] is True
    assert dry_data["imported_count"] == 0
    assert len(dry_data["errors"]) == 1
    assert dry_data["errors"][0]["row_number"] == 3

    atomic_fail_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
        headers=_headers(admin_token),
        json={"csv_text": bad_csv, "dry_run": False, "all_or_nothing": True},
    )
    assert atomic_fail_resp.status_code == 200
    assert atomic_fail_resp.json()["data"]["imported_count"] == 0

    good_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph,phosphorus_ppm\n"
        "CSV-01,2026-03-11,70.806,22.306,0,15,7.3,22.0\n"
        "CSV-02,2026-03-12,70.807,22.307,15,30,7.5,18.0\n"
    )
    import_ok = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
        headers=_headers(admin_token),
        json={"csv_text": good_csv, "dry_run": False, "all_or_nothing": True},
    )
    assert import_ok.status_code == 200
    assert import_ok.json()["data"]["imported_count"] == 2

    with session_factory() as db:
        active_samples = list(
            db.execute(
                select(SoilSample).where(
                    SoilSample.parcel_id == uuid.UUID(parcel_id),
                    SoilSample.archived_at.is_(None),
                )
            ).scalars()
        )
        assert len(active_samples) == 3

    # 7. Nutrient balance endpoint + methodology sync check
    nb_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/nutrient-balance",
        headers=_headers(researcher_token),
        json={
            "crop_slug": "winter_wheat",
            "target_yield_t_ha": 5.0,
            "applied_n_kg_ha": 120.0,
            "applied_p2o5_kg_ha": 40.0,
            "applied_k2o_kg_ha": 30.0,
        },
    )
    assert nb_resp.status_code == 200
    assert nb_resp.json()["data"]["status"] == "computed"
    assert nb_resp.json()["provenance"]["epistemic_badge"] == "ESTIMATED"

    meth_resp = client.get("/api/v1/methodology")
    assert meth_resp.status_code == 200
    formula_ids = {f["id"]: f for f in meth_resp.json()["formulas"]}
    assert formula_ids["soilgrids_baseline"]["method_version"] == "soilgrids-v2-parse-v1.0"
    assert "partial_nutrient_balance" in formula_ids

    # 8. BOLA matrix: researcher gets 403 on all writes; outsider gets 403 everywhere
    assert (
        client.post(
            f"/api/v1/parcels/{parcel_id}/soil/samples",
            headers=_headers(researcher_token),
            json={
                "sample_code": "R-01",
                "longitude": 70.805,
                "latitude": 22.305,
                "sampled_at": "2026-03-10",
                "depth_top_cm": 0,
                "depth_bottom_cm": 15,
                "results": [{"analyte_code": "ph", "measured_value": 7.0}],
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
            headers=_headers(researcher_token),
            json={"csv_text": good_csv, "dry_run": True},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/soil/samples/{sample_id}",
            headers=_headers(researcher_token),
            json={"notes": "Forbidden"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/soil/samples/{sample_id}",
            headers=_headers(researcher_token),
        ).status_code
        == 403
    )
    for path in (
        f"/api/v1/parcels/{parcel_id}/soil/estimates",
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        f"/api/v1/parcels/{parcel_id}/soil/comparison",
    ):
        assert client.get(path, headers=_headers(outsider_token)).status_code == 403
    assert (
        client.post(
            f"/api/v1/parcels/{parcel_id}/soil/nutrient-balance",
            headers=_headers(outsider_token),
            json={"crop_slug": "winter_wheat", "target_yield_t_ha": 5.0},
        ).status_code
        == 403
    )

    # 9. Agronomist PATCH + DELETE (soft-archive)
    patch_resp = client.patch(
        f"/api/v1/soil/samples/{sample_id}",
        headers=_headers(agronomist_token),
        json={"notes": "Updated note"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["notes"] == "Updated note"

    del_resp = client.delete(
        f"/api/v1/soil/samples/{sample_id}",
        headers=_headers(agronomist_token),
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["archived"] is True


def test_soil_proximity_35m_vs_80m_dry_run_formula_guard_and_archived_code_reuse(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email_adapter, settings = test_context
    _, admin_token = _create_user(
        session_factory, settings, email="soil-hardening@example.org", display_name="Auditor"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Spatial Audit Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Boundary Test Block", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    # 1. Inside polygon -> 201 with within_parcel_boundary = True
    inside_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        headers=_headers(admin_token),
        json={
            "sample_code": "S-2026-01",
            "longitude": 70.805,
            "latitude": 22.305,
            "sampled_at": "2026-03-10",
            "depth_top_cm": 0,
            "depth_bottom_cm": 15,
            "results": [{"analyte_code": "ph", "measured_value": 7.2}],
        },
    )
    assert inside_resp.status_code == 201
    assert inside_resp.json()["data"]["within_parcel_boundary"] is True
    first_id = inside_resp.json()["data"]["id"]

    # 2. ~35 m north of northern edge (lat=22.310 + 0.000315 ~= +35.1 m) -> 201 within drift buffer
    drift_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        headers=_headers(admin_token),
        json={
            "sample_code": "S-35M-01",
            "longitude": 70.805,
            "latitude": 22.310315,
            "sampled_at": "2026-03-10",
            "depth_top_cm": 0,
            "depth_bottom_cm": 15,
            "results": [{"analyte_code": "ph", "measured_value": 7.3}],
        },
    )
    assert drift_resp.status_code == 201
    assert drift_resp.json()["data"]["within_parcel_boundary"] is False

    # 3. ~80 m north of northern edge (lat=22.310 + 0.00072 ~= +80.2 m) -> 422 invalid_input
    far_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        headers=_headers(admin_token),
        json={
            "sample_code": "S-80M-01",
            "longitude": 70.805,
            "latitude": 22.31072,
            "sampled_at": "2026-03-10",
            "depth_top_cm": 0,
            "depth_bottom_cm": 15,
            "results": [{"analyte_code": "ph", "measured_value": 7.3}],
        },
    )
    assert far_resp.status_code == 422
    assert far_resp.json()["error"]["code"] == "invalid_input"
    assert far_resp.json()["error"]["details"]["reason"] == "sample_point_outside_parcel"

    # 4. Formula-injection attempt via POST /soil/samples -> 422 invalid_input
    formula_post = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples",
        headers=_headers(admin_token),
        json={
            "sample_code": "=CMD|'/C calc'!A0",
            "longitude": 70.805,
            "latitude": 22.305,
            "sampled_at": "2026-03-10",
            "depth_top_cm": 0,
            "depth_bottom_cm": 15,
            "results": [{"analyte_code": "ph", "measured_value": 7.2}],
        },
    )
    assert formula_post.status_code == 422
    assert formula_post.json()["error"]["details"]["reason"] == "formula_injection"

    # 5. dry_run=True on valid CSV performs zero DB writes; all_or_nothing=True rolls back on 80m row
    valid_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\n"
        "DRY-01,2026-03-11,70.805,22.305,0,15,7.4\n"
    )
    dry_valid_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
        headers=_headers(admin_token),
        json={"csv_text": valid_csv, "dry_run": True, "all_or_nothing": True},
    )
    assert dry_valid_resp.status_code == 200
    assert dry_valid_resp.json()["data"]["valid_count"] == 1
    assert dry_valid_resp.json()["data"]["imported_count"] == 0

    mixed_spatial_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\n"
        "MIX-OK,2026-03-11,70.805,22.305,0,15,7.4\n"
        "MIX-FAR,2026-03-11,70.805,22.31072,0,15,7.4\n"
    )
    mixed_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
        headers=_headers(admin_token),
        json={"csv_text": mixed_spatial_csv, "dry_run": False, "all_or_nothing": True},
    )
    assert mixed_resp.status_code == 200
    assert mixed_resp.json()["data"]["imported_count"] == 0
    assert any(
        e["code"] == "sample_point_outside_parcel" and e["row_number"] == 3
        for e in mixed_resp.json()["data"]["errors"]
    )

    # 6. Soft-archive S-2026-01 -> re-uploading S-2026-01 succeeds cleanly (partial unique index ignores archived)
    archive_resp = client.delete(
        f"/api/v1/soil/samples/{first_id}",
        headers=_headers(admin_token),
    )
    assert archive_resp.status_code == 200
    assert archive_resp.json()["archived"] is True

    reupload_csv = (
        "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\n"
        "S-2026-01,2026-03-15,70.805,22.305,0,15,7.5\n"
    )
    reupload_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/soil/samples/import-csv",
        headers=_headers(admin_token),
        json={"csv_text": reupload_csv, "dry_run": False, "all_or_nothing": True},
    )
    assert reupload_resp.status_code == 200
    assert reupload_resp.json()["data"]["imported_count"] == 1
    assert reupload_resp.json()["data"]["errors"] == []
