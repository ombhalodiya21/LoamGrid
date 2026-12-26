# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import io
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import pytest
from geoalchemy2 import Geometry, WKTElement
from PIL import ExifTags, Image, PngImagePlugin
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth, StoredObjectInfo
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.exports import ResearchExport
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import Job, JobStatus, ProviderCache, ProviderCircuit, ProviderRateWindow
from loamgrid_core.models.parcels import CropPreset, FarmFeature, Parcel, ParcelStatus, Season
from loamgrid_core.models.satellite import IndexSummary, RasterAsset, SatelliteScene
from loamgrid_core.models.scouting import (
    Attachment,
    AttachmentStatus,
    FieldEvent,
    FieldEventCategory,
    FieldEventSeverity,
    LocationSource,
)
from loamgrid_core.models.soil import SoilEstimate, SoilLabResult, SoilSample
from loamgrid_core.models.telemetry import Device, SensorReading
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
from loamgrid_core.providers.maintenance import sweep_abandoned_attachment_staging
from loamgrid_core.security import hash_password
from loamgrid_worker.raster.exif_sanitizer import ExifSanitizationError, sanitize_image_bytes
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


class InMemoryAttachmentStorage(StorageAdapter):
    """In-memory StorageAdapter supporting staging, clean, thumb, and timestamped listing."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str, datetime]] = {}
        self.deleted_keys: list[str] = []

    def ensure_bucket(self) -> None:
        return None

    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        *,
        last_modified: datetime | None = None,
    ) -> str:
        self.objects[key] = (data, content_type, last_modified or datetime.now(UTC))
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key][0]

    def head_object(self, key: str) -> dict[str, object] | None:
        item = self.objects.get(key)
        if item is None:
            return None
        return {"content_length": len(item[0]), "content_type": item[1], "etag": "mem"}

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        return self.objects[key][0][:num_bytes]

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)
        self.deleted_keys.append(key)

    def list_objects(self, prefix: str = "") -> list[StoredObjectInfo]:
        return [
            StoredObjectInfo(key=k, byte_size=len(v[0]), last_modified=v[2])
            for k, v in self.objects.items()
            if not prefix or k.startswith(prefix)
        ]

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        _ = max_bytes
        return f"http://localhost:8333/{key}?exp={expires_in}&ct={content_type}"

    def presign_get(
        self,
        key: str,
        expires_in: int = 300,
        download_filename: str | None = None,
    ) -> str:
        return f"http://localhost:8333/{key}?exp={expires_in}&fn={download_filename or ''}"

    def health_check(self) -> StorageHealth:
        return StorageHealth(
            healthy=True,
            bucket="loamgrid-test",
            internal_endpoint="http://localhost:8333",
            public_endpoint="http://localhost:8333",
            detail="ok",
        )


def _build_jpeg_with_gps_and_orientation(path: Path) -> bytes:
    """Create a real JPEG containing EXIF GPS IFD, Camera Make/Model, DateTimeOriginal, and Orientation=6."""
    img = Image.new("RGB", (120, 80), color=(42, 130, 68))
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "Canon"
    exif[ExifTags.Base.Model] = "Canon EOS R5"
    exif[ExifTags.Base.DateTimeOriginal] = "2026:12:25 10:15:30"
    exif[ExifTags.Base.Orientation] = 6  # 90 deg CW rotation -> upright should become 80x120
    exif[ExifTags.IFD.GPSInfo] = {
        1: "N",
        2: (Fraction(22, 1), Fraction(18, 1), Fraction(15, 1)),
        3: "E",
        4: (Fraction(70, 1), Fraction(48, 1), Fraction(20, 1)),
    }
    img.save(path, format="JPEG", quality=92, exif=exif.tobytes())
    return path.read_bytes()


@pytest.fixture()
def attachment_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "gen_random_uuid", 0, lambda: uuid.uuid4().hex
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "RecoverGeometryColumn", 5, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "DiscardGeometryColumn", 2, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "CreateSpatialIndex", 2, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "DisableSpatialIndex", 2, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "GeomFromEWKT", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "AsEWKB", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "ST_GeomFromEWKT", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "ST_AsText", 1, lambda val: val
        )

    for table in (
        User.__table__,
        AuthSession.__table__,
        EmailToken.__table__,
        Farm.__table__,
        FarmMembership.__table__,
        FarmQuota.__table__,
        AuditEvent.__table__,
        Job.__table__,
        ProviderCache.__table__,
        ProviderCircuit.__table__,
        ProviderRateWindow.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        FarmFeature.__table__,
        Season.__table__,
        WeatherRecord.__table__,
        WaterBalance.__table__,
        SoilEstimate.__table__,
        SoilSample.__table__,
        SoilLabResult.__table__,
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
        Device.__table__,
        SensorReading.__table__,
        ResearchExport.__table__,
        FieldEvent.__table__,
        Attachment.__table__,
    ):
        table.create(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="loamgrid_local_key",
        S3_SECRET_ACCESS_KEY="loamgrid_local_secret",
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-thirty-two-chars-long",
    )
    yield session_factory, settings
    engine.dispose()


def _seed_event_and_attachment(
    session_factory: sessionmaker[Session],
    *,
    staging_key: str,
    status: AttachmentStatus = AttachmentStatus.PROCESSING_EXIF,
    created_at: datetime | None = None,
    max_storage_mb: int = 250,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    now = created_at or datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=f"scout-{uuid.uuid4().hex[:8]}@example.org",
            password_hash=hash_password("WorkerExif2026!"),
            display_name="Field Scout",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Scout Worker Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        db.add(
            FarmQuota(
                farm_id=farm.id,
                max_parcels=25,
                max_parcel_area_ha=2500.0,
                max_total_area_ha=10000.0,
                max_daily_stac_jobs=20,
                max_storage_mb=max_storage_mb,
            )
        )

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-001",
            name="South Block",
            boundary=WKTElement(
                "POLYGON((70.800 22.300, 70.810 22.300, 70.810 22.310, 70.800 22.310, 70.800 22.300))",
                srid=4326,
            ),
            area_ha=100.0,
            perimeter_m=4000.0,
            perimeter_crs_epsg=32642,
            centroid=WKTElement("POINT(70.805 22.305)", srid=4326),
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        ev = FieldEvent(
            farm_id=farm.id,
            parcel_id=parcel.id,
            client_event_id=uuid.uuid4(),
            version=1,
            category=FieldEventCategory.SCOUTING,
            severity=FieldEventSeverity.MODERATE,
            title="Leaf spot along riser",
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            within_parcel_boundary=True,
            gps_accuracy_m=6.0,
            location_source=LocationSource.GPS_LIVE,
            observed_at=now,
            synced_at=now,
            created_by_user_id=user.id,
            updated_by_user_id=user.id,
        )
        db.add(ev)
        db.flush()

        att = Attachment(
            farm_id=farm.id,
            parcel_id=parcel.id,
            field_event_id=ev.id,
            status=status,
            original_filename="field_photo.jpg",
            declared_mime_type="image/jpeg",
            verified_mime_type="image/jpeg",
            staging_object_key=staging_key,
            byte_size=0,
            exif_stripped=False,
            uploaded_by_user_id=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(att)
        db.commit()
        return farm.id, parcel.id, ev.id, att.id


def test_sanitize_image_bytes_strips_gps_camera_exif_and_transposes_orientation(
    tmp_path: Path,
) -> None:
    raw_bytes = _build_jpeg_with_gps_and_orientation(tmp_path / "exif_gps.jpg")

    with Image.open(io.BytesIO(raw_bytes)) as src_img:
        assert src_img.size == (120, 80)
        src_exif = src_img.getexif()
        assert len(src_exif) > 0
        assert src_exif.get(ExifTags.Base.Make) == "Canon"
        assert ExifTags.IFD.GPSInfo in list(src_exif) or b"Canon" in raw_bytes

    bundle = sanitize_image_bytes(raw_bytes)
    assert bundle.verified_mime_type == "image/jpeg"
    assert bundle.file_ext == "jpg"
    # Orientation=6 (90deg) transposed 120x80 -> 80x120
    assert (bundle.width_px, bundle.height_px) == (80, 120)

    with Image.open(io.BytesIO(bundle.clean_bytes)) as out_img:
        assert out_img.size == (80, 120)
        assert len(out_img.getexif()) == 0
        assert not out_img.info.get("exif")

    assert b"Canon" not in bundle.clean_bytes
    assert b"EOS R5" not in bundle.clean_bytes
    assert b"2026:12:25" not in bundle.clean_bytes
    assert b"Canon" not in bundle.thumbnail_bytes

    with Image.open(io.BytesIO(bundle.thumbnail_bytes)) as thumb_img:
        assert thumb_img.format == "WEBP"
        assert len(thumb_img.getexif()) == 0


def test_sanitize_image_bytes_rejects_svg_spoof_and_corrupted_bytes() -> None:
    svg_spoof = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    with pytest.raises(ExifSanitizationError) as exc_info:
        sanitize_image_bytes(svg_spoof)
    assert exc_info.value.reason_code == "invalid_image_magic_bytes"

    corrupted_jpeg = b"\xff\xd8\xff\xe0not-a-valid-jpeg-payload"
    with pytest.raises(ExifSanitizationError) as exc_corr:
        sanitize_image_bytes(corrupted_jpeg)
    assert exc_corr.value.reason_code == "corrupted_image"


def test_worker_attachment_sanitize_exif_drain_and_staging_deletion(
    attachment_worker_db: tuple[sessionmaker[Session], Settings],
    tmp_path: Path,
) -> None:
    session_factory, settings = attachment_worker_db
    storage = InMemoryAttachmentStorage()

    raw_bytes = _build_jpeg_with_gps_and_orientation(tmp_path / "worker_gps.jpg")
    staging_key = "staging/attachments/test/field_photo.jpg"
    storage.put_bytes(staging_key, raw_bytes, content_type="image/jpeg")

    farm_id, _parcel_id, _ev_id, att_id = _seed_event_and_attachment(
        session_factory,
        staging_key=staging_key,
    )

    with session_factory() as db:
        job = Job(
            job_type="attachment.sanitize_exif",
            status=JobStatus.QUEUED,
            farm_id=farm_id,
            resource_type="attachment",
            resource_id=att_id,
            payload={"attachment_id": str(att_id)},
            dedupe_key=f"attachment:{att_id}:exif",
        )
        db.add(job)
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage),
    )
    processed = runner.drain(max_jobs=5)
    assert processed == 1

    assert storage.head_object(staging_key) is None
    assert staging_key in storage.deleted_keys

    with session_factory() as db:
        finished_job = db.get(Job, job_id)
        assert finished_job is not None
        assert finished_job.status == JobStatus.SUCCEEDED

        att = db.get(Attachment, att_id)
        assert att is not None
        assert att.status == AttachmentStatus.READY
        assert att.exif_stripped is True
        assert att.exif_stripped_at is not None
        assert att.staging_object_key is None
        assert att.object_key is not None
        assert att.thumbnail_object_key is not None
        assert att.width_px == 80
        assert att.height_px == 120
        assert att.byte_size > 0
        assert att.sha256_checksum is not None

        clean_bytes = storage.get_bytes(att.object_key)
        assert b"Canon" not in clean_bytes
        with Image.open(io.BytesIO(clean_bytes)) as clean_img:
            assert len(clean_img.getexif()) == 0


def test_worker_rejects_corrupted_staging_object_without_infinite_retries(
    attachment_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = attachment_worker_db
    storage = InMemoryAttachmentStorage()

    staging_key = "staging/attachments/test/corrupt.jpg"
    storage.put_bytes(staging_key, b"\xff\xd8\xff\xe0corrupted-data", content_type="image/jpeg")

    farm_id, _parcel_id, _ev_id, att_id = _seed_event_and_attachment(
        session_factory,
        staging_key=staging_key,
    )

    with session_factory() as db:
        job = Job(
            job_type="attachment.sanitize_exif",
            status=JobStatus.QUEUED,
            farm_id=farm_id,
            resource_type="attachment",
            resource_id=att_id,
            payload={"attachment_id": str(att_id)},
            dedupe_key=f"attachment:{att_id}:exif",
            max_attempts=3,
        )
        db.add(job)
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage),
    )
    assert runner.drain(max_jobs=5) == 1
    assert runner.drain(max_jobs=5) == 0  # Permanent failure -> never retried

    assert storage.head_object(staging_key) is None
    with session_factory() as db:
        job = db.get(Job, job_id)
        assert job is not None
        assert job.status == JobStatus.FAILED
        att = db.get(Attachment, att_id)
        assert att is not None
        assert att.status == AttachmentStatus.REJECTED
        assert att.rejection_reason == "corrupted_image"
        assert att.staging_object_key is None


def test_staging_orphan_scrubber_cleans_abandoned_blobs_older_than_24h(
    attachment_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = attachment_worker_db
    storage = InMemoryAttachmentStorage()

    now = datetime.now(UTC)
    old_ts = now - timedelta(hours=30)
    fresh_ts = now - timedelta(hours=2)

    old_staging_key = "staging/attachments/farm/parcel/old/photo.jpg"
    fresh_staging_key = "staging/attachments/farm/parcel/fresh/photo.jpg"
    orphan_blob_key = "staging/attachments/farm/parcel/orphan/blob.jpg"

    storage.put_bytes(old_staging_key, b"old", last_modified=old_ts)
    storage.put_bytes(fresh_staging_key, b"fresh", last_modified=fresh_ts)
    storage.put_bytes(orphan_blob_key, b"orphan", last_modified=old_ts)

    _farm_id, _pid, _ev_old, old_att_id = _seed_event_and_attachment(
        session_factory,
        staging_key=old_staging_key,
        status=AttachmentStatus.PENDING_UPLOAD,
        created_at=old_ts,
    )
    _farm_id2, _pid2, _ev_fresh, fresh_att_id = _seed_event_and_attachment(
        session_factory,
        staging_key=fresh_staging_key,
        status=AttachmentStatus.PENDING_UPLOAD,
        created_at=fresh_ts,
    )

    with session_factory() as db:
        sweep_res = sweep_abandoned_attachment_staging(
            db,
            storage,
            max_age_hours=24,
            now=now,
            commit=True,
        )

    assert sweep_res.expired_pending_rows == 1
    assert sweep_res.deleted_objects == 2
    assert set(sweep_res.deleted_keys) == {old_staging_key, orphan_blob_key}
    assert storage.head_object(old_staging_key) is None
    assert storage.head_object(orphan_blob_key) is None
    assert storage.head_object(fresh_staging_key) is not None

    with session_factory() as db:
        old_att = db.execute(select(Attachment).where(Attachment.id == old_att_id)).scalar_one()
        fresh_att = db.execute(select(Attachment).where(Attachment.id == fresh_att_id)).scalar_one()
        assert old_att.status == AttachmentStatus.REJECTED
        assert old_att.rejection_reason == "upload_expired"
        assert old_att.staging_object_key is None
        assert fresh_att.status == AttachmentStatus.PENDING_UPLOAD
        assert fresh_att.staging_object_key == fresh_staging_key


def test_sanitize_cmyk_jpeg_png_chunks_webp_exif_and_animated_webp() -> None:
    # (b) CMYK JPEG with EXIF
    cmyk_img = Image.new("CMYK", (64, 48), color=(0, 128, 255, 10))
    cmyk_exif = Image.Exif()
    cmyk_exif[ExifTags.Base.Make] = "Sony"
    cmyk_buf = io.BytesIO()
    cmyk_img.save(cmyk_buf, format="JPEG", exif=cmyk_exif.tobytes())

    cmyk_bundle = sanitize_image_bytes(cmyk_buf.getvalue())
    assert cmyk_bundle.verified_mime_type == "image/jpeg"
    assert b"Sony" not in cmyk_bundle.clean_bytes
    with Image.open(io.BytesIO(cmyk_bundle.clean_bytes)) as out_cmyk:
        assert out_cmyk.mode == "RGB"
        assert len(out_cmyk.getexif()) == 0

    # (c) PNG with custom tEXt + iTXt GPS/Author chunks
    png_img = Image.new("RGBA", (60, 40), color=(21, 87, 52, 220))
    png_info = PngImagePlugin.PngInfo()
    png_info.add_text("Author", "FieldCameraSecret")
    png_info.add_itxt("GPSLocation", "22.3050N 70.8050E")
    png_buf = io.BytesIO()
    png_img.save(png_buf, format="PNG", pnginfo=png_info)
    assert b"FieldCameraSecret" in png_buf.getvalue()
    assert b"22.3050N" in png_buf.getvalue()

    png_bundle = sanitize_image_bytes(png_buf.getvalue())
    assert png_bundle.verified_mime_type == "image/png"
    assert b"FieldCameraSecret" not in png_bundle.clean_bytes
    assert b"22.3050N" not in png_bundle.clean_bytes
    with Image.open(io.BytesIO(png_bundle.clean_bytes)) as out_png:
        assert out_png.mode == "RGBA"
        assert not getattr(out_png, "text", {})
        assert len(out_png.getexif()) == 0

    # (d) WebP containing EXIF chunk
    webp_img = Image.new("RGB", (50, 50), color=(79, 157, 84))
    webp_exif = Image.Exif()
    webp_exif[ExifTags.Base.Model] = "PixelFieldPro"
    webp_buf = io.BytesIO()
    webp_img.save(webp_buf, format="WEBP", exif=webp_exif.tobytes())
    assert b"PixelFieldPro" in webp_buf.getvalue()

    webp_bundle = sanitize_image_bytes(webp_buf.getvalue())
    assert webp_bundle.verified_mime_type == "image/webp"
    assert b"PixelFieldPro" not in webp_bundle.clean_bytes
    with Image.open(io.BytesIO(webp_bundle.clean_bytes)) as out_webp:
        assert len(out_webp.getexif()) == 0
        assert not out_webp.info.get("exif")
        assert not out_webp.info.get("xmp")

    # Reject animated multi-frame WebP cleanly
    frame1 = Image.new("RGB", (32, 32), color=(255, 0, 0))
    frame2 = Image.new("RGB", (32, 32), color=(0, 255, 0))
    anim_buf = io.BytesIO()
    frame1.save(anim_buf, format="WEBP", save_all=True, append_images=[frame2], duration=100)
    with pytest.raises(ExifSanitizationError) as anim_exc:
        sanitize_image_bytes(anim_buf.getvalue())
    assert anim_exc.value.reason_code == "animated_images_not_supported"


def test_worker_mid_run_archive_rolls_back_clean_and_thumbnail_s3_objects(
    attachment_worker_db: tuple[sessionmaker[Session], Settings],
    tmp_path: Path,
) -> None:
    session_factory, settings = attachment_worker_db

    raw_bytes = _build_jpeg_with_gps_and_orientation(tmp_path / "midrun_gps.jpg")
    staging_key = "staging/attachments/test/midrun.jpg"

    farm_id, _parcel_id, _ev_id, att_id = _seed_event_and_attachment(
        session_factory,
        staging_key=staging_key,
    )

    class MidRunArchivingStorage(InMemoryAttachmentStorage):
        def put_bytes(
            self,
            key: str,
            data: bytes,
            content_type: str = "application/octet-stream",
            *,
            last_modified: datetime | None = None,
        ) -> str:
            res = super().put_bytes(key, data, content_type, last_modified=last_modified)
            # Simulate user archiving the attachment right after thumb upload, before DB commit
            if key.endswith("thumb.webp"):
                with session_factory() as db:
                    row = db.get(Attachment, att_id)
                    assert row is not None
                    row.archived_at = datetime.now(UTC)
                    db.commit()
            return res

    storage = MidRunArchivingStorage()
    storage.put_bytes(staging_key, raw_bytes, content_type="image/jpeg")

    with session_factory() as db:
        job = Job(
            job_type="attachment.sanitize_exif",
            status=JobStatus.QUEUED,
            farm_id=farm_id,
            resource_type="attachment",
            resource_id=att_id,
            payload={"attachment_id": str(att_id)},
            dedupe_key=f"attachment:{att_id}:exif",
        )
        db.add(job)
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage),
    )
    assert runner.drain(max_jobs=5) == 1

    # Clean, thumbnail, and staging objects must all be deleted on mid-run archive rollback
    assert storage.list_objects(prefix="attachments/") == []
    assert storage.head_object(staging_key) is None

    with session_factory() as db:
        att = db.get(Attachment, att_id)
        assert att is not None
        assert att.archived_at is not None
        assert att.status != AttachmentStatus.READY
        assert att.exif_stripped is False

        finished_job = db.get(Job, job_id)
        assert finished_job is not None
        assert finished_job.status == JobStatus.FAILED
        assert finished_job.error_code == "resource_archived"
