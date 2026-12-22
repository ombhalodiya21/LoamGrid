# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.infra import CircuitState, Job, JobStatus, ProviderCircuit
from loamgrid_core.security import create_access_token, hash_password

SAMPLE_POLYGON = {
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

UPDATED_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [-93.630, 41.582],
            [-93.627, 41.582],
            [-93.627, 41.585],
            [-93.630, 41.585],
            [-93.630, 41.582],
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
            password_hash=hash_password("JobsTest2026!"),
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


def test_parcel_create_import_boundary_update_enqueue_and_dedupe_jobs(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="enrichment-owner@example.org", display_name="Owner"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Async Enrichment Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    create_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "Block Alpha", "boundary": SAMPLE_POLYGON},
    )
    assert create_resp.status_code == 201
    parcel = create_resp.json()
    parcel_id = parcel["id"]
    assert len(parcel["enrichment_jobs"]) == 3
    assert {j["job_type"] for j in parcel["enrichment_jobs"]} == {
        "enrichment.weather_sync",
        "enrichment.soil_baseline",
        "enrichment.satellite_discovery",
    }
    assert all(j["deduplicated"] is False for j in parcel["enrichment_jobs"])

    # Verify latest_by_type via GET /parcels/{parcel_id}/jobs
    p_jobs_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/jobs",
        headers=_headers(owner_token),
    )
    assert p_jobs_resp.status_code == 200
    p_jobs = p_jobs_resp.json()
    assert p_jobs["total"] == 3
    assert set(p_jobs["latest_by_type"].keys()) == {
        "enrichment.weather_sync",
        "enrichment.soil_baseline",
        "enrichment.satellite_discovery",
    }

    # Re-triggering refresh while jobs are queued deduplicates without adding rows
    refresh_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/enrichment/refresh",
        headers=_headers(owner_token),
        json={"force_refresh": False},
    )
    assert refresh_resp.status_code == 200
    r_body = refresh_resp.json()
    assert len(r_body["jobs"]) == 3
    assert all(j["deduplicated"] is True for j in r_body["jobs"])
    assert all(item["status"] == "deduplicated" for item in r_body["enrichment_summary"])

    p_jobs_after = client.get(
        f"/api/v1/parcels/{parcel_id}/jobs",
        headers=_headers(owner_token),
    ).json()
    assert p_jobs_after["total"] == 3

    # Boundary update re-enqueues / deduplicates seamlessly
    patch_resp = client.patch(
        f"/api/v1/parcels/{parcel_id}",
        headers=_headers(owner_token),
        json={"boundary": UPDATED_POLYGON},
    )
    assert patch_resp.status_code == 200
    assert len(patch_resp.json()["enrichment_jobs"]) == 3

    # GeoJSON import enqueues enrichment for imported parcel
    import_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels/import",
        headers=_headers(owner_token),
        json={
            "geojson": {
                "type": "Feature",
                "properties": {"name": "Imported Beta"},
                "geometry": SAMPLE_POLYGON,
            }
        },
    )
    assert import_resp.status_code == 200
    imp_body = import_resp.json()
    assert imp_body["imported_count"] == 1
    assert len(imp_body["enrichment_jobs"]) == 3

    # Farm job list filters work
    farm_jobs = client.get(
        f"/api/v1/farms/{farm_id}/jobs?provider=soilgrids",
        headers=_headers(owner_token),
    )
    assert farm_jobs.status_code == 200
    assert farm_jobs.json()["total"] == 2


def test_stac_quota_exhausted_allows_parcel_create_but_blocks_manual_satellite_refresh(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="quota-enrichment@example.org", display_name="Owner"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "STAC Quota Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        quota = db.execute(select(FarmQuota).where(FarmQuota.farm_id == farm_uuid)).scalar_one()
        quota.max_daily_stac_jobs = 1
        db.add(
            Job(
                job_type="enrichment.satellite_discovery",
                provider="planetary_computer",
                farm_id=farm_uuid,
                status=JobStatus.SUCCEEDED,
            )
        )
        db.commit()

    # Creating a parcel MUST succeed (201) even though STAC quota is exhausted
    create_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "Quota Safe Block", "boundary": SAMPLE_POLYGON},
    )
    assert create_resp.status_code == 201
    parcel = create_resp.json()
    summary_by_provider = {s["provider"]: s for s in parcel["enrichment_summary"]}
    assert summary_by_provider["open_meteo"]["status"] == "queued"
    assert summary_by_provider["soilgrids"]["status"] == "queued"
    assert summary_by_provider["planetary_computer"]["status"] == "quota_exceeded"
    assert summary_by_provider["planetary_computer"]["job_id"] is None

    # Explicit manual refresh requesting planetary_computer returns 429 rate_limited
    manual_stac = client.post(
        f"/api/v1/parcels/{parcel['id']}/enrichment/refresh",
        headers=_headers(owner_token),
        json={"providers": ["planetary_computer"], "force_refresh": True},
    )
    assert manual_stac.status_code == 429
    assert manual_stac.json()["error"]["code"] == "rate_limited"


