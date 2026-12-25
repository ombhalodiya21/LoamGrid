# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ConfigDict

from loamgrid_core.config import Settings

logger = logging.getLogger(__name__)

_VALID_EXT_RE = re.compile(r"\.([A-Za-z0-9]{1,10})$")


def sanitize_download_filename(raw_filename: str, *, fallback_key: str | None = None) -> str:
    """Sanitize a download filename to [A-Za-z0-9._-] (max 80 chars) for Content-Disposition."""
    candidate = raw_filename.strip()
    ext = ""
    ext_match = _VALID_EXT_RE.search(candidate)
    if ext_match is not None:
        ext = f".{ext_match.group(1)}"
        raw_stem = candidate[: ext_match.start()]
    else:
        raw_stem = candidate
        if fallback_key:
            key_match = _VALID_EXT_RE.search(fallback_key.strip())
            if key_match is not None:
                ext = f".{key_match.group(1)}"

    clean_stem = re.sub(r"[^A-Za-z0-9._-]", "_", raw_stem).lstrip("._").rstrip(".")
    if not clean_stem or not clean_stem.strip("._-"):
        clean_stem = "loamgrid_export"

    if not ext and clean_stem == "loamgrid_export":
        ext = ".bin"

    max_stem_len = max(1, 80 - len(ext))
    if len(clean_stem) > max_stem_len:
        clean_stem = clean_stem[:max_stem_len].rstrip(".")
        if not clean_stem or not clean_stem.strip("._-"):
            clean_stem = "loamgrid_export"[:max_stem_len]

    return f"{clean_stem}{ext}"


class StorageHealth(BaseModel):
    """Non-secret storage health check output."""

    model_config = ConfigDict(extra="forbid")

    healthy: bool
    bucket: str
    internal_endpoint: str
    public_endpoint: str
    detail: str


@dataclass(frozen=True, slots=True)
class StoredObjectInfo:
    """Metadata for a stored object returned by StorageAdapter.list_objects."""

    key: str
    byte_size: int
    last_modified: datetime


