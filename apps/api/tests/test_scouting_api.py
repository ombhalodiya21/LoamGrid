# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import tomllib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.models.infra import Job
from loamgrid_core.models.scouting import Attachment, AttachmentStatus, FieldEvent
from loamgrid_core.scouting import (
    sanitize_attachment_filename,
    sniff_image_mime_type,
    validate_gps_accuracy_m,
    validate_observed_at_utc,
    validate_scouting_tags,
)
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

MINIMAL_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
MINIMAL_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
MINIMAL_WEBP_BYTES = b"RIFF\x24\x00\x00\x00WEBPVP8 "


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
            password_hash=hash_password("ScoutingApi2026!"),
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


def test_pure_python_scouting_validation_and_magic_byte_sniffer() -> None:
    assert sniff_image_mime_type(MINIMAL_JPEG_BYTES) == "image/jpeg"
    assert sniff_image_mime_type(MINIMAL_PNG_BYTES) == "image/png"
    assert sniff_image_mime_type(MINIMAL_WEBP_BYTES) == "image/webp"
    assert sniff_image_mime_type(b"<svg xmlns='http://www.w3.org/2000/svg'>") is None
    assert sniff_image_mime_type(b"<html><body>script</body></html>") is None
    assert sniff_image_mime_type(b"%PDF-1.7") is None
    assert sniff_image_mime_type(b"GIF89a") is None

    assert sanitize_attachment_filename("../../etc/passwd") == "passwd"
    assert sanitize_attachment_filename("..\\..\\leaf photo (1).JPG") == "leaf_photo__1_.JPG"
    assert validate_gps_accuracy_m(7.449) == 7.45
    with pytest.raises(ValueError):
        validate_gps_accuracy_m(-1.0)
    with pytest.raises(ValueError):
        validate_gps_accuracy_m(60_000.0)

    now = datetime.now(UTC)
    assert validate_observed_at_utc(now, now=now).tzinfo == UTC
    with pytest.raises(ValueError):
        validate_observed_at_utc(now + timedelta(minutes=20), now=now)

    assert validate_scouting_tags(["Leaf Rust", "leaf_rust", "riser-2"]) == [
        "leaf_rust",
        "riser-2",
    ]
    with pytest.raises(ValueError):
        validate_scouting_tags([f"t{i}" for i in range(11)])


