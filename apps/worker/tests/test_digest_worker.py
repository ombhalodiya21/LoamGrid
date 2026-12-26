# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.email import EmailAdapter, EmailMessage
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import (
    Advisory,
    AdvisorySeverity,
    AdvisoryStatus,
    DigestDelivery,
    DigestFrequency,
    FieldTask,
    NotificationPreference,
    TaskPriority,
    TaskStatus,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.models.infra import Job
from loamgrid_core.models.operations import (
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import Parcel, ParcelStatus
from loamgrid_core.notifications.digest_email import (
    DigestAdvisorySummary,
    DigestEmailContext,
    DigestTaskSummary,
    render_farm_digest_email,
)
from loamgrid_core.notifications.digest_service import enqueue_due_scheduled_digests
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


class RecordingEmailAdapter(EmailAdapter):
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> str:
        self.sent.append(message)
        return f"<digest-{len(self.sent)}@loamgrid.test>"


@pytest.fixture()
def digest_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
        )
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_AsText", 1, lambda val: val)  # type: ignore[attr-defined]

    for table in (
        User.__table__,
        Farm.__table__,
        FarmMembership.__table__,
        Parcel.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        Advisory.__table__,
        FieldTask.__table__,
        NotificationPreference.__table__,
        DigestDelivery.__table__,
        Job.__table__,
    ):
        table.create(engine)

    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="loamgrid_local_key",
        S3_SECRET_ACCESS_KEY="loamgrid_local_secret",
        WEB_BASE_URL="https://app.loamgrid.example",
    )
    yield factory, settings
    engine.dispose()


def test_digest_email_renderer_epistemic_tags_and_no_secrets_or_emojis() -> None:
    msg = render_farm_digest_email(
        DigestEmailContext(
            to_email="asha@example.org",
            display_name="Asha Patel",
            farm_name="Saurashtra Cooperative",
            farm_timezone="Asia/Kolkata",
            digest_local_date=date(2026, 7, 15),
            delivery_kind="scheduled",
            web_base_url="https://app.loamgrid.example",
            advisories=[
                DigestAdvisorySummary(
                    title="Elevated weather favorability screening on North Block",
                    severity="moderate",
                    epistemic_badge="PROVISIONAL",
                    parcel_name="North Block",
                    summary="16h warm high-humidity canopy hours.",
                    evidence_citation="rule=disease_screen_elevated, rh_hours=16",
                ),
                DigestAdvisorySummary(
                    title="Canopy Water Stress (NDMI drop) on North Block",
                    severity="high",
                    epistemic_badge="ESTIMATED",
                    parcel_name="North Block",
                    summary="NDMI dropped -0.16.",
                    evidence_citation="rule=spectral_ndmi_drop, scene=S2A_03",
                ),
            ],
            tasks=[
                DigestTaskSummary(
                    title="Inspect drip manifold",
                    priority="high",
                    status="todo",
                    due_date=date(2026, 7, 14),
                    parcel_name="North Block",
                    is_overdue=True,
                )
            ],
        )
    )

    assert "[PROVISIONAL]" in msg.text_body
    assert "[ESTIMATED]" in msg.text_body
    assert "[PROVISIONAL]" in (msg.html_body or "")
    assert "[ESTIMATED]" in (msg.html_body or "")
    assert "North Block" in msg.text_body
    assert "https://app.loamgrid.example/app/advisories" in (msg.html_body or "")
    assert "https://app.loamgrid.example/app/settings/profile" in (msg.html_body or "")
    assert "OVERDUE" in (msg.html_body or "")
    assert "#F7F8F5" in (msg.html_body or "")
    assert "#155734" in (msg.html_body or "")
    assert "token=" not in msg.text_body.lower()
    assert "secret" not in msg.text_body.lower()