class StorageAdapter(ABC):
    """Swappable object storage adapter interface (SeaweedFS locally, R2/Neon in cloud)."""

    @abstractmethod
    def ensure_bucket(self) -> None: ...

    @abstractmethod
    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str: ...

    @abstractmethod
    def get_bytes(self, key: str) -> bytes: ...

    @abstractmethod
    def head_object(self, key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes: ...

    @abstractmethod
    def delete_object(self, key: str) -> None: ...

    @abstractmethod
    def list_objects(self, prefix: str = "") -> list[StoredObjectInfo]: ...

    @abstractmethod
    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str: ...

    @abstractmethod
    def presign_get(
        self,
        key: str,
        expires_in: int = 300,
        download_filename: str | None = None,
    ) -> str: ...

    @abstractmethod
    def health_check(self) -> StorageHealth: ...


class S3StorageAdapter(StorageAdapter):
    """Dual-client S3v4 adapter separating internal I/O from public presigned URL signing."""

    def __init__(
        self,
        *,
        internal_endpoint_url: str,
        public_endpoint_url: str,
        region: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        force_path_style: bool = True,
        cors_allow_origins: list[str] | None = None,
        internal_client: Any | None = None,
        signing_client: Any | None = None,
    ) -> None:
        self.internal_endpoint_url = internal_endpoint_url.rstrip("/")
        self.public_endpoint_url = public_endpoint_url.rstrip("/")
        self.region = region
        self.bucket = bucket
        self.force_path_style = force_path_style
        self.cors_allow_origins = list(cors_allow_origins or [])

        s3_cfg = Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if force_path_style else "auto"},
            retries={"max_attempts": 2, "mode": "standard"},
        )

        self._internal_client = internal_client or boto3.client(
            "s3",
            endpoint_url=self.internal_endpoint_url,
            region_name=self.region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=s3_cfg,
        )
        self._signing_client = signing_client or boto3.client(
            "s3",
            endpoint_url=self.public_endpoint_url,
            region_name=self.region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=s3_cfg,
        )

    def ensure_bucket(self) -> None:
        """Ensure target S3 bucket exists and apply browser CORS when permitted."""
        try:
            self._internal_client.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchBucket", "NotFound"} or status == 404:
                kwargs: dict[str, Any] = {"Bucket": self.bucket}
                if self.region and self.region not in {"us-east-1", "auto"}:
                    kwargs["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
                try:
                    self._internal_client.create_bucket(**kwargs)
                except ClientError as create_exc:
                    create_code = str(create_exc.response.get("Error", {}).get("Code", ""))
                    if create_code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                        raise
            else:
                raise

        if self.cors_allow_origins:
            try:
                self._internal_client.put_bucket_cors(
                    Bucket=self.bucket,
                    CORSConfiguration={
                        "CORSRules": [
                            {
                                "AllowedHeaders": ["*"],
                                "AllowedMethods": ["GET", "PUT", "HEAD"],
                                "AllowedOrigins": self.cors_allow_origins,
                                "ExposeHeaders": ["ETag"],
                                "MaxAgeSeconds": 3600,
                            }
                        ]
                    },
                )
            except (ClientError, BotoCoreError) as exc:
                logger.warning(
                    "Unable to apply S3 bucket CORS for %r (%s); "
                    "assuming bucket CORS is managed externally in Neon/R2 console.",
                    self.bucket,
                    type(exc).__name__,
                )

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        self._internal_client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def get_bytes(self, key: str) -> bytes:
        response = self._internal_client.get_object(Bucket=self.bucket, Key=key)
        body = response["Body"]
        return bytes(body.read())

    def head_object(self, key: str) -> dict[str, Any] | None:
        """Fetch object metadata without downloading payload; return None when 404."""
        try:
            response = self._internal_client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
                return None
            raise
        return {
            "content_length": int(response.get("ContentLength") or 0),
            "content_type": str(response.get("ContentType") or ""),
            "etag": str(response.get("ETag") or "").strip('"'),
        }

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        """Read only the first num_bytes of an object for lightweight header sniffing."""
        if num_bytes <= 0:
            return b""
        try:
            response = self._internal_client.get_object(
                Bucket=self.bucket,
                Key=key,
                Range=f"bytes=0-{num_bytes - 1}",
            )
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"InvalidRange"} or status == 416:
                return b""
            raise
        body = response["Body"]
        return bytes(body.read())[:num_bytes]

    def delete_object(self, key: str) -> None:
        self._internal_client.delete_object(Bucket=self.bucket, Key=key)

    def list_objects(self, prefix: str = "") -> list[StoredObjectInfo]:
        """List objects under prefix using paginated S3 ListObjectsV2."""
        paginator = self._internal_client.get_paginator("list_objects_v2")
        items: list[StoredObjectInfo] = []
        kwargs: dict[str, Any] = {"Bucket": self.bucket}
        if prefix:
            kwargs["Prefix"] = prefix
        for page in paginator.paginate(**kwargs):
            for obj in page.get("Contents", []) or []:
                key = str(obj.get("Key") or "")
                if not key:
                    continue
                raw_dt = obj.get("LastModified")
                if isinstance(raw_dt, datetime):
                    last_modified = (
                        raw_dt.replace(tzinfo=UTC)
                        if raw_dt.tzinfo is None
                        else raw_dt.astimezone(UTC)
                    )
                else:
                    last_modified = datetime.now(UTC)
                items.append(
                    StoredObjectInfo(
                        key=key,
                        byte_size=int(obj.get("Size") or 0),
                        last_modified=last_modified,
                    )
                )
        return items

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        # max_bytes is verified on finalize via head_object so browser PUTs stay header-clean
        # without requiring Content-Length signing or unsupported x-amz-acl parameters.
        _ = max_bytes
        return str(
            self._signing_client.generate_presigned_url(
                ClientMethod="put_object",
                Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
                ExpiresIn=expires_in,
            )
        )

    def presign_get(
        self,
        key: str,
        expires_in: int = 300,
        download_filename: str | None = None,
    ) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
        if download_filename is not None:
            safe_name = sanitize_download_filename(download_filename, fallback_key=key)
            params["ResponseContentDisposition"] = f'attachment; filename="{safe_name}"'
        return str(
            self._signing_client.generate_presigned_url(
                ClientMethod="get_object",
                Params=params,
                ExpiresIn=expires_in,
            )
        )

    def health_check(self) -> StorageHealth:
        try:
            self.ensure_bucket()
            return StorageHealth(
                healthy=True,
                bucket=self.bucket,
                internal_endpoint=self.internal_endpoint_url,
                public_endpoint=self.public_endpoint_url,
                detail="bucket_reachable",
            )
        except (ClientError, BotoCoreError, OSError) as exc:
            return StorageHealth(
                healthy=False,
                bucket=self.bucket,
                internal_endpoint=self.internal_endpoint_url,
                public_endpoint=self.public_endpoint_url,
                detail=f"storage_error:{type(exc).__name__}",
            )


def create_storage_adapter(settings: Settings) -> S3StorageAdapter:
    """Construct the configured S3StorageAdapter from validated settings."""
    return S3StorageAdapter(
        internal_endpoint_url=settings.S3_INTERNAL_ENDPOINT_URL,
        public_endpoint_url=settings.S3_PUBLIC_ENDPOINT_URL,
        region=settings.S3_REGION,
        bucket=settings.S3_BUCKET,
        access_key_id=settings.S3_ACCESS_KEY_ID.get_secret_value(),
        secret_access_key=settings.S3_SECRET_ACCESS_KEY.get_secret_value(),
        force_path_style=settings.S3_FORCE_PATH_STYLE,
        cors_allow_origins=settings.CORS_ALLOW_ORIGINS,
    )
