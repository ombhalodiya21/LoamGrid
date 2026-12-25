# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import tomllib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.exports import ExportStatus, ResearchExport
from loamgrid_core.models.farms import FarmMembership, FarmRole, MembershipStatus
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

POLYGON_B = {
    "type": "Polygon",
    "coordinates": [
        [
            [70.820, 22.320],
            [70.830, 22.320],
            [70.830, 22.330],
            [70.820, 22.330],
            [70.820, 22.320],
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
            password_hash=hash_password("ExportsApi2026!"),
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


def test_exports_api_role_matrix_bola_validation_download_and_quota(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    admin_id, admin_token = _create_user(
        session_factory, settings, email="exp-admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_token = _create_user(
        session_factory, settings, email="exp-farmer@example.org", display_name="Farmer"
    )
    agro_id, agro_token = _create_user(
        session_factory, settings, email="exp-agro@example.org", display_name="Agronomist"
    )
    researcher_id, researcher_token = _create_user(
        session_factory, settings, email="exp-res@example.org", display_name="Researcher"
    )
    outsider_id, outsider_token = _create_user(
        session_factory, settings, email="exp-out@example.org", display_name="Outsider"
    )

    farm_a_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Export Farm A", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    farm_b_id = client.post(
        "/api/v1/farms",
        headers=_headers(outsider_token),
        json={"name": "Export Farm B", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=uuid.UUID(farm_a_id),
                    user_id=farmer_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=uuid.UUID(farm_a_id),
                    user_id=agro_id,
                    role=FarmRole.AGRONOMIST,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=uuid.UUID(farm_a_id),
                    user_id=researcher_id,
                    role=FarmRole.RESEARCHER,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    parcel_a_id = client.post(
        f"/api/v1/farms/{farm_a_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Plot A1", "boundary": POLYGON_A},
    ).json()["id"]

    parcel_b_id = client.post(
        f"/api/v1/farms/{farm_b_id}/parcels",
        headers=_headers(outsider_token),
        json={"name": "Foreign Plot B1", "boundary": POLYGON_B},
    ).json()["id"]

    # 1. All 4 farm roles (researcher, agronomist, farmer, admin) succeed (202)
    created_by_role: dict[str, str] = {}
    for role_name, token, fmt in (
        ("researcher", researcher_token, "csv"),
        ("agronomist", agro_token, "json"),
        ("farmer", farmer_token, "geojson"),
        ("admin", admin_token, "csv"),
    ):
        resp = client.post(
            "/api/v1/exports",
            headers=_headers(token),
            json={
                "farm_id": farm_a_id,
                "format": fmt,
                "title": f"{role_name} bundle",
                "domains": ["parcels", "soil_estimates", "soil_lab"],
                "parcel_ids": [parcel_a_id],
                "include_simulated_telemetry": False,
            },
        )
        assert resp.status_code == 202, resp.text
        body = resp.json()
        assert body["status"] == "queued"
        assert body["job_id"] is not None
        assert body["filters"]["include_simulated_telemetry"] is False
        created_by_role[role_name] = body["id"]

    # 2. Deduplication returns existing active queued export without creating duplicate
    dup_resp = client.post(
        "/api/v1/exports",
        headers=_headers(researcher_token),
        json={
            "farm_id": farm_a_id,
            "format": "csv",
            "title": "duplicate bundle",
            "domains": ["soil_lab", "parcels", "soil_estimates"],
            "parcel_ids": [parcel_a_id],
            "include_simulated_telemetry": False,
        },
    )
    assert dup_resp.status_code == 202
    assert dup_resp.json()["id"] == created_by_role["researcher"]

    # 3. Non-member BOLA checks -> 403 insufficient_scope
    assert (
        client.post(
            "/api/v1/exports",
            headers=_headers(outsider_token),
            json={"farm_id": farm_a_id, "format": "json"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/farms/{farm_a_id}/exports",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    res_exp_id = created_by_role["researcher"]
    assert (
        client.get(
            f"/api/v1/exports/{res_exp_id}",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/exports/{res_exp_id}/download",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )

    # 4. Foreign parcel_id inside Farm A request rejected (403)
    foreign_parcel_resp = client.post(
        "/api/v1/exports",
        headers=_headers(admin_token),
        json={
            "farm_id": farm_a_id,
            "format": "geojson",
            "parcel_ids": [parcel_b_id],
        },
    )
    assert foreign_parcel_resp.status_code == 403
    assert foreign_parcel_resp.json()["error"]["code"] == "insufficient_scope"

    # 5. Requesting telemetry_simulated without explicit opt-in -> 422
    sim_reject = client.post(
        "/api/v1/exports",
        headers=_headers(researcher_token),
        json={
            "farm_id": farm_a_id,
            "format": "json",
            "domains": ["parcels", "telemetry_simulated"],
            "include_simulated_telemetry": False,
        },
    )
    assert sim_reject.status_code == 422

    # Invalid date ordering -> 422
    bad_dates = client.post(
        "/api/v1/exports",
        headers=_headers(researcher_token),
        json={
            "farm_id": farm_a_id,
            "format": "json",
            "start_date": "2026-12-20",
            "end_date": "2026-12-10",
        },
    )
    assert bad_dates.status_code == 422

    # 6. Download while queued -> 409; mark succeeded -> download returns presigned attachment URL & quota increments
    dl_queued = client.get(
        f"/api/v1/exports/{res_exp_id}/download",
        headers=_headers(researcher_token),
    )
    assert dl_queued.status_code == 409

    now = datetime.now(UTC)
    exp_bytes = 2 * 1024 * 1024  # 2.0 MiB
    with session_factory() as db:
        exp_row = db.get(ResearchExport, uuid.UUID(res_exp_id))
        assert exp_row is not None
        exp_row.status = ExportStatus.SUCCEEDED
        exp_row.object_key = f"exports/{farm_a_id}/{res_exp_id}/loamgrid-research-test.zip"
        exp_row.filename = "loamgrid-research-test.zip"
        exp_row.mime_type = "application/zip"
        exp_row.byte_size = exp_bytes
        exp_row.sha256_checksum = "b" * 64
        exp_row.completed_at = now
        exp_row.expires_at = now + timedelta(days=7)
        db.commit()

    quota_before_del = client.get(
        f"/api/v1/farms/{farm_a_id}/quotas",
        headers=_headers(researcher_token),
    ).json()
    assert quota_before_del["storage_mb_used"] == 2.0

    dl_ok = client.get(
        f"/api/v1/exports/{res_exp_id}/download",
        headers=_headers(researcher_token),
    )
    assert dl_ok.status_code == 200
    dl_body = dl_ok.json()
    assert dl_body["filename"] == "loamgrid-research-test.zip"
    assert dl_body["byte_size"] == exp_bytes
    assert "attachment" in dl_body["download_url"]
    assert "loamgrid-research-test.zip" in dl_body["download_url"]

    # 7. Delete by non-requester farmer -> 403; delete by requester (researcher) -> 200 & quota drops
    del_forbidden = client.delete(
        f"/api/v1/exports/{res_exp_id}",
        headers=_headers(farmer_token),
    )
    assert del_forbidden.status_code == 403

    del_ok = client.delete(
        f"/api/v1/exports/{res_exp_id}",
        headers=_headers(researcher_token),
    )
    assert del_ok.status_code == 200
    assert del_ok.json()["status"] == "deleted"

    quota_after_del = client.get(
        f"/api/v1/farms/{farm_a_id}/quotas",
        headers=_headers(researcher_token),
    ).json()
    assert quota_after_del["storage_mb_used"] == 0.0

    # 8. Instant 410 export_expired even while status is still 'succeeded' before pruner runs
    agro_exp_id = created_by_role["agronomist"]
    with session_factory() as db:
        agro_row = db.get(ResearchExport, uuid.UUID(agro_exp_id))
        assert agro_row is not None
        agro_row.status = ExportStatus.SUCCEEDED
        agro_row.object_key = f"exports/{farm_a_id}/{agro_exp_id}/agro.json"
        agro_row.filename = 'bad";\r\nexport_' + ("x" * 100) + ".json"
        agro_row.mime_type = "application/json"
        agro_row.byte_size = 512
        agro_row.sha256_checksum = "c" * 64
        agro_row.expires_at = now - timedelta(seconds=1)
        db.commit()

    dl_expired_by_time = client.get(
        f"/api/v1/exports/{agro_exp_id}/download",
        headers=_headers(agro_token),
    )
    assert dl_expired_by_time.status_code == 410
    assert dl_expired_by_time.json()["error"]["code"] == "export_expired"

    # Unexpired download with unsafe/long filename sanitizes Content-Disposition cleanly
    with session_factory() as db:
        agro_row = db.get(ResearchExport, uuid.UUID(agro_exp_id))
        assert agro_row is not None
        agro_row.expires_at = now + timedelta(days=3)
        db.commit()

    dl_sanitized = client.get(
        f"/api/v1/exports/{agro_exp_id}/download",
        headers=_headers(agro_token),
    )
    assert dl_sanitized.status_code == 200
    dl_url = dl_sanitized.json()["download_url"]
    assert "filename%3D" in dl_url
    disposed_filename = dl_url.split("filename%3D", 1)[1].split("&", 1)[0]
    assert len(disposed_filename) <= 80
    assert disposed_filename.endswith(".json")
    assert all(c.isalnum() or c in "._-" for c in disposed_filename)

    # Explicit EXPIRED status also returns 410
    with session_factory() as db:
        agro_row = db.get(ResearchExport, uuid.UUID(agro_exp_id))
        assert agro_row is not None
        agro_row.status = ExportStatus.EXPIRED
        agro_row.expires_at = now - timedelta(hours=1)
        db.commit()

    dl_expired = client.get(
        f"/api/v1/exports/{agro_exp_id}/download",
        headers=_headers(agro_token),
    )
    assert dl_expired.status_code == 410
    assert dl_expired.json()["error"]["code"] == "export_expired"

    # 9. Re-export after completion ('succeeded') creates a brand-new ResearchExport ID
    farmer_exp_id = created_by_role["farmer"]
    with session_factory() as db:
        farmer_row = db.get(ResearchExport, uuid.UUID(farmer_exp_id))
        assert farmer_row is not None
        farmer_row.status = ExportStatus.SUCCEEDED
        if farmer_row.job_id is not None:
            from loamgrid_core.models.infra import Job, JobStatus

            job_row = db.get(Job, farmer_row.job_id)
            if job_row is not None:
                job_row.status = JobStatus.SUCCEEDED
        db.commit()

    reexport_resp = client.post(
        "/api/v1/exports",
        headers=_headers(farmer_token),
        json={
            "farm_id": farm_a_id,
            "format": "geojson",
            "title": "farmer bundle refreshed",
            "domains": ["parcels", "soil_estimates", "soil_lab"],
            "parcel_ids": [parcel_a_id],
            "include_simulated_telemetry": False,
        },
    )
    assert reexport_resp.status_code == 202
    assert reexport_resp.json()["id"] != farmer_exp_id

    # 10. Methodology sync includes research-export-v1.0
    meth_resp = client.get("/api/v1/methodology")
    assert meth_resp.status_code == 200
    assert any(
        item["method_version"] == "research-export-v1.0"
        for item in meth_resp.json()["formulas"]
    )

    # 11. Audit events recorded for create, download, and delete
    with session_factory() as db:
        actions = set(
            db.execute(
                select(AuditEvent.action).where(AuditEvent.farm_id == uuid.UUID(farm_a_id))
            )
            .scalars()
            .all()
        )
        assert {
            "research_export.create",
            "research_export.download",
            "research_export.delete",
        }.issubset(actions)


def test_api_and_core_contain_no_heavy_raster_or_dataframe_dependencies() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    forbidden = {
        "pandas",
        "numpy",
        "scipy",
        "rasterio",
        "geopandas",
        "pillow",
        "pyproj",
        "shapely",
        "paho-mqtt",
    }
    for pyproject in (
        repo_root / "packages" / "loamgrid_core" / "pyproject.toml",
        repo_root / "apps" / "api" / "pyproject.toml",
    ):
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        deps = [str(d).lower() for d in data.get("project", {}).get("dependencies", [])]
        for dep in deps:
            pkg_name = dep.split(">=")[0].split("==")[0].split("<")[0].split("[")[0].strip()
            assert pkg_name not in forbidden, f"Forbidden heavy dep {pkg_name} found in {pyproject}"
