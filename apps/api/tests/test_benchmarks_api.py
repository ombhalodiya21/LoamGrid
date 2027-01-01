# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.deps import get_app_settings
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.benchmarks import BenchmarkOptIn, CooperativeBenchmark
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.operations import CostCategory, CostEntry, HarvestRecord
from loamgrid_core.models.parcels import Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.research import CalibrationSource, ParcelCalibration
from loamgrid_core.security import create_access_token, hash_password
from loamgrid_worker.runner import JobRunner, WorkerContext


def _create_user(
    sf: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
    display_name: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with sf() as db:
        u = User(
            email=email.lower(),
            password_hash=hash_password("BenchPass2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        tok, _ = create_access_token(user_id=u.id, email=u.email, settings=settings, now=now)
        return u.id, tok


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_farm_harvest_cost(
    sf: sessionmaker[Session],
    *,
    owner_id: uuid.UUID,
    name: str,
    country_code: str = "IN",
    yield_t_ha: Decimal,
    cost_amount: Decimal,
    currency_code: str = "INR",
    revenue_amount: Decimal | None = None,
) -> uuid.UUID:
    with sf() as db:
        farm = Farm(
            id=uuid.uuid4(),
            name=name,
            country_code=country_code,
            timezone="Asia/Kolkata",
            owner_user_id=owner_id,
        )
        db.add(farm)
        db.flush()
        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=owner_id,
                role=FarmRole.ADMIN,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.add(
            FarmQuota(
                farm_id=farm.id,
                max_parcels=25,
                max_parcel_area_ha=500.0,
                max_total_area_ha=2000.0,
                max_daily_stac_jobs=20,
                max_storage_mb=250,
            )
        )
        parcel = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code="P-01",
            name="Main Block",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=10.0,
            perimeter_m=1200.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()
        season = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            status=SeasonStatus.HARVESTED,
        )
        db.add(season)
        db.flush()
        gross_kg = yield_t_ha * Decimal("10.0") * Decimal("1000")
        db.add(
            HarvestRecord(
                id=uuid.uuid4(),
                farm_id=farm.id,
                parcel_id=parcel.id,
                season_id=season.id,
                harvested_at=date(2026, 4, 20),
                crop_name="Winter Wheat",
                harvested_area_ha=Decimal("10.0"),
                gross_quantity_kg=gross_kg,
                yield_t_ha=yield_t_ha,
                gross_revenue=revenue_amount,
                currency_code=currency_code if revenue_amount is not None else None,
            )
        )
        db.add(
            CostEntry(
                id=uuid.uuid4(),
                farm_id=farm.id,
                parcel_id=parcel.id,
                season_id=season.id,
                category=CostCategory.SEED,
                description="Wheat seed",
                incurred_on=date(2026, 1, 15),
                amount=cost_amount,
                currency_code=currency_code,
            )
        )
        db.commit()
        return farm.id


def _assert_no_leakage_keys(obj: Any) -> None:
    forbidden = {"min", "max", "farm_ids", "farm_names", "cohort_farm_count", "cohort_parcel_count"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k not in forbidden, f"Forbidden privacy key leaked in API response: {k}"
            _assert_no_leakage_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_leakage_keys(item)


def test_instant_revocation_reciprocity_currency_isolation_and_zero_leakage(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context

    farm_tokens: list[tuple[uuid.UUID, str]] = []
    yields = [
        Decimal("3.0"),
        Decimal("4.0"),
        Decimal("5.0"),
        Decimal("6.0"),
        Decimal("7.0"),
        Decimal("8.0"),
    ]
    for i in range(6):
        uid, tok = _create_user(
            sf, settings, email=f"bench-f{i+1}@example.org", display_name=f"Admin {i+1}"
        )
        fid = _seed_farm_harvest_cost(
            sf,
            owner_id=uid,
            name=f"Coop Farm {i+1}",
            yield_t_ha=yields[i],
            cost_amount=Decimal(str((i + 1) * 1000)),
            currency_code="INR",
            revenue_amount=Decimal(str((i + 1) * 3000)),
        )
        farm_tokens.append((fid, tok))

    # Opt in Farms 1..6 synchronously via PUT /benchmark-opt-in
    # Farm 1 opts in WITHOUT share_economics to verify economics gating
    for idx, (fid, tok) in enumerate(farm_tokens):
        res = client.put(
            f"/api/v1/farms/{fid}/benchmark-opt-in",
            headers=_auth(tok),
            json={
                "is_opted_in": True,
                "region_code": "IN-GJ",
                "share_yield": True,
                "share_water_efficiency": True,
                "share_nutrients": True,
                "share_economics": idx != 0,
            },
        )
        assert res.status_code == 200
        assert res.json()["is_opted_in"] is True
        assert res.json()["recomputed_synchronously"] is True

    # Farm 1 (share_economics=False) sees yield quartiles (6 farms: [3,4,5,6,7,8] -> p25=4.25, p50=5.5, p75=6.75),
    # while monetary metrics return economics_opt_in_required!
    f1_id, f1_tok = farm_tokens[0]
    cmp1 = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026, "scope": "regional"},
    )
    assert cmp1.status_code == 200
    payload1 = cmp1.json()
    _assert_no_leakage_keys(payload1)

    metrics1 = {m["metric_code"]: m for m in payload1["data"]["metrics"]}
    y1 = metrics1["yield_t_ha"]
    assert y1["status"] == "ready"
    assert y1["p25"] == "4.2500"
    assert y1["p50"] == "5.5000"
    assert y1["p75"] == "6.7500"
    assert y1["cohort_size_band"] == "5-9 farms"
    assert y1["farm_quartile_band"] == "below_p25"

    assert metrics1["cost_per_ha"]["status"] == "economics_opt_in_required"
    assert metrics1["cost_per_ha"]["p50"] is None

    # 6 -> 5 Instant Revocation: Farm 6 revokes -> quartiles recalculate for [3,4,5,6,7] (p25=4, p50=5, p75=6)
    f6_id, f6_tok = farm_tokens[5]
    rev6 = client.post(
        f"/api/v1/farms/{f6_id}/benchmark-opt-in/revoke",
        headers=_auth(f6_tok),
    )
    assert rev6.status_code == 200
    assert rev6.json()["is_opted_in"] is False

    # Reciprocal gate: Farm 6 cannot view peer quartiles after revocation!
    cmp6 = client.get(
        f"/api/v1/farms/{f6_id}/benchmarks/compare",
        headers=_auth(f6_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026},
    )
    assert cmp6.status_code == 200
    assert cmp6.json()["data"]["status"] == "opt_in_required"
    assert cmp6.json()["data"]["metrics"] == []

    # Farm 1 immediately sees updated 5-farm quartiles (ZERO worker run needed!)
    cmp1_after_f6 = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026},
    ).json()
    y1_after = {m["metric_code"]: m for m in cmp1_after_f6["data"]["metrics"]}["yield_t_ha"]
    assert y1_after["p25"] == "4.0000"
    assert y1_after["p50"] == "5.0000"
    assert y1_after["p75"] == "6.0000"

    # 5 -> 4 Instant Revocation: Farm 5 revokes -> cohort drops to 4 -> IMMEDIATELY DELETED!
    f5_id, f5_tok = farm_tokens[4]
    rev5 = client.post(
        f"/api/v1/farms/{f5_id}/benchmark-opt-in/revoke",
        headers=_auth(f5_tok),
    )
    assert rev5.status_code == 200
    assert rev5.json()["cohorts_pruned_under_k5"] >= 1

    with sf() as db:
        remaining = db.execute(select(CooperativeBenchmark)).scalars().all()
        assert remaining == []

    cmp1_after_f5 = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026},
    ).json()
    y1_suppressed = {m["metric_code"]: m for m in cmp1_after_f5["data"]["metrics"]}["yield_t_ha"]
    assert y1_suppressed["status"] == "insufficient_inputs"
    assert y1_suppressed["reason"] == "cohort_too_small"
    assert y1_suppressed["epistemic_badge"] == "INSUFFICIENT_INPUTS"
    assert y1_suppressed["p25"] is None
    assert y1_suppressed["p50"] is None
    assert y1_suppressed["p75"] is None