def test_scouting_api_idempotency_conflict_proximity_attachments_quota_and_bola(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    _admin_id, admin_token = _create_user(
        session_factory, settings, email="scout-admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_token = _create_user(
        session_factory, settings, email="scout-farmer@example.org", display_name="Farmer"
    )
    agro_id, agro_token = _create_user(
        session_factory, settings, email="scout-agro@example.org", display_name="Agronomist"
    )
    researcher_id, researcher_token = _create_user(
        session_factory, settings, email="scout-res@example.org", display_name="Researcher"
    )
    _outsider_id, outsider_token = _create_user(
        session_factory, settings, email="scout-out@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Scouting Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=uuid.UUID(farm_id),
                    user_id=farmer_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=uuid.UUID(farm_id),
                    user_id=agro_id,
                    role=FarmRole.AGRONOMIST,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=uuid.UUID(farm_id),
                    user_id=researcher_id,
                    role=FarmRole.RESEARCHER,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    p1_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(farmer_token),
        json={"name": "North Block", "boundary": PARCEL_POLY},
    ).json()["id"]

    p2_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(farmer_token),
        json={
            "name": "East Block",
            "boundary": {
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
            },
        },
    ).json()["id"]

    # 1. Proximity validation: inside (True), ~35m outside (False, 201), ~90m outside (422)
    client_ev_id = str(uuid.uuid4())
    observed_iso = datetime.now(UTC).isoformat()

    res_create_1 = client.post(
        f"/api/v1/parcels/{p1_id}/field-events",
        headers=_headers(agro_token),
        json={
            "client_event_id": client_ev_id,
            "category": "pest_disease",
            "severity": "moderate",
            "title": "Rust spots near south lateral",
            "notes": "Lower leaves show orange pustules.",
            "tags": ["rust", "south_block"],
            "longitude": 70.805,
            "latitude": 22.305,
            "gps_accuracy_m": 6.5,
            "location_source": "gps_live",
            "observed_at": observed_iso,
        },
    )
    assert res_create_1.status_code == 201
    body_1 = res_create_1.json()
    assert body_1["data"]["idempotent_replay"] is False
    assert body_1["data"]["event"]["version"] == 1
    assert body_1["data"]["event"]["within_parcel_boundary"] is True
    assert body_1["provenance"]["data_kind"] == "observed"
    assert body_1["provenance"]["epistemic_badge"] == "MEASURED"
    event_id = body_1["data"]["event"]["id"]

    # 2. UUID Idempotency Replay -> HTTP 200 with idempotent_replay=True and strictly 1 row
    res_replay = client.post(
        f"/api/v1/parcels/{p1_id}/field-events",
        headers=_headers(agro_token),
        json={
            "client_event_id": client_ev_id,
            "category": "pest_disease",
            "severity": "moderate",
            "title": "Rust spots near south lateral",
            "longitude": 70.805,
            "latitude": 22.305,
            "gps_accuracy_m": 6.5,
            "location_source": "gps_live",
            "observed_at": observed_iso,
        },
    )
    assert res_replay.status_code == 200
    assert res_replay.json()["data"]["idempotent_replay"] is True
    assert res_replay.json()["data"]["event"]["id"] == event_id

    with session_factory() as db:
        rows = db.execute(
            select(FieldEvent).where(FieldEvent.client_event_id == uuid.UUID(client_ev_id))
        ).scalars().all()
        assert len(rows) == 1

    # Reusing same client_event_id on a different parcel -> 409
    res_cross_parcel = client.post(
        f"/api/v1/parcels/{p2_id}/field-events",
        headers=_headers(agro_token),
        json={
            "client_event_id": client_ev_id,
            "category": "scouting",
            "severity": "info",
            "title": "Wrong parcel",
            "longitude": 70.825,
            "latitude": 22.325,
            "location_source": "map_pin",
            "observed_at": observed_iso,
        },
    )
    assert res_cross_parcel.status_code == 409

    # ~35 m outside south edge (22.300 - 0.000315 deg ~ 35 m) -> 201 with within_parcel_boundary=False
    res_buffer = client.post(
        f"/api/v1/parcels/{p1_id}/field-events",
        headers=_headers(farmer_token),
        json={
            "client_event_id": str(uuid.uuid4()),
            "category": "water_irrigation",
            "severity": "low",
            "title": "Headland valve check",
            "longitude": 70.805,
            "latitude": 22.29968,
            "gps_accuracy_m": 12.0,
            "location_source": "gps_live",
            "observed_at": observed_iso,
        },
    )
    assert res_buffer.status_code == 201
    assert res_buffer.json()["data"]["event"]["within_parcel_boundary"] is False

    # ~90 m outside south edge (22.300 - 0.00081 deg ~ 90 m) -> 422 event_point_outside_parcel
    res_far = client.post(
        f"/api/v1/parcels/{p1_id}/field-events",
        headers=_headers(farmer_token),
        json={
            "client_event_id": str(uuid.uuid4()),
            "category": "scouting",
            "severity": "info",
            "title": "Too far away",
            "longitude": 70.805,
            "latitude": 22.29919,
            "location_source": "gps_live",
            "observed_at": observed_iso,
        },
    )
    assert res_far.status_code == 422
    assert res_far.json()["error"]["details"]["reason"] == "event_point_outside_parcel"

    # 3. Optimistic Concurrency Control (409 sync_conflict)
    res_patch_ok = client.patch(
        f"/api/v1/field-events/{event_id}",
        headers=_headers(agro_token),
        json={"expected_version": 1, "severity": "high", "title": "Confirmed rust outbreak"},
    )
    assert res_patch_ok.status_code == 200
    assert res_patch_ok.json()["data"]["version"] == 2

    res_patch_stale = client.patch(
        f"/api/v1/field-events/{event_id}",
        headers=_headers(farmer_token),
        json={"expected_version": 1, "title": "Stale tablet overwrite"},
    )
    assert res_patch_stale.status_code == 409
    err_body = res_patch_stale.json()["error"]
    assert err_body["code"] == "sync_conflict"
    assert err_body["details"]["code"] == "sync_conflict"
    assert err_body["details"]["server_version"] == 2
    assert err_body["details"]["server_record"]["title"] == "Confirmed rust outbreak"

    # 4. Attachment Validation, Magic-Byte Spoofing, Download Gate & Quota
    res_bad_mime = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(agro_token),
        json={
            "original_filename": "evil.svg",
            "declared_mime_type": "image/svg+xml",
            "declared_byte_size": 512,
        },
    )
    assert res_bad_mime.status_code == 422

    res_too_big = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(agro_token),
        json={
            "original_filename": "huge.jpg",
            "declared_mime_type": "image/jpeg",
            "declared_byte_size": 20_000_000,
        },
    )
    assert res_too_big.status_code == 422

    # Spoofed SVG disguised as image/jpeg -> rejected on finalize & staging deleted
    presign_spoof = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(agro_token),
        json={
            "original_filename": "fake.jpg",
            "declared_mime_type": "image/jpeg",
            "declared_byte_size": 120,
        },
    )
    assert presign_spoof.status_code == 200
    spoof_att_id = presign_spoof.json()["attachment_id"]
    assert "x-amz-acl" not in presign_spoof.json()["upload_url"].lower()

    storage = client.app.state.storage_adapter  # type: ignore[attr-defined]
    with session_factory() as db:
        spoof_row = db.get(Attachment, uuid.UUID(spoof_att_id))
        assert spoof_row is not None and spoof_row.staging_object_key is not None
        spoof_key = spoof_row.staging_object_key
    storage.put_bytes(spoof_key, b"<svg><script>alert(1)</script></svg>", "image/jpeg")

    res_fin_spoof = client.post(
        f"/api/v1/attachments/{spoof_att_id}/finalize",
        headers=_headers(agro_token),
    )
    assert res_fin_spoof.status_code == 422
    assert res_fin_spoof.json()["error"]["details"]["reason"] == "invalid_image_magic_bytes"
    assert storage.head_object(spoof_key) is None

    # Valid JPEG attachment -> presign -> put -> finalize -> 409 download while processing_exif -> 200 once ready
    presign_ok = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(agro_token),
        json={
            "original_filename": "leaf.jpg",
            "declared_mime_type": "image/jpeg",
            "declared_byte_size": len(MINIMAL_JPEG_BYTES),
            "client_attachment_id": str(uuid.uuid4()),
        },
    )
    assert presign_ok.status_code == 200
    ok_att_id = presign_ok.json()["attachment_id"]

    with session_factory() as db:
        ok_row = db.get(Attachment, uuid.UUID(ok_att_id))
        assert ok_row is not None and ok_row.staging_object_key is not None
        ok_staging_key = ok_row.staging_object_key
    storage.put_bytes(ok_staging_key, MINIMAL_JPEG_BYTES, "image/jpeg")

    res_fin_ok = client.post(
        f"/api/v1/attachments/{ok_att_id}/finalize",
        headers=_headers(agro_token),
    )
    assert res_fin_ok.status_code == 200
    assert res_fin_ok.json()["status"] == "processing_exif"
    assert res_fin_ok.json()["verified_mime_type"] == "image/jpeg"

    with session_factory() as db:
        enqueued_job = db.execute(
            select(Job).where(
                Job.job_type == "attachment.sanitize_exif",
                Job.resource_id == uuid.UUID(ok_att_id),
            )
        ).scalar_one_or_none()
        assert enqueued_job is not None

    # Blocked download while EXIF is not stripped yet
    res_dl_blocked = client.get(
        f"/api/v1/attachments/{ok_att_id}/download",
        headers=_headers(researcher_token),
    )
    assert res_dl_blocked.status_code == 409
    assert res_dl_blocked.json()["error"]["details"]["reason"] == "attachment_not_ready"

    # Simulate worker finishing EXIF sanitization (~2 MB clean image for observable quota delta)
    clean_key = f"attachments/{farm_id}/{p1_id}/{ok_att_id}/clean.jpg"
    thumb_key = f"attachments/{farm_id}/{p1_id}/{ok_att_id}/thumb.webp"
    storage.put_bytes(clean_key, MINIMAL_JPEG_BYTES, "image/jpeg")
    storage.put_bytes(thumb_key, MINIMAL_WEBP_BYTES, "image/webp")
    with session_factory() as db:
        row = db.get(Attachment, uuid.UUID(ok_att_id))
        assert row is not None
        row.status = AttachmentStatus.READY
        row.exif_stripped = True
        row.exif_stripped_at = datetime.now(UTC)
        row.object_key = clean_key
        row.thumbnail_object_key = thumb_key
        row.byte_size = 2 * 1024 * 1024
        row.staging_object_key = None
        db.commit()

    # Live Storage Quota reflects ready attachment
    quota_res = client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_headers(admin_token))
    assert quota_res.status_code == 200
    assert quota_res.json()["storage_mb_used"] == pytest.approx(2.0, abs=0.01)

    # 5. BOLA Role Matrix: researcher reads & downloads (200) but gets 403 on all writes
    assert (
        client.get(
            f"/api/v1/parcels/{p1_id}/field-events",
            headers=_headers(researcher_token),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/field-events/{event_id}",
            headers=_headers(researcher_token),
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/attachments/{ok_att_id}/download",
            headers=_headers(researcher_token),
        ).status_code
        == 200
    )
    for method, path, body in [
        (
            "POST",
            f"/api/v1/parcels/{p1_id}/field-events",
            {
                "client_event_id": str(uuid.uuid4()),
                "category": "scouting",
                "severity": "info",
                "title": "Blocked",
                "longitude": 70.805,
                "latitude": 22.305,
                "location_source": "map_pin",
                "observed_at": observed_iso,
            },
        ),
        ("PATCH", f"/api/v1/field-events/{event_id}", {"expected_version": 2, "title": "No"}),
        ("DELETE", f"/api/v1/field-events/{event_id}", None),
        (
            "POST",
            f"/api/v1/field-events/{event_id}/attachments/presign",
            {
                "original_filename": "x.jpg",
                "declared_mime_type": "image/jpeg",
                "declared_byte_size": 100,
            },
        ),
        ("POST", f"/api/v1/attachments/{ok_att_id}/finalize", None),
        ("DELETE", f"/api/v1/attachments/{ok_att_id}", None),
    ]:
        resp = client.request(method, path, headers=_headers(researcher_token), json=body)
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "insufficient_scope"

    # Non-member receives 403 everywhere
    assert (
        client.get(
            f"/api/v1/parcels/{p1_id}/field-events",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/attachments/{ok_att_id}/download",
            headers=_headers(outsider_token),
        ).status_code
        == 403
    )

    # Delete attachment frees quota immediately
    del_att_res = client.delete(
        f"/api/v1/attachments/{ok_att_id}",
        headers=_headers(farmer_token),
    )
    assert del_att_res.status_code == 200
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/quotas",
            headers=_headers(admin_token),
        ).json()["storage_mb_used"]
        == 0.0
    )

    # Methodology endpoint includes field-scouting-v1.0
    meth_res = client.get("/api/v1/methodology")
    assert meth_res.status_code == 200
    assert any(
        f["method_version"] == "field-scouting-v1.0"
        for f in meth_res.json()["formulas"]
    )