def test_digest_worker_timezone_gating_empty_skip_and_idempotency(
    digest_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = digest_db
    email_adapter = RecordingEmailAdapter()

    with session_factory() as db:
        user = User(
            email="kolkata-farmer@example.org",
            password_hash=hash_password("FarmerPassword2026!"),
            display_name="Ravi Farmer",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Gujarat Farm",
            country_code="IN",
            timezone="Asia/Kolkata",  # UTC+05:30
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=user.id,
                role=FarmRole.ADMIN,
                status=MembershipStatus.ACTIVE,
            )
        )
        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-01",
            name="East Loam",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=5.0,
            perimeter_m=900.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)

        pref = NotificationPreference(
            user_id=user.id,
            farm_id=farm.id,
            digest_frequency=DigestFrequency.DAILY,
            digest_hour_local=7,  # 07:00 IST = 01:30 UTC
            digest_weekday=0,
            include_open_advisories=True,
            include_due_tasks=True,
            include_low_stock=True,
            send_when_empty=False,
        )
        db.add(pref)
        db.commit()
        user_id = user.id
        farm_id = farm.id
        parcel_id = parcel.id

    # 1. Wrong UTC hour (00:30 UTC = 06:00 IST != 07:00 IST) -> 0 jobs enqueued
    with session_factory() as db:
        wrong_hour_utc = datetime(2026, 7, 15, 0, 30, tzinfo=UTC)
        assert enqueue_due_scheduled_digests(db, now_utc=wrong_hour_utc) == 0

    # 2. Correct UTC hour (01:45 UTC = 07:15 IST == 07:00 IST hour) -> 1 job enqueued
    with session_factory() as db:
        right_hour_utc = datetime(2026, 7, 15, 1, 45, tzinfo=UTC)
        assert enqueue_due_scheduled_digests(db, now_utc=right_hour_utc) == 1
        # Calling again at 07:30 IST is deduped by active dedupe_key -> 0 new jobs
        assert (
            enqueue_due_scheduled_digests(
                db, now_utc=datetime(2026, 7, 15, 2, 0, tzinfo=UTC)
            )
            == 0
        )
        db.commit()

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings,
            storage_adapter=MagicMock(),
            session_factory=session_factory,
            email_adapter=email_adapter,
        ),
    )

    # 3. Empty farm with send_when_empty=False -> drains job cleanly, sends ZERO emails
    assert runner.process_next() is True
    assert len(email_adapter.sent) == 0

    # 4. Seed open advisory + overdue task, then enqueue TWO digest jobs -> strictly 1 email sent!
    with session_factory() as db:
        now = datetime.now(UTC)
        db.add(
            Advisory(
                farm_id=farm_id,
                parcel_id=parcel_id,
                rule_code="water_deficit_inspect",
                fingerprint=f"water_deficit:{parcel_id}:seed",
                severity=AdvisorySeverity.HIGH,
                status=AdvisoryStatus.OPEN,
                epistemic_badge="ESTIMATED",
                data_kind="reanalysis",
                title="Root-zone water deficit elevated on East Loam",
                summary="Cumulative deficit reached 80.0 mm.",
                recommended_action="Inspect soil moisture.",
                thresholds_json={"high_deficit_mm": 75.0},
                evidence_json={"cumulative_deficit_mm": 80.0},
                advisory_boundary_note="Model estimate only.",
                first_detected_at=now,
                last_evaluated_at=now,
            )
        )
        db.add(
            FieldTask(
                farm_id=farm_id,
                parcel_id=parcel_id,
                title="Check drip emitter pressure",
                category="irrigation",
                priority=TaskPriority.HIGH,
                status=TaskStatus.TODO,
                due_date=date(2020, 1, 1),
            )
        )
        db.add(
            Job(
                job_type="notifications.send_digest",
                payload={"user_id": str(user_id), "farm_id": str(farm_id), "delivery_kind": "scheduled"},
                farm_id=farm_id,
            )
        )
        db.add(
            Job(
                job_type="notifications.send_digest",
                payload={"user_id": str(user_id), "farm_id": str(farm_id), "delivery_kind": "scheduled"},
                farm_id=farm_id,
            )
        )
        db.commit()

    assert runner.drain(max_jobs=10) == 2
    assert len(email_adapter.sent) == 1
    sent_email = email_adapter.sent[0]
    assert sent_email.to == "kolkata-farmer@example.org"
    assert "[ESTIMATED]" in sent_email.text_body
    assert "East Loam" in sent_email.text_body

    with session_factory() as db:
        deliveries = list(db.execute(select(DigestDelivery)).scalars().all())
        assert len(deliveries) == 1
        assert deliveries[0].delivery_kind == "scheduled"
        assert deliveries[0].advisory_count == 1
        assert deliveries[0].due_task_count == 1