def test_benchmarks_4_role_bola_matrix_and_methodology_sync(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context

    admin_id, admin_tok = _create_user(
        sf, settings, email="bola-admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_tok = _create_user(
        sf, settings, email="bola-farmer@example.org", display_name="Farmer"
    )
    agro_id, agro_tok = _create_user(
        sf, settings, email="bola-agro@example.org", display_name="Agro"
    )
    res_id, res_tok = _create_user(
        sf, settings, email="bola-res@example.org", display_name="Researcher"
    )
    _outsider_id, outsider_tok = _create_user(
        sf, settings, email="bola-out@example.org", display_name="Outsider"
    )

    farm_id = _seed_farm_harvest_cost(
        sf,
        owner_id=admin_id,
        name="BOLA Coop Farm",
        yield_t_ha=Decimal("4.5"),
        cost_amount=Decimal("2500"),
    )

    with sf() as db:
        for uid, role in (
            (farmer_id, FarmRole.FARMER),
            (agro_id, FarmRole.AGRONOMIST),
            (res_id, FarmRole.RESEARCHER),
        ):
            db.add(
                FarmMembership(
                    farm_id=farm_id,
                    user_id=uid,
                    role=role,
                    status=MembershipStatus.ACTIVE,
                )
            )
        db.commit()

    # All 4 farm roles can read opt-in, cohorts, and compare; outsider gets 403
    for tok in (admin_tok, farmer_tok, agro_tok, res_tok):
        assert client.get(f"/api/v1/farms/{farm_id}/benchmark-opt-in", headers=_auth(tok)).status_code == 200
        assert client.get(f"/api/v1/farms/{farm_id}/benchmarks/cohorts", headers=_auth(tok)).status_code == 200
        assert (
            client.get(
                f"/api/v1/farms/{farm_id}/benchmarks/compare",
                headers=_auth(tok),
                params={"crop_slug": "winter_wheat", "season_year": 2026},
            ).status_code
            == 200
        )

    assert client.get(f"/api/v1/farms/{farm_id}/benchmark-opt-in", headers=_auth(outsider_tok)).status_code == 403
    assert client.get(f"/api/v1/farms/{farm_id}/benchmarks/cohorts", headers=_auth(outsider_tok)).status_code == 403
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/benchmarks/compare",
            headers=_auth(outsider_tok),
            params={"crop_slug": "winter_wheat", "season_year": 2026},
        ).status_code
        == 403
    )

    # Non-admin roles (farmer, agronomist, researcher) + outsider receive 403 on ALL consent/refresh writes
    for tok in (farmer_tok, agro_tok, res_tok, outsider_tok):
        put_res = client.put(
            f"/api/v1/farms/{farm_id}/benchmark-opt-in",
            headers=_auth(tok),
            json={"is_opted_in": True, "region_code": "IN-GJ"},
        )
        assert put_res.status_code == 403
        assert put_res.json()["error"]["code"] == "insufficient_scope"

        rev_res = client.post(
            f"/api/v1/farms/{farm_id}/benchmark-opt-in/revoke",
            headers=_auth(tok),
        )
        assert rev_res.status_code == 403
        assert rev_res.json()["error"]["code"] == "insufficient_scope"

        ref_res = client.post(
            f"/api/v1/farms/{farm_id}/benchmarks/refresh",
            headers=_auth(tok),
        )
        assert ref_res.status_code == 403
        assert ref_res.json()["error"]["code"] == "insufficient_scope"

    # Admin succeeds on opt-in, refresh, and revoke
    assert (
        client.put(
            f"/api/v1/farms/{farm_id}/benchmark-opt-in",
            headers=_auth(admin_tok),
            json={"is_opted_in": True, "region_code": "IN-GJ"},
        ).status_code
        == 200
    )
    ref_ok = client.post(
        f"/api/v1/farms/{farm_id}/benchmarks/refresh",
        headers=_auth(admin_tok),
    )
    assert ref_ok.status_code == 200
    assert ref_ok.json()["job_type"] == "benchmarks.recompute_cohorts"
    assert (
        client.post(
            f"/api/v1/farms/{farm_id}/benchmark-opt-in/revoke",
            headers=_auth(admin_tok),
        ).status_code
        == 200
    )

    # Methodology endpoint exposes cooperative-benchmark-v1.0
    meth = client.get("/api/v1/methodology").json()
    versions = {f["id"]: f["method_version"] for f in meth["formulas"]}
    assert versions["cooperative_benchmarks"] == "cooperative-benchmark-v1.0"


