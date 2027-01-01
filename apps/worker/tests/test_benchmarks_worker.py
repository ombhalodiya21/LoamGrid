# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth
from loamgrid_core.benchmarks.aggregator import (
    _acquire_advisory_locks,
    recompute_cooperative_benchmarks,
)
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.benchmarks import (
    BenchmarkMetricCode,
    BenchmarkOptIn,
    CooperativeBenchmark,
)
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostCategory,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InputCategory,
    MeasurementUnit,
    OperationType,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.research import CalibrationSource, ParcelCalibration
from loamgrid_core.models.weather import WaterBalance, WaterBalanceStatus, WeatherDataKind
from loamgrid_core.security import hash_password
from loamgrid_worker.runner import JobRunner, WorkerContext


@compiles(CITEXT, "sqlite")
def _compile_citext_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "TEXT COLLATE NOCASE"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "JSON"


@compiles(UUID, "sqlite")
def _compile_uuid_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "CHAR(36)"


@compiles(Geometry, "sqlite")
def _compile_geometry_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "TEXT"


@compiles(TextClause, "sqlite")
def _compile_textclause_sqlite(
    element: TextClause,
    compiler: object,
    **kw: object,
) -> str:
    if element.text == "'{}'::jsonb":
        return "'{}'"
    if element.text == "'[]'::jsonb":
        return "'[]'"
    return str(compiler.visit_textclause(element, **kw))  # type: ignore[attr-defined]


class _NoopStorage(StorageAdapter):
    def ensure_bucket(self) -> None:
        return None

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        return key

    def get_bytes(self, key: str) -> bytes:
        return b""

    def head_object(self, key: str) -> dict[str, object] | None:
        return None

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        return b""

    def list_objects(self, prefix: str = "") -> list[object]:
        return []

    def delete_object(self, key: str) -> None:
        return None

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        return f"http://localhost/{key}"

    def presign_get(self, key: str, expires_in: int = 300, download_filename: str | None = None) -> str:
        return f"http://localhost/{key}"

    def health_check(self) -> StorageHealth:
        return StorageHealth(True, "test", "http://localhost", "http://localhost", "ok")


@pytest.fixture()
def worker_db() -> Generator[tuple[sessionmaker[Session], JobRunner], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _reg_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function("now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"))  # type: ignore[attr-defined]
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_AsText", 1, lambda val: val)  # type: ignore[attr-defined]

    for tbl in (
        User.__table__,
        Farm.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        Season.__table__,
        WaterBalance.__table__,
        InputCatalogItem.__table__,
        ApplicationLog.__table__,
        CostEntry.__table__,
        HarvestRecord.__table__,
        ParcelCalibration.__table__,
        BenchmarkOptIn.__table__,
        CooperativeBenchmark.__table__,
        Job.__table__,
    ):
        tbl.create(engine)

    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="k",
        S3_SECRET_ACCESS_KEY="s",
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-thirty-two-chars-long",
        WEB_BASE_URL="http://localhost:3000",
    )
    runner = JobRunner(
        session_factory=sf,
        context=WorkerContext(
            settings=settings,
            storage_adapter=_NoopStorage(),
            session_factory=sf,
        ),
    )
    yield sf, runner
    engine.dispose()


def _seed_user(db: Session, email: str) -> User:
    u = User(
        id=uuid.uuid4(),
        email=email,
        password_hash=hash_password("ValidPass123!"),
        display_name=email.split("@")[0],
        email_verified_at=datetime.now(UTC),
    )
    db.add(u)
    db.flush()
    return u


