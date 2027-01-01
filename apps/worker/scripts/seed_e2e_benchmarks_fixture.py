# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"""Deterministic E2E fixture seeder for Phase 19.5 Cooperative Benchmarking Playwright tests.

Seeds:
- 3 opted-in peer farms (Peer 2, Peer 3, Peer 4) in (IN, IN-GJ, winter_wheat, 2026) with
  harvests + direct INR parcel-linked costs (share_economics=True).
- 2 opted-in USD farms in (IN, IN-GJ, winter_wheat, 2026) with direct USD parcel-linked costs
  only (share_yield=False, share_economics=True) to prove currency isolation and sub-5 suppression
  without inflating the Winter Wheat yield farm count before Farm 5 opts in.
- 1 negative-control 2-farm / 5-parcel cotton cohort in (IN, IN-GJ, cotton, 2026) to prove k >= 5
  counts distinct farms rather than parcel count.
"""

from __future__ import annotations

import argparse
import os
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select

from loamgrid_core.benchmarks.aggregator import recompute_cooperative_benchmarks
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.auth import User
from loamgrid_core.models.benchmarks import BenchmarkOptIn
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.operations import CostCategory, CostEntry, HarvestRecord
from loamgrid_core.models.parcels import Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.security import hash_password

PEER_FARM_PREFIX = "E2E Coop "
PEER_OWNER_EMAIL = "e2e-coop-peers@example.org"


def _get_or_create_peer_owner(db: Any) -> User:
    existing = db.execute(select(User).where(User.email == PEER_OWNER_EMAIL)).scalar_one_or_none()
    if existing is not None:
        return existing
    now = datetime.now(UTC)
    user = User(
        id=uuid.uuid4(),
        email=PEER_OWNER_EMAIL,
        password_hash=hash_password("BenchPeerSeed2026!"),
        display_name="E2E Coop Peer Seed Owner",
        is_active=True,
        email_verified_at=now,
    )
    db.add(user)
    db.flush()
    return user


def _create_peer_farm(
    db: Any,
    *,
    owner_id: uuid.UUID,
    name: str,
    crop_name: str,
    parcel_count: int = 1,
    area_ha: float = 10.0,
    yield_t_ha: Decimal | None = None,
    cost_amount: Decimal | None = None,
    currency_code: str = "INR",
    share_yield: bool = True,
    share_economics: bool = True,
) -> uuid.UUID:
    now = datetime.now(UTC)
    farm = Farm(
        id=uuid.uuid4(),
        name=name,
        country_code="IN",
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
    db.add(
        BenchmarkOptIn(
            id=uuid.uuid4(),
            farm_id=farm.id,
            is_opted_in=True,
            region_code="IN-GJ",
            share_yield=share_yield,
            share_water_efficiency=share_yield,
            share_nutrients=share_yield,
            share_economics=share_economics,
            opted_in_by_user_id=owner_id,
            opted_in_at=now,
        )
    )

    for idx in range(parcel_count):
        lon_base = 70.8 + idx * 0.01
        parcel = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code=f"EP-{idx+1:02d}",
            name=f"{name} Block {idx+1}",
            boundary=(
                f"SRID=4326;POLYGON(({lon_base} 22.3,{lon_base + 0.005} 22.3,"
                f"{lon_base + 0.005} 22.305,{lon_base} 22.305,{lon_base} 22.3))"
            ),
            area_ha=area_ha,
            perimeter_m=1200.0,
            perimeter_crs_epsg=32642,
            centroid=f"SRID=4326;POINT({lon_base + 0.0025} 22.3025)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()

        season = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name=crop_name,
            status=SeasonStatus.HARVESTED,
        )
        db.add(season)
        db.flush()

        if yield_t_ha is not None and idx == 0:
            gross_kg = yield_t_ha * Decimal(str(area_ha)) * Decimal("1000")
            db.add(
                HarvestRecord(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=season.id,
                    harvested_at=date(2026, 4, 15),
                    crop_name=crop_name,
                    harvested_area_ha=Decimal(str(area_ha)),
                    gross_quantity_kg=gross_kg,
                    yield_t_ha=yield_t_ha,
                )
            )
        if cost_amount is not None and idx == 0:
            db.add(
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=season.id,
                    category=CostCategory.SEED,
                    description="Seed & direct parcel inputs",
                    incurred_on=date(2026, 1, 15),
                    amount=cost_amount,
                    currency_code=currency_code,
                )
            )

    db.flush()
    return farm.id


def seed_benchmarks_fixture(settings: Settings) -> dict[str, Any]:
    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as db:
            # Remove prior deterministic E2E peer farms cleanly so repeated runs stay exact
            db.execute(delete(Farm).where(Farm.name.like(f"{PEER_FARM_PREFIX}%")))
            db.flush()

            owner = _get_or_create_peer_owner(db)

            # 3 opted-in INR Winter Wheat peer farms (Peer 2, Peer 3, Peer 4)
            inr_peers = [
                ("E2E Coop Peer 2", Decimal("4.2000"), Decimal("12000.00")),
                ("E2E Coop Peer 3", Decimal("5.0000"), Decimal("15000.00")),
                ("E2E Coop Peer 4", Decimal("6.4000"), Decimal("18000.00")),
            ]
            inr_farm_ids: list[str] = []
            for label, y_val, c_val in inr_peers:
                fid = _create_peer_farm(
                    db,
                    owner_id=owner.id,
                    name=label,
                    crop_name="Winter Wheat",
                    area_ha=10.0,
                    yield_t_ha=y_val,
                    cost_amount=c_val,
                    currency_code="INR",
                    share_yield=True,
                    share_economics=True,
                )
                inr_farm_ids.append(str(fid))

            # 2 opted-in USD Winter Wheat peer farms (cost_per_ha USD only -> sub-5 suppression)
            usd_farm_ids: list[str] = []
            for idx, cost_usd in enumerate((Decimal("4000.00"), Decimal("6000.00")), start=1):
                fid = _create_peer_farm(
                    db,
                    owner_id=owner.id,
                    name=f"E2E Coop USD {idx}",
                    crop_name="Winter Wheat",
                    area_ha=10.0,
                    yield_t_ha=None,
                    cost_amount=cost_usd,
                    currency_code="USD",
                    share_yield=False,
                    share_economics=True,
                )
                usd_farm_ids.append(str(fid))

            # 2-farm / 5-parcel cotton negative control (5 parcels across only 2 distinct farms!)
            cotton_farm_ids: list[str] = []
            for idx, p_cnt in enumerate((3, 2), start=1):
                fid = _create_peer_farm(
                    db,
                    owner_id=owner.id,
                    name=f"E2E Coop Cotton {idx}",
                    crop_name="Cotton",
                    parcel_count=p_cnt,
                    area_ha=10.0,
                    yield_t_ha=Decimal("3.0000"),
                    cost_amount=None,
                    share_yield=True,
                    share_economics=False,
                )
                cotton_farm_ids.append(str(fid))

            res = recompute_cooperative_benchmarks(db, scope_country_codes=["IN"])
            db.commit()

            return {
                "inr_peer_farm_ids": inr_farm_ids,
                "usd_peer_farm_ids": usd_farm_ids,
                "cotton_negative_control_ids": cotton_farm_ids,
                "cohorts_published": res.cohorts_published,
                "cohorts_suppressed_under_k5": res.cohorts_suppressed_under_k5,
                "cohorts_pruned": res.cohorts_pruned,
            }
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed deterministic Phase 19.5 E2E Cooperative Benchmarking fixture."
    )
    parser.parse_args()

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="local",
        DATABASE_URL=os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        ),
        S3_INTERNAL_ENDPOINT_URL=os.environ.get(
            "S3_INTERNAL_ENDPOINT_URL", "http://localhost:8333"
        ),
        S3_PUBLIC_ENDPOINT_URL=os.environ.get("S3_PUBLIC_ENDPOINT_URL", "http://localhost:8333"),
        S3_BUCKET=os.environ.get("S3_BUCKET", "loamgrid-local"),
        S3_ACCESS_KEY_ID=os.environ.get("S3_ACCESS_KEY_ID", "loamgrid_local_key"),
        S3_SECRET_ACCESS_KEY=os.environ.get("S3_SECRET_ACCESS_KEY", "loamgrid_local_secret"),
        CORS_ALLOW_ORIGINS=os.environ.get(
            "CORS_ALLOW_ORIGINS", '["http://localhost:3000","http://127.0.0.1:3000"]'
        ),
    )
    summary = seed_benchmarks_fixture(settings)
    print(f"SEEDED_BENCHMARKS_OK {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