def test_farm_archival_wipes_cohort_immediately_and_coarsens_calibrated_share(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context

    farms: list[tuple[uuid.UUID, str]] = []
    for i in range(6):
        uid, tok = _create_user(
            sf, settings, email=f"arch-f{i+1}@example.org", display_name=f"Arch Admin {i+1}"
        )
        fid = _seed_farm_harvest_cost(
            sf,
            owner_id=uid,
            name=f"Arch Farm {i+1}",
            yield_t_ha=Decimal(str(3.0 + i)),
            cost_amount=Decimal(str((i + 1) * 1000)),
            currency_code="INR",
            revenue_amount=Decimal(str((i + 1) * 2000)),
        )
        if i == 0:
            # Make 1 of 6 farms calibrated (1/6 = 0.1667 -> MUST coarsen to 0.2!)
            with sf() as db:
                parcel = db.execute(select(Parcel).where(Parcel.farm_id == fid)).scalar_one()
                season = db.execute(select(Season).where(Season.farm_id == fid)).scalar_one()
                db.add(
                    ParcelCalibration(
                        id=uuid.uuid4(),
                        farm_id=fid,
                        parcel_id=parcel.id,
                        season_id=season.id,
                        calibration_source=CalibrationSource.LAB_CALIBRATED,
                        taw_mm=145.0,
                        rationale="Lab AWC",
                        is_active=True,
                    )
                )
                db.commit()
        farms.append((fid, tok))

    for fid, tok in farms:
        res = client.put(
            f"/api/v1/farms/{fid}/benchmark-opt-in",
            headers=_auth(tok),
            json={"is_opted_in": True, "region_code": "IN-GJ", "share_economics": True},
        )
        assert res.status_code == 200

    f1_id, f1_tok = farms[0]
    cmp_6 = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026, "scope": "regional"},
    )
    assert cmp_6.status_code == 200
    _assert_no_leakage_keys(cmp_6.json())
    y6 = {m["metric_code"]: m for m in cmp_6.json()["data"]["metrics"]}["yield_t_ha"]
    assert y6["status"] == "ready"
    assert y6["calibrated_farm_fraction"] == 0.2

    # Revoke Farm 6 so cohort is at exactly k = 5
    f6_id, f6_tok = farms[5]
    assert client.post(f"/api/v1/farms/{f6_id}/benchmark-opt-in/revoke", headers=_auth(f6_tok)).status_code == 200

    # Archive Farm 5 via DELETE /api/v1/farms/{farm5_id} -> MUST synchronously wipe cohort!
    f5_id, f5_tok = farms[4]
    del_res = client.delete(f"/api/v1/farms/{f5_id}", headers=_auth(f5_tok))
    assert del_res.status_code == 200

    with sf() as db:
        opt5 = db.execute(select(BenchmarkOptIn).where(BenchmarkOptIn.farm_id == f5_id)).scalar_one()
        assert opt5.is_opted_in is False
        assert opt5.share_economics is False
        assert opt5.revoked_at is not None
        audit_row = db.execute(
            select(AuditEvent).where(
                AuditEvent.farm_id == f5_id,
                AuditEvent.action == "benchmark_opt_in.revoke_on_farm_archive",
            )
        ).scalar_one_or_none()
        assert audit_row is not None

    cmp_after_archive = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026, "scope": "regional"},
    )
    assert cmp_after_archive.status_code == 200
    y_after = {m["metric_code"]: m for m in cmp_after_archive.json()["data"]["metrics"]}["yield_t_ha"]
    assert y_after["status"] == "insufficient_inputs"
    assert y_after["reason"] == "cohort_too_small"