def _seed_farm_with_parcel_and_season(
    db: Session,
    *,
    owner_id: uuid.UUID,
    name: str,
    country_code: str = "IN",
    region_code: str = "IN-GJ",
    opted_in: bool = True,
    share_economics: bool = True,
    parcel_count: int = 1,
    area_ha: float = 10.0,
    yield_t_ha: Decimal = Decimal("4.0"),
    cost_amount: Decimal | None = None,
    currency_code: str = "INR",
    calibrated: bool = False,
) -> Farm:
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
        BenchmarkOptIn(
            id=uuid.uuid4(),
            farm_id=farm.id,
            is_opted_in=opted_in,
            region_code=region_code,
            share_yield=True,
            share_water_efficiency=True,
            share_nutrients=True,
            share_economics=share_economics,
            opted_in_at=datetime.now(UTC) if opted_in else None,
            opted_in_by_user_id=owner_id if opted_in else None,
        )
    )

    for idx in range(parcel_count):
        parcel = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code=f"P-{idx+1:02d}",
            name=f"{name} Parcel {idx+1}",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=area_ha,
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

        if calibrated and idx == 0:
            db.add(
                ParcelCalibration(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=season.id,
                    calibration_source=CalibrationSource.LAB_CALIBRATED,
                    taw_mm=150.0,
                    rationale="Lab pressure plate AWC",
                    is_active=True,
                )
            )

        gross_kg = yield_t_ha * Decimal(str(area_ha)) * Decimal("1000")
        db.add(
            HarvestRecord(
                id=uuid.uuid4(),
                farm_id=farm.id,
                parcel_id=parcel.id,
                season_id=season.id,
                harvested_at=date(2026, 4, 15),
                crop_name="Winter Wheat",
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
                    description="Certified wheat seed",
                    incurred_on=date(2026, 1, 10),
                    amount=cost_amount,
                    currency_code=currency_code,
                )
            )

    db.flush()
    return farm


def test_five_parcels_on_two_farms_are_suppressed(
    worker_db: tuple[sessionmaker[Session], JobRunner],
) -> None:
    sf, _runner = worker_db
    with sf() as db:
        owner = _seed_user(db, "owner@example.org")
        # Farm 1 has 3 parcels, Farm 2 has 2 parcels -> 5 parcels total, ONLY 2 distinct farms!
        _seed_farm_with_parcel_and_season(
            db,
            owner_id=owner.id,
            name="Farm One",
            parcel_count=3,
            yield_t_ha=Decimal("4.2"),
        )
        _seed_farm_with_parcel_and_season(
            db,
            owner_id=owner.id,
            name="Farm Two",
            parcel_count=2,
            yield_t_ha=Decimal("4.8"),
        )
        res = recompute_cooperative_benchmarks(db)
        db.commit()

        assert res.cohorts_published == 0
        assert res.cohorts_suppressed_under_k5 > 0
        persisted = db.execute(select(CooperativeBenchmark)).scalars().all()
        assert persisted == []


def test_valid_k5_cohort_and_currency_non_blending(
    worker_db: tuple[sessionmaker[Session], JobRunner],
) -> None:
    sf, _runner = worker_db
    with sf() as db:
        owner = _seed_user(db, "coop@example.org")
        # 5 distinct farms in IN-GJ with Winter Wheat 2026 yield (3.0, 4.0, 5.0, 6.0, 7.0) and INR costs
        yields = [Decimal("3.0"), Decimal("4.0"), Decimal("5.0"), Decimal("6.0"), Decimal("7.0")]
        inr_costs = [Decimal("1000"), Decimal("2000"), Decimal("3000"), Decimal("4000"), Decimal("5000")]
        for i in range(5):
            _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner.id,
                name=f"INR Farm {i+1}",
                country_code="IN",
                region_code="IN-GJ",
                area_ha=10.0,
                yield_t_ha=yields[i],
                cost_amount=inr_costs[i],
                currency_code="INR",
                calibrated=(i < 2),
            )
        # 2 additional opted-in farms in same region with USD costs (MUST NEVER blend with INR!)
        for i in range(2):
            _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner.id,
                name=f"USD Farm {i+1}",
                country_code="IN",
                region_code="IN-GJ",
                area_ha=10.0,
                yield_t_ha=Decimal("8.0"),
                cost_amount=Decimal("500"),
                currency_code="USD",
            )

        res = recompute_cooperative_benchmarks(db)
        db.commit()

        assert res.cohorts_published > 0
        rows = db.execute(select(CooperativeBenchmark)).scalars().all()
        inr_cost_rows = [
            r
            for r in rows
            if r.metric_code == BenchmarkMetricCode.COST_PER_HA
            and r.region_code == "IN-GJ"
            and r.currency_code == "INR"
        ]
        assert len(inr_cost_rows) == 1
        inr_row = inr_cost_rows[0]
        assert inr_row.cohort_farm_count == 5
        # Costs per ha = 100, 200, 300, 400, 500
        assert inr_row.p25_value == Decimal("200.0000")
        assert inr_row.p50_value == Decimal("300.0000")
        assert inr_row.p75_value == Decimal("400.0000")
        assert inr_row.iqr_value == Decimal("200.0000")

        # USD cost cohort has only 2 farms -> strictly suppressed!
        usd_cost_rows = [
            r
            for r in rows
            if r.metric_code == BenchmarkMetricCode.COST_PER_HA and r.currency_code == "USD"
        ]
        assert usd_cost_rows == []


