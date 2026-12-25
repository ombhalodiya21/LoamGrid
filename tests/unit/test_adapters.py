# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import io
import json
import logging
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from botocore.exceptions import ClientError

from loamgrid_core.adapters.email import EmailMessage, ResendEmailAdapter, SMTPEmailAdapter
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.raster import RasterDeliveryAdapter
from loamgrid_core.adapters.storage import S3StorageAdapter, sanitize_download_filename
from loamgrid_core.models.infra import JobStatus


def test_s3_storage_adapter_uses_separate_internal_and_signing_clients() -> None:
    internal_client = MagicMock()
    signing_client = MagicMock()

    internal_client.head_bucket.side_effect = ClientError(
        {
            "Error": {"Code": "404", "Message": "Not Found"},
            "ResponseMetadata": {"HTTPStatusCode": 404},
        },
        "HeadBucket",
    )
    internal_client.get_object.return_value = {"Body": io.BytesIO(b"hello-loamgrid")}
    paginator = MagicMock()
    paginator.paginate.return_value = [
        {
            "Contents": [
                {
                    "Key": "satellite/a.tif",
                    "Size": 123,
                    "LastModified": datetime(2026, 12, 20, 0, 0, tzinfo=UTC),
                }
            ]
        }
    ]
    internal_client.get_paginator.return_value = paginator
    signing_client.generate_presigned_url.side_effect = [
        "http://localhost:8333/loamgrid-local/test.webp?X-Amz-Signature=putsig",
        "http://localhost:8333/loamgrid-local/test.webp?X-Amz-Signature=getsig",
        "http://localhost:8333/loamgrid-local/bundle.zip?X-Amz-Signature=dl",
    ]

    adapter = S3StorageAdapter(
        internal_endpoint_url="http://seaweedfs:8333",
        public_endpoint_url="http://localhost:8333",
        region="us-east-1",
        bucket="loamgrid-local",
        access_key_id="k",
        secret_access_key="s",
        cors_allow_origins=["http://localhost:3000"],
        internal_client=internal_client,
        signing_client=signing_client,
    )

    adapter.ensure_bucket()
    internal_client.create_bucket.assert_called_once_with(Bucket="loamgrid-local")
    internal_client.put_bucket_cors.assert_called_once()
    cors_rules = internal_client.put_bucket_cors.call_args.kwargs["CORSConfiguration"]["CORSRules"]
    assert cors_rules[0]["AllowedMethods"] == ["GET", "PUT", "HEAD"]
    assert cors_rules[0]["AllowedOrigins"] == ["http://localhost:3000"]
    assert cors_rules[0]["ExposeHeaders"] == ["ETag"]

    adapter.put_bytes("test.txt", b"hello-loamgrid", content_type="text/plain")
    internal_client.put_object.assert_called_once()
    assert adapter.get_bytes("test.txt") == b"hello-loamgrid"

    put_url = adapter.presign_put("test.webp", content_type="image/webp")
    get_url = adapter.presign_get("test.webp")
    dl_url = adapter.presign_get("bundle.zip", download_filename='../bad "name"\r\n.zip')
    assert "http://localhost:8333" in put_url
    assert "http://localhost:8333" in get_url
    assert "http://localhost:8333" in dl_url
    assert signing_client.generate_presigned_url.call_count == 3
    dl_params = signing_client.generate_presigned_url.call_args_list[2].kwargs["Params"]
    assert dl_params["ResponseContentDisposition"] == 'attachment; filename="bad__name___.zip"'
    internal_client.generate_presigned_url.assert_not_called()

    listed = adapter.list_objects(prefix="satellite/")
    assert len(listed) == 1
    assert listed[0].key == "satellite/a.tif"
    assert listed[0].byte_size == 123


def test_raster_delivery_adapter_modes() -> None:
    storage = MagicMock()
    storage.presign_get.return_value = "http://localhost:8333/loamgrid-local/p1/ndmi.webp?sig=1"

    webp_adapter = RasterDeliveryAdapter(mode="webp_overlay", storage_adapter=storage)
    webp_desc = webp_adapter.describe_layer(
        object_key="p1/ndmi.webp",
        bounds=(70.79, 22.29, 70.81, 22.31),
        native_resolution_m=20.0,
        resampling_method="bilinear",
    )
    assert webp_desc.mode == "webp_overlay"
    assert webp_desc.mime_type == "image/webp"
    assert webp_desc.native_resolution_m == 20.0
    assert webp_desc.bounds == (70.79, 22.29, 70.81, 22.31)

    titiler_adapter = RasterDeliveryAdapter(
        mode="titiler",
        storage_adapter=storage,
        titiler_url="http://titiler:8000",
    )
    tile_desc = titiler_adapter.describe_layer(
        object_key="p1/ndmi.tif",
        bounds=(70.79, 22.29, 70.81, 22.31),
        native_resolution_m=20.0,
    )
    assert tile_desc.mode == "titiler"
    assert tile_desc.mime_type == "image/png"
    assert tile_desc.url.startswith(
        "http://titiler:8000/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url="
    )