def test_granular_downgrade_cooldown_429_interleaved_worker_and_opted_out_cohorts(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context

    farms: list[tuple[uuid.UUID, str]] = []
    for i in range(5):
        uid, tok = _create_user(
            sf, settings, email=f"gran-f{i+1}@example.org", display_name=f"Gran Admin {i+1}"
        )
        fid = _seed_farm_harvest_cost(
            sf,
            owner_id=uid,
            name=f"Gran Farm {i+1}",
            yield_t_ha=Decimal(str(4.0 + i)),
            cost_amount=Decimal(str((i + 1) * 1000)),
            currency_code="INR",
            revenue_amount=Decimal(str((i + 1) * 2000)),
        )
        farms.append((fid, tok))

    # Opt in 5 farms
    for fid, tok in farms:
        assert (
            client.put(
                f"/api/v1/farms/{fid}/benchmark-opt-in",
                headers=_auth(tok),
                json={"is_opted_in": True, "region_code": "IN-GJ", "share_economics": True},
            ).status_code
            == 200
        )

    f1_id, f1_tok = farms[0]
    f5_id, f5_tok = farms[4]

    # Opted-out observer farm with "Cotton" MUST see peer_cohorts == [] and NO "winter_wheat" in /cohorts!
    out_uid, out_tok = _create_user(
        sf, settings, email="observer@example.org", display_name="Observer"
    )
    out_fid = _seed_farm_harvest_cost(
        sf,
        owner_id=out_uid,
        name="Observer Cotton Farm",
        yield_t_ha=Decimal("3.2"),
        cost_amount=Decimal("1500"),
    )
    with sf() as db:
        out_season = db.execute(select(Season).where(Season.farm_id == out_fid)).scalar_one()
        out_season.crop_name = "Cotton"
        db.commit()

    cohorts_out = client.get(f"/api/v1/farms/{out_fid}/benchmarks/cohorts", headers=_auth(out_tok))
    assert cohorts_out.status_code == 200
    cohorts_json = cohorts_out.json()
    _assert_no_leakage_keys(cohorts_json)
    assert cohorts_json["is_opted_in"] is False
    assert cohorts_json["peer_cohorts"] == []
    assert [it["crop_slug"] for it in cohorts_json["items"]] == ["cotton"]
    assert cohorts_json["items"][0]["regional_cohort_available"] is False
    assert cohorts_json["items"][0]["national_cohort_available"] is False

    # Farm 5 flips share_economics True -> False: cost_per_ha (INR) drops while yield_t_ha stays ready!
    assert (
        client.put(
            f"/api/v1/farms/{f5_id}/benchmark-opt-in",
            headers=_auth(f5_tok),
            json={
                "is_opted_in": True,
                "region_code": "IN-GJ",
                "share_yield": True,
                "share_water_efficiency": True,
                "share_nutrients": True,
                "share_economics": False,
            },
        ).status_code
        == 200
    )
    cmp_econ_down = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026, "scope": "regional"},
    ).json()["data"]["metrics"]
    by_m = {m["metric_code"]: m for m in cmp_econ_down}
    assert by_m["yield_t_ha"]["status"] == "ready"
    assert by_m["cost_per_ha"]["status"] == "insufficient_inputs"

    # Farm 5 changes region_code IN-GJ -> IN-MH -> IN-GJ yield cohort immediately drops to 4 and is pruned!
    assert (
        client.put(
            f"/api/v1/farms/{f5_id}/benchmark-opt-in",
            headers=_auth(f5_tok),
            json={"is_opted_in": True, "region_code": "IN-MH", "share_economics": True},
        ).status_code
        == 200
    )
    cmp_reg_move = client.get(
        f"/api/v1/farms/{f1_id}/benchmarks/compare",
        headers=_auth(f1_tok),
        params={"crop_slug": "winter_wheat", "season_year": 2026, "scope": "regional"},
    ).json()["data"]["metrics"]
    assert {m["metric_code"]: m for m in cmp_reg_move}["yield_t_ha"]["status"] == "insufficient_inputs"

    # Move Farm 5 back to IN-GJ (currently opted in, so no cooldown triggered), then revoke + test 429 cooldown
    assert (
        client.put(
            f"/api/v1/farms/{f5_id}/benchmark-opt-in",
            headers=_auth(f5_tok),
            json={"is_opted_in": True, "region_code": "IN-GJ", "share_economics": True},
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/farms/{f5_id}/benchmark-opt-in/revoke", headers=_auth(f5_tok)).status_code == 200

    # Immediate re-opt-in within BENCHMARK_REOPTIN_COOLDOWN_HOURS (24h) MUST return 429 rate_limited
    reopt_blocked = client.put(
        f"/api/v1/farms/{f5_id}/benchmark-opt-in",
        headers=_auth(f5_tok),
        json={"is_opted_in": True, "region_code": "IN-GJ"},
    )
    assert reopt_blocked.status_code == 429
    assert reopt_blocked.json()["error"]["code"] == "rate_limited"
    assert reopt_blocked.json()["error"]["details"]["reason"] == "benchmark_reoptin_cooldown"

    # Interleaved worker benchmarks.recompute_cohorts drain MUST keep revoked Farm 5 excluded!
    with sf() as db:
        job = Job(
            id=uuid.uuid4(),
            job_type="benchmarks.recompute_cohorts",
            payload={"country_code": "IN", "crop_slug": "winter_wheat", "season_year": 2026},
            status=JobStatus.QUEUED,
        )
        db.add(job)
        db.commit()

    runner = JobRunner(
        session_factory=sf,
        context=WorkerContext(
            settings=settings,
            storage_adapter=client.app.state.storage_adapter,  # type: ignore[union-attr]
            session_factory=sf,
        ),
    )
    assert runner.drain(max_jobs=10) == 1

    with sf() as db:
        assert db.execute(select(CooperativeBenchmark)).scalars().all() == []

    # Setting BENCHMARK_REOPTIN_COOLDOWN_HOURS = 0 allows immediate re-opt-in for tests
    zero_cooldown_settings = settings.model_copy(update={"BENCHMARK_REOPTIN_COOLDOWN_HOURS": 0})
    client.app.dependency_overrides[get_app_settings] = lambda: zero_cooldown_settings  # type: ignore[union-attr]
    try:
        reopt_ok = client.put(
            f"/api/v1/farms/{f5_id}/benchmark-opt-in",
            headers=_auth(f5_tok),
            json={"is_opted_in": True, "region_code": "IN-GJ"},
        )
        assert reopt_ok.status_code == 200
        assert reopt_ok.json()["is_opted_in"] is True
    finally:
        client.app.dependency_overrides.pop(get_app_settings, None)  # type: ignore[union-attr]