def test_db_check_constraint_blocks_sub_5_farm_insert(
    worker_db: tuple[sessionmaker[Session], JobRunner],
) -> None:
    sf, _runner = worker_db
    with sf() as db:
        db.add(
            CooperativeBenchmark(
                country_code="IN",
                region_code="IN-GJ",
                crop_slug="winter_wheat",
                season_year=2026,
                metric_code=BenchmarkMetricCode.YIELD_T_HA,
                currency_code="N/A",
                cohort_farm_count=4,
                cohort_parcel_count=5,
                unit="t/ha",
                p25_value=Decimal("3.0"),
                p50_value=Decimal("4.0"),
                p75_value=Decimal("5.0"),
                iqr_value=Decimal("2.0"),
                computed_at=datetime.now(UTC),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_worker_drain_recompute_job(
    worker_db: tuple[sessionmaker[Session], JobRunner],
) -> None:
    sf, runner = worker_db
    with sf() as db:
        owner = _seed_user(db, "drain@example.org")
        for i in range(5):
            farm = _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner.id,
                name=f"Drain Farm {i+1}",
                yield_t_ha=Decimal(str(3.5 + i * 0.5)),
            )
            parcel = db.execute(select(Parcel).where(Parcel.farm_id == farm.id)).scalar_one()
            season = db.execute(select(Season).where(Season.farm_id == farm.id)).scalar_one()
            cat = InputCatalogItem(
                id=uuid.uuid4(),
                farm_id=farm.id,
                name="Urea 46-0-0",
                category=InputCategory.FERTILIZER,
                unit=MeasurementUnit.KG,
                n_pct=Decimal("46.00"),
            )
            db.add(cat)
            db.flush()
            db.add(
                ApplicationLog(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=season.id,
                    operation_type=OperationType.FERTILIZATION,
                    input_item_id=cat.id,
                    applied_at=datetime(2026, 2, 1, 8, 0, tzinfo=UTC),
                    applied_local_date=date(2026, 2, 1),
                    quantity_total=Decimal("100.0"),
                    unit=MeasurementUnit.KG,
                    area_treated_ha=Decimal("10.0"),
                )
            )
            db.add(
                WaterBalance(
                    id=uuid.uuid4(),
                    parcel_id=parcel.id,
                    farm_id=farm.id,
                    season_id=season.id,
                    balance_date=date(2026, 2, 1),
                    weather_data_kind=WeatherDataKind.REANALYSIS,
                    weather_provider="nasa_power",
                    effective_precip_mm=Decimal("200.0"),
                    irrigation_mm=100.0,
                    status=WaterBalanceStatus.COMPUTED,
                    method_version="fao56-water-balance-v1.0",
                    computed_at=datetime.now(UTC),
                )
            )

        job = Job(
            id=uuid.uuid4(),
            job_type="benchmarks.recompute_cohorts",
            payload={"country_code": "IN", "crop_slug": "winter_wheat", "season_year": 2026},
            status=JobStatus.QUEUED,
        )
        db.add(job)
        db.commit()
        job_id = job.id

    processed = runner.drain(max_jobs=10)
    assert processed == 1

    with sf() as db:
        finished = db.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.SUCCEEDED
        assert finished.result is not None
        assert finished.result["cohorts_published"] >= 5

        metrics = {
            r.metric_code
            for r in db.execute(select(CooperativeBenchmark)).scalars().all()
        }
        assert BenchmarkMetricCode.YIELD_T_HA in metrics
        assert BenchmarkMetricCode.APPLIED_N_KG_HA in metrics
        assert BenchmarkMetricCode.IRRIGATION_MM_SEASON in metrics
        assert BenchmarkMetricCode.WATER_USE_EFFICIENCY_KG_M3 in metrics


def test_complementary_regional_vs_national_suppression_and_safe_cases(
    worker_db: tuple[sessionmaker[Session], JobRunner],
) -> None:
    sf, _runner = worker_db
    with sf() as db:
        owner = _seed_user(db, "comp@example.org")
        # Case A: 5 farms in IN-GJ + 1 farm in IN-MH -> remainder = 1 -> IN-GJ publishes, NATIONAL MUST be suppressed!
        for i in range(5):
            _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner.id,
                name=f"GJ Farm {i+1}",
                region_code="IN-GJ",
                yield_t_ha=Decimal(str(4.0 + i * 0.2)),
                calibrated=(i == 0),
            )
        _seed_farm_with_parcel_and_season(
            db,
            owner_id=owner.id,
            name="MH Lone Farm",
            region_code="IN-MH",
            yield_t_ha=Decimal("9.5"),
        )

        # Pre-seed a stale NATIONAL row to verify complementary suppression deletes previously persisted rows
        db.add(
            CooperativeBenchmark(
                country_code="IN",
                region_code="NATIONAL",
                crop_slug="winter_wheat",
                season_year=2026,
                metric_code=BenchmarkMetricCode.YIELD_T_HA,
                currency_code="N/A",
                cohort_farm_count=6,
                cohort_parcel_count=6,
                calibrated_farm_fraction=0.2,
                unit="t/ha",
                p25_value=Decimal("4.2"),
                p50_value=Decimal("4.6"),
                p75_value=Decimal("5.0"),
                iqr_value=Decimal("0.8"),
                computed_at=datetime.now(UTC),
            )
        )
        db.flush()

        res_a = recompute_cooperative_benchmarks(db, scope_country_codes=["IN"])
        db.commit()
        assert res_a.cohorts_pruned >= 1

        rows_a = db.execute(
            select(CooperativeBenchmark).where(
                CooperativeBenchmark.metric_code == BenchmarkMetricCode.YIELD_T_HA
            )
        ).scalars().all()
        assert {r.region_code for r in rows_a} == {"IN-GJ"}

        # Case B: Add 4 more IN-MH farms (5 IN-GJ + 5 IN-MH = 10 total, remainder = 0) -> NATIONAL publishes safely!
        for i in range(4):
            _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner.id,
                name=f"MH Farm {i+2}",
                region_code="IN-MH",
                yield_t_ha=Decimal(str(6.0 + i * 0.2)),
            )
        recompute_cooperative_benchmarks(db, scope_country_codes=["IN"])
        db.commit()

        rows_b = db.execute(
            select(CooperativeBenchmark).where(
                CooperativeBenchmark.metric_code == BenchmarkMetricCode.YIELD_T_HA
            )
        ).scalars().all()
        assert {r.region_code for r in rows_b} == {"IN-GJ", "IN-MH", "NATIONAL"}

    # Case C: 5 US-CA + 5 across small regions (2 US-TX, 2 US-IA, 1 US-NE; remainder = 5) -> US-CA + NATIONAL publish!
    with sf() as db:
        # Clean previous test rows cleanly by starting on US country_code
        owner2 = _seed_user(db, "comp2@example.org")
        for i in range(5):
            _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner2.id,
                name=f"US-CA Farm {i+1}",
                country_code="US",
                region_code="US-CA",
                yield_t_ha=Decimal(str(5.0 + i * 0.2)),
                calibrated=(i == 0),
            )
        for reg, count in (("US-TX", 2), ("US-IA", 2), ("US-NE", 1)):
            for j in range(count):
                _seed_farm_with_parcel_and_season(
                    db,
                    owner_id=owner2.id,
                    name=f"{reg} Farm {j+1}",
                    country_code="US",
                    region_code=reg,
                    yield_t_ha=Decimal("6.5"),
                )
        recompute_cooperative_benchmarks(db, scope_country_codes=["US"])
        db.commit()

        us_rows = db.execute(
            select(CooperativeBenchmark).where(
                CooperativeBenchmark.country_code == "US",
                CooperativeBenchmark.metric_code == BenchmarkMetricCode.YIELD_T_HA,
            )
        ).scalars().all()
        assert {r.region_code for r in us_rows} == {"US-CA", "NATIONAL"}
        # 1 calibrated out of 5 -> 0.2; 1 calibrated out of 10 -> 0.1 (coarsened to nearest 0.1)
        by_reg = {r.region_code: r for r in us_rows}
        assert by_reg["US-CA"].calibrated_farm_fraction == 0.2
        assert by_reg["NATIONAL"].calibrated_farm_fraction == 0.1