def test_digest_html_escaping_prevents_script_and_anchor_injection() -> None:
    msg = render_farm_digest_email(
        DigestEmailContext(
            to_email="safe@example.org",
            display_name='User "<Admin>"',
            farm_name='Verad Farm <script>alert(1)</script> & <a href="https://evil.test">click</a>',
            farm_timezone="Asia/Kolkata",
            digest_local_date=date(2026, 7, 15),
            delivery_kind="scheduled",
            web_base_url="https://app.loamgrid.example",
            advisories=[
                DigestAdvisorySummary(
                    title='<img src=x onerror=alert(1)> Advisory',
                    severity="high",
                    epistemic_badge="MEASURED",
                    parcel_name='Block <b onclick="evil()">A</b>',
                    summary='Summary <script>alert(2)</script>',
                    evidence_citation="rule=phi_active_guard",
                )
            ],
            tasks=[
                DigestTaskSummary(
                    title='<a href="https://evil.test">click</a> Inspect pump',
                    priority="high",
                    status="todo",
                    due_date=date(2026, 7, 15),
                    parcel_name="North",
                    is_overdue=False,
                )
            ],
        )
    )
    html_body = msg.html_body or ""
    assert "<script>" not in html_body
    assert "https://evil.test\">click</a>" not in html_body
    assert 'href="https://evil.test"' not in html_body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_body
    assert "&lt;a href=&quot;https://evil.test&quot;&gt;click&lt;/a&gt;" in html_body

    with pytest.raises(ValueError, match="http:// or https://"):
        render_farm_digest_email(
            DigestEmailContext(
                to_email="safe@example.org",
                display_name="Safe",
                farm_name="Safe Farm",
                farm_timezone="UTC",
                digest_local_date=date(2026, 7, 15),
                delivery_kind="scheduled",
                web_base_url="javascript:alert(1)",
            )
        )


def test_digest_late_cron_catchup_transient_failure_retry_and_burst_cap(
    digest_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = digest_db

    with session_factory() as db:
        users: list[User] = []
        farms: list[Farm] = []
        for idx in range(3):
            u = User(
                email=f"catchup-{idx}@example.org",
                password_hash=hash_password("CatchupPass2026!"),
                display_name=f"Catchup {idx}",
                is_active=True,
                email_verified_at=datetime.now(UTC),
            )
            db.add(u)
            db.flush()
            f = Farm(
                name=f"Catchup Farm {idx}",
                country_code="IN",
                timezone="Asia/Kolkata",
                owner_user_id=u.id,
            )
            db.add(f)
            db.flush()
            db.add(
                FarmMembership(
                    farm_id=f.id,
                    user_id=u.id,
                    role=FarmRole.ADMIN,
                    status=MembershipStatus.ACTIVE,
                )
            )
            db.add(
                NotificationPreference(
                    user_id=u.id,
                    farm_id=f.id,
                    digest_frequency=DigestFrequency.DAILY,
                    digest_hour_local=7,
                    digest_weekday=0,
                    send_when_empty=True,
                )
            )
            users.append(u)
            farms.append(f)
        db.commit()

    # 1. Late cron at 08:05 IST (02:35 UTC on today's IST date) catches up 07:00 preferences,
    #    bounded by max_enqueued=2
    from zoneinfo import ZoneInfo

    ist_today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date()
    late_ist_0805 = datetime(
        ist_today.year, ist_today.month, ist_today.day, 8, 5, tzinfo=ZoneInfo("Asia/Kolkata")
    ).astimezone(UTC)
    with session_factory() as db:
        enqueued_1 = enqueue_due_scheduled_digests(db, now_utc=late_ist_0805, max_enqueued=2)
        db.commit()
        assert enqueued_1 == 2

    # 2. Simulate transient EmailAdapter error on first send attempt -> must NOT block slot as 'sent'
    class _FlakyEmailAdapter(EmailAdapter):
        def __init__(self) -> None:
            self.fail_first = True
            self.sent: list[EmailMessage] = []

        def send(self, message: EmailMessage) -> str:
            if self.fail_first:
                self.fail_first = False
                raise OSError("Transient SMTP timeout")
            self.sent.append(message)
            return f"<ok-{len(self.sent)}@loamgrid.test>"

    flaky = _FlakyEmailAdapter()
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings,
            storage_adapter=MagicMock(),
            session_factory=session_factory,
            email_adapter=flaky,
        ),
    )

    # First job fails transiently and schedules retry; second job succeeds
    assert runner.drain(max_jobs=2) == 2
    assert len(flaky.sent) == 1

    # Make the retried job immediately available and drain -> succeeds and sends 2nd email!
    with session_factory() as db:
        retried = db.execute(select(Job).where(Job.stage_label == "retry_scheduled")).scalar_one()
        retried.available_at = datetime.now(UTC) - timedelta(seconds=5)
        db.commit()

    assert runner.drain(max_jobs=2) == 1
    assert len(flaky.sent) == 2

    # 3. Remaining 3rd preference is picked up on next drain pass; already-'sent' 2 are skipped
    with session_factory() as db:
        enqueued_2 = enqueue_due_scheduled_digests(db, now_utc=late_ist_0805, max_enqueued=2)
        db.commit()
        assert enqueued_2 == 1

    assert runner.drain(max_jobs=5) == 1
    assert len(flaky.sent) == 3

    # Calling enqueue again later the same local day sends 0 more jobs
    with session_factory() as db:
        assert enqueue_due_scheduled_digests(db, now_utc=late_ist_0805, max_enqueued=25) == 0