def test_presign_client_attachment_id_idempotency_and_finalize_actual_size_quota(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    from loamgrid_core.models.farms import FarmQuota

    client, session_factory, _email, settings = test_context
    _user_id, token = _create_user(
        session_factory,
        settings,
        email="scout-quota@example.org",
        display_name="Quota Scout",
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(token),
        json={"name": "Tight Quota Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    # Lower max_storage_mb to 1 MB so we can verify actual-size /finalize enforcement
    with session_factory() as db:
        quota = db.execute(
            select(FarmQuota).where(FarmQuota.farm_id == uuid.UUID(farm_id))
        ).scalar_one()
        quota.max_storage_mb = 1
        db.commit()

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(token),
        json={"name": "Quota Block", "boundary": PARCEL_POLY},
    ).json()["id"]

    event_id = client.post(
        f"/api/v1/parcels/{parcel_id}/field-events",
        headers=_headers(token),
        json={
            "client_event_id": str(uuid.uuid4()),
            "category": "scouting",
            "severity": "info",
            "title": "Quota verification event",
            "longitude": 70.805,
            "latitude": 22.305,
            "location_source": "map_pin",
            "observed_at": datetime.now(UTC).isoformat(),
        },
    ).json()["data"]["event"]["id"]

    # 1. client_attachment_id idempotent replay returns same attachment_id
    client_att_id = str(uuid.uuid4())
    p1 = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(token),
        json={
            "original_filename": "retry_photo.jpg",
            "declared_mime_type": "image/jpeg",
            "declared_byte_size": 128,
            "client_attachment_id": client_att_id,
        },
    )
    assert p1.status_code == 200
    assert p1.json()["idempotent_replay"] is False
    att_id = p1.json()["attachment_id"]
    assert "x-amz-acl" not in p1.json()["upload_url"].lower()

    p2 = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(token),
        json={
            "original_filename": "retry_photo.jpg",
            "declared_mime_type": "image/jpeg",
            "declared_byte_size": 128,
            "client_attachment_id": client_att_id,
        },
    )
    assert p2.status_code == 200
    assert p2.json()["idempotent_replay"] is True
    assert p2.json()["attachment_id"] == att_id

    # 2. Declare tiny size (128 bytes) at presign, then upload 1.5 MB (> 1 MB farm quota)
    storage = client.app.state.storage_adapter  # type: ignore[attr-defined]
    with session_factory() as db:
        att_row = db.get(Attachment, uuid.UUID(att_id))
        assert att_row is not None and att_row.staging_object_key is not None
        staging_key = att_row.staging_object_key

    oversized_jpeg = MINIMAL_JPEG_BYTES + (b"\x00" * (1_500_000))
    storage.put_bytes(staging_key, oversized_jpeg, "image/jpeg")

    fin_res = client.post(
        f"/api/v1/attachments/{att_id}/finalize",
        headers=_headers(token),
    )
    assert fin_res.status_code == 422
    assert fin_res.json()["error"]["code"] == "quota_exceeded"
    assert storage.head_object(staging_key) is None

    with session_factory() as db:
        rejected_row = db.get(Attachment, uuid.UUID(att_id))
        assert rejected_row is not None
        assert rejected_row.status == AttachmentStatus.REJECTED
        assert rejected_row.rejection_reason == "storage_quota_exceeded"
        assert rejected_row.staging_object_key is None

    # Reusing a finalized/rejected client_attachment_id -> 409 conflict
    p3 = client.post(
        f"/api/v1/field-events/{event_id}/attachments/presign",
        headers=_headers(token),
        json={
            "original_filename": "retry_photo.jpg",
            "declared_mime_type": "image/jpeg",
            "declared_byte_size": 128,
            "client_attachment_id": client_att_id,
        },
    )
    assert p3.status_code == 409


def test_core_and_api_remain_free_of_heavy_raster_and_pillow_deps() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    banned = {"pillow", "rasterio", "numpy", "pyproj", "pandas", "geopandas", "shapely"}
    for rel in (
        "packages/loamgrid_core/pyproject.toml",
        "apps/api/pyproject.toml",
    ):
        data = tomllib.loads((repo_root / rel).read_text(encoding="utf-8"))
        deps = [str(d).lower() for d in data.get("project", {}).get("dependencies", [])]
        for pkg in banned:
            assert not any(d.startswith(pkg) for d in deps), f"{rel} must not depend on {pkg}"