def test_job_bola_isolation_retry_state_machine_and_provider_status(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="owner-bola@example.org", display_name="Owner"
    )
    _, outsider_token = _create_user(
        session_factory, settings, email="outsider-bola@example.org", display_name="Outsider"
    )
    researcher_id, researcher_token = _create_user(
        session_factory, settings, email="researcher-bola@example.org", display_name="Researcher"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "BOLA Jobs Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        db.add(
            FarmMembership(
                farm_id=farm_uuid,
                user_id=researcher_id,
                role=FarmRole.RESEARCHER,
                status=MembershipStatus.ACTIVE,
            )
        )
        system_job = Job(
            job_type="system.noop_health",
            farm_id=None,
            status=JobStatus.FAILED,
            error_code="RuntimeError",
        )
        db.add(system_job)
        db.commit()
        db.refresh(system_job)
        system_job_id = str(system_job.id)

    parcel = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "BOLA Block", "boundary": SAMPLE_POLYGON},
    ).json()
    parcel_id = parcel["id"]
    job_id = parcel["enrichment_jobs"][0]["id"]

    # Outsider cannot read or trigger jobs across farms
    assert client.get(f"/api/v1/jobs/{job_id}", headers=_headers(outsider_token)).status_code == 403
    assert client.post(f"/api/v1/jobs/{job_id}/retry", headers=_headers(outsider_token)).status_code == 403
    assert client.get(f"/api/v1/farms/{farm_id}/jobs", headers=_headers(outsider_token)).status_code == 403
    assert client.get(f"/api/v1/parcels/{parcel_id}/jobs", headers=_headers(outsider_token)).status_code == 403
    assert (
        client.post(
            f"/api/v1/parcels/{parcel_id}/enrichment/refresh",
            headers=_headers(outsider_token),
            json={},
        ).status_code
        == 403
    )

    # System jobs (farm_id IS NULL) are rejected with 403
    assert client.get(f"/api/v1/jobs/{system_job_id}", headers=_headers(owner_token)).status_code == 403
    assert client.post(f"/api/v1/jobs/{system_job_id}/retry", headers=_headers(owner_token)).status_code == 403

    # Retrying a queued job returns 409 duplicate_or_state_conflict
    conflict_retry = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers=_headers(owner_token),
    )
    assert conflict_retry.status_code == 409
    assert conflict_retry.json()["error"]["code"] == "duplicate_or_state_conflict"

    # Mark job dead_letter and verify researcher (who has ANALYSIS_TRIGGER) can retry it cleanly
    with session_factory() as db:
        job_row = db.get(Job, uuid.UUID(job_id))
        assert job_row is not None
        job_row.status = JobStatus.DEAD_LETTER
        job_row.attempts = 3
        job_row.error_code = "provider_unavailable"
        job_row.error_message = "Circuit open"
        db.add(
            ProviderCircuit(
                provider="soilgrids",
                state=CircuitState.OPEN,
                consecutive_failures=4,
                failure_threshold=4,
                last_error_code="http_503",
                last_error_message="Upstream down",
            )
        )
        db.commit()

    retry_ok = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers=_headers(researcher_token),
    )
    assert retry_ok.status_code == 200
    retried = retry_ok.json()
    assert retried["status"] == "queued"
    assert retried["attempts"] == 0
    assert retried["error_code"] is None

    # /providers/status requires auth and exposes sanitized circuit states; /health stays 200
    assert client.get("/api/v1/providers/status").status_code == 401
    prov_resp = client.get("/api/v1/providers/status", headers=_headers(owner_token))
    assert prov_resp.status_code == 200
    prov_body = prov_resp.json()
    assert prov_body["open_count"] == 1
    assert len(prov_body["items"]) == 4

    health_resp = client.get("/api/v1/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "healthy"
    assert health_resp.json()["provider_circuits_open_count"] == 1


def test_enqueue_unique_recovers_via_savepoint_on_concurrent_integrity_error(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    from unittest.mock import patch

    from sqlalchemy.exc import IntegrityError

    from loamgrid_core.adapters.jobs import JobDispatcher

    _client, session_factory, _email, _settings = test_context
    dispatcher = JobDispatcher()
    farm_id = uuid.uuid4()
    parcel_id = uuid.uuid4()
    dedupe_key = f"parcel:{parcel_id}:weather_sync"

    # Insert an active job in session A (committed)
    with session_factory() as db_a:
        existing_job = dispatcher.enqueue(
            db_a,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            dedupe_key=dedupe_key,
            payload={"parcel_id": str(parcel_id)},
        )
        db_a.commit()
        existing_id = existing_job.id

    # Simulate race condition in session B: pre-check returned None, then INSERT hits uq_jobs_active_dedupe_key
    with session_factory() as db_b:
        with patch.object(
            dispatcher,
            "enqueue",
            side_effect=IntegrityError("INSERT INTO jobs ...", {}, Exception("uq_jobs_active_dedupe_key")),
        ):
            recovered_job, deduplicated = dispatcher.enqueue_unique(
                db_b,
                job_type="enrichment.weather_sync",
                dedupe_key=dedupe_key,
                farm_id=farm_id,
                resource_type="parcel",
                resource_id=parcel_id,
                provider="open_meteo",
                payload={"parcel_id": str(parcel_id)},
            )
        assert deduplicated is True
        assert recovered_job.id == existing_id
        # Outer transaction remains usable after savepoint rollback
        db_b.commit()


def test_batch_geojson_import_budgets_stac_quota_slot_by_slot_and_retry_rejects_archived(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="batch-stac@example.org", display_name="Batch Owner"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Batch STAC Quota Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        quota = db.execute(select(FarmQuota).where(FarmQuota.farm_id == farm_uuid)).scalar_one()
        quota.max_daily_stac_jobs = 3
        db.commit()

    features = []
    for idx in range(5):
        lon0 = -93.640 + idx * 0.005
        lon1 = lon0 + 0.002
        features.append(
            {
                "type": "Feature",
                "properties": {"name": f"Batch Parcel {idx + 1}"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [lon0, 41.586],
                            [lon1, 41.586],
                            [lon1, 41.588],
                            [lon0, 41.588],
                            [lon0, 41.586],
                        ]
                    ],
                },
            }
        )

    import_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels/import",
        headers=_headers(owner_token),
        json={"geojson": {"type": "FeatureCollection", "features": features}},
    )
    assert import_resp.status_code == 200
    imp_body = import_resp.json()
    # All 5 valid parcels MUST save cleanly even when only 3 daily STAC slots remain
    assert imp_body["imported_count"] == 5

    stac_items = [
        item for item in imp_body["enrichment_summary"] if item["provider"] == "planetary_computer"
    ]
    assert len(stac_items) == 5
    assert sum(1 for item in stac_items if item["status"] == "queued") == 3
    assert sum(1 for item in stac_items if item["status"] == "quota_exceeded") == 2

    # GET /quotas counts Phase 7 enrichment.satellite_discovery accurately
    quota_status = client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_headers(owner_token)).json()
    assert quota_status["daily_stac_jobs_used"] == 3

    # Retry on archived parcel -> 404; retry on failed STAC job with exhausted quota -> 429
    parcel_id = imp_body["created_parcel_ids"][0]
    p_jobs = client.get(f"/api/v1/parcels/{parcel_id}/jobs", headers=_headers(owner_token)).json()
    stac_job_id = p_jobs["latest_by_type"]["enrichment.satellite_discovery"]["id"]
    with session_factory() as db:
        stac_job = db.get(Job, uuid.UUID(stac_job_id))
        assert stac_job is not None
        stac_job.status = JobStatus.FAILED
        db.commit()

    quota_retry = client.post(f"/api/v1/jobs/{stac_job_id}/retry", headers=_headers(owner_token))
    assert quota_retry.status_code == 429

    # Archive parcel -> retry returns 404
    assert client.delete(f"/api/v1/parcels/{parcel_id}", headers=_headers(owner_token)).status_code == 200
    archived_retry = client.post(f"/api/v1/jobs/{stac_job_id}/retry", headers=_headers(owner_token))
    assert archived_retry.status_code == 404