def test_partial_economics_unpriced_harvest_mixed_currency_and_overhead_exclusion(
    worker_db: tuple[sessionmaker[Session], JobRunner],
) -> None:
    sf, runner = worker_db
    # Fresh empty DB refresh returns None cleanly without error when 0 opted-in farms exist
    assert runner.refresh_cooperative_benchmarks_if_stale() is None

    with sf() as db:
        owner = _seed_user(db, "econ@example.org")
        # Seed 4 baseline farms with full INR costs & INR priced harvests
        for i in range(4):
            f = _seed_farm_with_parcel_and_season(
                db,
                owner_id=owner.id,
                name=f"Full Econ Farm {i+1}",
                region_code="IN-GJ",
                area_ha=10.0,
                yield_t_ha=Decimal("5.0"),
                cost_amount=Decimal(str((i + 1) * 1000)),
                currency_code="INR",
            )
            hr = db.execute(select(HarvestRecord).where(HarvestRecord.farm_id == f.id)).scalar_one()
            hr.gross_revenue = Decimal(str((i + 1) * 3000))
            hr.currency_code = "INR"

        # Farm 5: INR direct parcel cost ONLY + unpriced harvest (gross_revenue=None)
        # PLUS a whole-farm overhead cost (parcel_id=None) that MUST be ignored!
        f5 = _seed_farm_with_parcel_and_season(
            db,
            owner_id=owner.id,
            name="Unpriced Harvest Farm 5",
            region_code="IN-GJ",
            area_ha=10.0,
            yield_t_ha=Decimal("5.0"),
            cost_amount=Decimal("5000"),
            currency_code="INR",
        )
        s5 = db.execute(select(Season).where(Season.farm_id == f5.id)).scalar_one()
        db.add(
            CostEntry(
                id=uuid.uuid4(),
                farm_id=f5.id,
                parcel_id=None,
                season_id=s5.id,
                category=CostCategory.LAND_LEASE,
                description="Whole-farm overhead",
                incurred_on=date(2026, 2, 1),
                amount=Decimal("999999"),
                currency_code="INR",
            )
        )

        # Farm 6: INR costs + USD revenue (mixed currencies MUST NOT blend into either net_margin_per_ha)
        f6 = _seed_farm_with_parcel_and_season(
            db,
            owner_id=owner.id,
            name="Mixed Currency Farm 6",
            region_code="IN-GJ",
            area_ha=10.0,
            yield_t_ha=Decimal("5.0"),
            cost_amount=Decimal("6000"),
            currency_code="INR",
        )
        hr6 = db.execute(select(HarvestRecord).where(HarvestRecord.farm_id == f6.id)).scalar_one()
        hr6.gross_revenue = Decimal("1200")
        hr6.currency_code = "USD"

        recompute_cooperative_benchmarks(db, scope_country_codes=["IN"])
        db.commit()

        rows = db.execute(select(CooperativeBenchmark)).scalars().all()
        by_metric_ccy = {
            (r.region_code, r.metric_code, r.currency_code): r for r in rows
        }
        # All 6 farms contribute to cost_per_ha (INR) = [100, 200, 300, 400, 500, 600] (999999 overhead excluded!)
        cost_row = by_metric_ccy[("IN-GJ", BenchmarkMetricCode.COST_PER_HA, "INR")]
        assert cost_row.cohort_farm_count == 6
        assert cost_row.p50_value == Decimal("350.0000")

        # Only 4 farms have INR priced harvests -> gross_revenue_per_ha & net_margin_per_ha (INR) are SUPPRESSED!
        assert ("IN-GJ", BenchmarkMetricCode.GROSS_REVENUE_PER_HA, "INR") not in by_metric_ccy
        assert ("IN-GJ", BenchmarkMetricCode.NET_MARGIN_PER_HA, "INR") not in by_metric_ccy
        assert ("IN-GJ", BenchmarkMetricCode.NET_MARGIN_PER_HA, "USD") not in by_metric_ccy


def test_postgres_advisory_lock_sorted_order() -> None:
    executed: list[tuple[str, dict[str, object] | None]] = []

    class _FakeDialect:
        name = "postgresql"

    class _FakeBind:
        dialect = _FakeDialect()

    class _FakeSession:
        def get_bind(self) -> _FakeBind:
            return _FakeBind()

        def execute(self, stmt: object, params: dict[str, object] | None = None) -> None:
            executed.append((str(stmt), params))

    _acquire_advisory_locks(_FakeSession(), {"US", "IN", "BR"})  # type: ignore[arg-type]
    assert [p["lock_key"] for _s, p in executed if p is not None] == [
        "coop_benchmarks:BR",
        "coop_benchmarks:IN",
        "coop_benchmarks:US",
    ]
    assert all("pg_advisory_xact_lock(hashtext(:lock_key))" in s for s, _p in executed)
