"""Private S3 objects with optional AES-256-GCM envelope encryption and explicit deletion."""

import base64
import hashlib
import io
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from services.workers.settings import QueueSettings
from src.security.backup_crypto import BackupError, decrypt_stream, encrypt_stream, load_key

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

ENCRYPTION_TAG = "aes256gcm-v1"


class IntegrityError(RuntimeError):
    pass


class AudioStore:
    def __init__(self, settings: QueueSettings) -> None:
        self.bucket = settings.bucket
        self._key_file = settings.audio_encryption_key_file
        self._encryption_key: bytes | None = None
        if self._key_file:
            try:
                self._encryption_key = load_key(Path(self._key_file))
            except (OSError, ValueError, BackupError) as error:
                raise IntegrityError("Audio encryption key could not be loaded") from error
        self.client: S3Client = boto3.client(
            "s3",
            endpoint_url=settings.endpoint_url,
            aws_access_key_id=settings.access_key,
            aws_secret_access_key=settings.secret_key,
            region_name=settings.region,
            config=Config(
                signature_version="s3v4",
                connect_timeout=3,
                read_timeout=30,
                retries={"max_attempts": 2},
                s3={"addressing_style": "path"},
            ),
        )

    @staticmethod
    def key(tenant: str, job: str) -> str:
        return f"tenants/{UUID(tenant)}/jobs/{UUID(job)}/audio"

    def put(self, tenant: str, job: str, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        metadata = {"sha256": digest}
        payload = data
        if self._encryption_key is not None:
            buf = io.BytesIO()
            encrypt_stream(io.BytesIO(data), buf, self._encryption_key)
            payload = buf.getvalue()
            metadata["encrypted"] = ENCRYPTION_TAG
        self.client.put_object(
            Bucket=self.bucket,
            Key=self.key(tenant, job),
            Body=payload,
            ContentType="application/octet-stream",
            ContentMD5=base64.b64encode(
                hashlib.md5(payload, usedforsecurity=False).digest()
            ).decode(),
            Metadata=metadata,
        )
        head = self.client.head_object(Bucket=self.bucket, Key=self.key(tenant, job))
        head_meta = head.get("Metadata", {})
        if head["ContentLength"] != len(payload) or head_meta.get("sha256") != digest:
            raise IntegrityError("Object verification failed")
        if self._encryption_key is not None and head_meta.get("encrypted") != ENCRYPTION_TAG:
            raise IntegrityError("Object encryption verification failed")
        return digest

    def get(self, tenant: str, job: str, digest: str, size: int) -> bytes:
        if not 0 < size <= 50 * 1024 * 1024:
            raise IntegrityError("Invalid stored audio size")
        response = self.client.get_object(Bucket=self.bucket, Key=self.key(tenant, job))
        meta = response.get("Metadata", {})
        encrypted = meta.get("encrypted")
        # Allow bounded framing overhead when envelope-encrypted (1 MiB chunks).
        max_read = size + 1 + (65536 if encrypted == ENCRYPTION_TAG else 0)
        body = response["Body"]
        try:
            raw = body.read(max_read)
        finally:
            body.close()
        if encrypted == ENCRYPTION_TAG:
            if self._encryption_key is None:
                raise IntegrityError("Encrypted audio requires AUDIO_ENCRYPTION_KEY_FILE")
            plain = io.BytesIO()
            try:
                decrypt_stream(io.BytesIO(raw), plain, self._encryption_key)
            except BackupError as error:
                raise IntegrityError("Audio decryption failed") from error
            data = plain.getvalue()
        elif encrypted:
            raise IntegrityError("Unsupported audio encryption format")
        else:
            data = raw
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise IntegrityError("Audio checksum mismatch")
        return data

    def delete(self, tenant: str, job: str) -> bool:
        """Delete a tenant-scoped object; return False only when already absent."""
        object_key = self.key(tenant, job)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except ClientError as error:
            code = str(error.response.get("Error", {}).get("Code", ""))
            if code in {"NoSuchKey", "404"}:
                return False
            raise
        return True