def test_smtp_and_resend_email_adapters() -> None:
    msg = EmailMessage(
        to="farmer@example.com",
        subject="Weekly Digest",
        text_body="Parcel status normal.",
        headers={"List-Unsubscribe": "<https://loamgrid.local/unsub>"},
    )

    with patch("loamgrid_core.adapters.email.smtplib.SMTP") as mock_smtp_cls:
        smtp_instance = mock_smtp_cls.return_value.__enter__.return_value
        smtp_adapter = SMTPEmailAdapter(
            host="localhost", port=1025, email_from="noreply@loamgrid.local"
        )
        smtp_adapter.send(msg)
        smtp_instance.send_message.assert_called_once()
        sent_mime = smtp_instance.send_message.call_args.args[0]
        assert sent_mime["List-Unsubscribe"] == "<https://loamgrid.local/unsub>"

    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"id": "email_123"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    resend = ResendEmailAdapter(
        api_key="re_test_123",
        email_from="noreply@loamgrid.local",
        http_client=client,
    )
    result_id = resend.send(msg)
    assert result_id == "email_123"
    assert captured["auth"] == "Bearer re_test_123"
    assert captured["body"]["headers"] == {"List-Unsubscribe": "<https://loamgrid.local/unsub>"}


def test_job_dispatcher_enqueue_and_github_dispatch_resilience() -> None:
    fake_session = MagicMock()
    dispatcher = JobDispatcher(
        mode="github_dispatch",
        github_repo="ombhalodiya21/LoamGrid",
        github_token="ghp_test",
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda _req: httpx.Response(503, text="GitHub down"))
        ),
    )

    job = dispatcher.enqueue(fake_session, job_type="system.noop_health", payload={"ping": True})
    fake_session.add.assert_called_once_with(job)
    fake_session.flush.assert_called_once()
    assert job.status == JobStatus.QUEUED

    # Transient GitHub 503 must return False without raising.
    assert dispatcher.dispatch_after_commit(job) is False


def test_sanitize_download_filename_bounds_quotes_and_fallbacks() -> None:
    assert sanitize_download_filename('evil";\r\nname.geojson') == "evil____name.geojson"
    assert sanitize_download_filename('...";\n.zip') == "loamgrid_export.zip"
    assert sanitize_download_filename('""\n', fallback_key="exports/f/e/bundle.json") == "loamgrid_export.json"
    assert sanitize_download_filename('""\n') == "loamgrid_export.bin"
    long_name = ("x" * 120) + ".geojson"
    sanitized_long = sanitize_download_filename(long_name)
    assert len(sanitized_long) <= 80
    assert sanitized_long.endswith(".geojson")


def test_s3_storage_adapter_forces_path_style_and_omits_acl_for_neon_and_r2(
    caplog: pytest.LogCaptureFixture,
) -> None:
    real_adapter = S3StorageAdapter(
        internal_endpoint_url="https://example-storage.neon.tech",
        public_endpoint_url="https://example-storage.neon.tech",
        region="auto",
        bucket="loamgrid-prod",
        access_key_id="k",
        secret_access_key="s",
        cors_allow_origins=["https://loamgrid-web.workers.dev"],
    )
    assert real_adapter._internal_client.meta.config.signature_version == "s3v4"
    assert real_adapter._internal_client.meta.config.s3["addressing_style"] == "path"
    assert real_adapter._signing_client.meta.config.signature_version == "s3v4"
    assert real_adapter._signing_client.meta.config.s3["addressing_style"] == "path"

    internal_client = MagicMock()
    signing_client = MagicMock()
    internal_client.head_bucket.return_value = {}
    internal_client.put_bucket_cors.side_effect = ClientError(
        {
            "Error": {"Code": "NotImplemented", "Message": "CORS managed in console"},
            "ResponseMetadata": {"HTTPStatusCode": 501},
        },
        "PutBucketCors",
    )
    signing_client.generate_presigned_url.return_value = (
        "https://example-storage.neon.tech/loamgrid-prod/obj.webp?X-Amz-Signature=abc"
    )

    scoped_adapter = S3StorageAdapter(
        internal_endpoint_url="https://example-storage.neon.tech",
        public_endpoint_url="https://example-storage.neon.tech",
        region="auto",
        bucket="loamgrid-prod",
        access_key_id="k",
        secret_access_key="s",
        cors_allow_origins=["https://loamgrid-web.workers.dev"],
        internal_client=internal_client,
        signing_client=signing_client,
    )

    with caplog.at_level(logging.WARNING):
        health = scoped_adapter.health_check()

    assert health.healthy is True
    internal_client.head_bucket.assert_called_once_with(Bucket="loamgrid-prod")
    internal_client.create_bucket.assert_not_called()
    assert "Unable to apply S3 bucket CORS" in caplog.text

    scoped_adapter.put_bytes("exports/test.json", b"{}", content_type="application/json")
    put_kwargs = internal_client.put_object.call_args.kwargs
    assert "ACL" not in put_kwargs
    assert put_kwargs == {
        "Bucket": "loamgrid-prod",
        "Key": "exports/test.json",
        "Body": b"{}",
        "ContentType": "application/json",
    }

    presigned_put = scoped_adapter.presign_put("uploads/test.webp", content_type="image/webp")
    assert "/loamgrid-prod/obj.webp" in presigned_put
    presign_params = signing_client.generate_presigned_url.call_args.kwargs["Params"]
    assert "ACL" not in presign_params
