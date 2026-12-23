"""AudioStore AES-256-GCM envelope encryption, delete errors, and cascading call erasure."""

from __future__ import annotations

import hashlib
import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from services.api.db.models import Call, CoachingEvalItem
from services.api.db.repository import erase_call, expire_calls_detailed
from services.workers.settings import QueueSettings
from services.workers.storage import ENCRYPTION_TAG, AudioStore, IntegrityError
from src.security.backup_crypto import new_key


def _settings(key_file: Path | None = None) -> QueueSettings:
    return QueueSettings(
        redis_url="redis://127.0.0.1:6379/0",
        endpoint_url="http://127.0.0.1:9000",
        access_key="ak-test",
        secret_key="sk-test",  # pragma: allowlist secret
        bucket="project28-audio",
        tenants=(str(uuid4()),),
        audio_encryption_key_file=str(key_file) if key_file else None,
    )


def _memory_store(key_file: Path | None = None) -> tuple[AudioStore, dict[str, tuple[bytes, dict]]]:
    store = AudioStore(_settings(key_file))
    objects: dict[str, tuple[bytes, dict]] = {}
    client = MagicMock()

    def put_object(Bucket, Key, Body, ContentType, ContentMD5, Metadata):  # noqa: N803
        objects[Key] = (Body, dict(Metadata))

    def head_object(Bucket, Key):  # noqa: N803
        body, meta = objects[Key]
        return {"ContentLength": len(body), "Metadata": dict(meta)}

    def get_object(Bucket, Key):  # noqa: N803
        body, meta = objects[Key]
        return {"Body": io.BytesIO(body), "Metadata": dict(meta)}

    def delete_object(Bucket, Key):  # noqa: N803
        objects.pop(Key, None)

    client.put_object.side_effect = put_object
    client.head_object.side_effect = head_object
    client.get_object.side_effect = get_object
    client.delete_object.side_effect = delete_object
    store.client = client
    return store, objects


def test_audio_store_key_file_is_hidden_from_repr(tmp_path):
    key_path = tmp_path / "secret-audio.key"
    settings = _settings(key_path)
    assert str(key_path) not in repr(settings)


def test_audio_store_encrypts_decrypts_and_fails_closed(tmp_path):
    key_a = tmp_path / "a.key"
    key_b = tmp_path / "b.key"
    new_key(key_a)
    new_key(key_b)
    tenant, job = str(uuid4()), str(uuid4())
    payload = b"RIFF" + b"secret-call-audio-" * 100
    digest = hashlib.sha256(payload).hexdigest()

    store_a, objects = _memory_store(key_a)
    assert store_a.put(tenant, job, payload) == digest
    stored_bytes, stored_meta = objects[AudioStore.key(tenant, job)]
    assert stored_meta["encrypted"] == ENCRYPTION_TAG
    assert payload not in stored_bytes  # ciphertext at rest
    assert store_a.get(tenant, job, digest, len(payload)) == payload

    # Missing key fails closed.
    no_key_store = AudioStore(_settings(None))
    no_key_store.client = store_a.client
    with pytest.raises(IntegrityError, match="requires AUDIO_ENCRYPTION_KEY_FILE"):
        no_key_store.get(tenant, job, digest, len(payload))

    # Wrong key fails closed.
    wrong_key_store = AudioStore(_settings(key_b))
    wrong_key_store.client = store_a.client
    with pytest.raises(IntegrityError, match="decryption failed"):
        wrong_key_store.get(tenant, job, digest, len(payload))

    # Delete removes object.
    assert store_a.delete(tenant, job) is True
    assert AudioStore.key(tenant, job) not in objects


def test_audio_store_delete_handles_missing_and_surfaces_errors():
    store, _ = _memory_store()
    tenant, job = str(uuid4()), str(uuid4())
    store.client.delete_object.side_effect = ClientError(
        {"Error": {"Code": "NoSuchKey", "Message": "missing"}}, "DeleteObject"
    )
    assert store.delete(tenant, job) is False

    store.client.delete_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}}, "DeleteObject"
    )
    with pytest.raises(ClientError):
        store.delete(tenant, job)


def test_expire_calls_detailed_reports_storage_failure():
    tenant = str(uuid4())
    call_id = str(uuid4())
    job_id = str(uuid4())
    call = SimpleNamespace(id=call_id, legacy_call_id=call_id)

    session = MagicMock()
    session.scalars.side_effect = [[call], [job_id]]
    session.scalar.return_value = 1

    failing_storage = MagicMock()
    failing_storage.delete.side_effect = RuntimeError("s3 down")

    res = expire_calls_detailed(
        session,
        tenant,
        before=datetime.now(UTC) + timedelta(days=1),
        apply=True,
        storage=failing_storage,
    )
    assert res.deleted_call_ids == [call_id]
    assert res.scrubbed_eval_items == 1
    assert res.failed_objects == [f"tenants/{tenant}/jobs/{job_id}/audio"]


def test_erase_call_scrubs_coaching_eval_and_keeps_audit_metadata():
    tenant = str(uuid4())
    call_id = str(uuid4())
    call = SimpleNamespace(id=call_id, legacy_call_id=call_id)

    session = MagicMock()
    session.scalars.return_value = []
    session.scalar.return_value = 2

    res = erase_call(session, tenant, call, storage=None)
    assert res.deleted_call_ids == [call_id]
    assert res.scrubbed_eval_items == 2
    assert session.execute.called
    # Ensure CoachingEvalItem model carries nullable erased_at for audit metadata.
    assert "erased_at" in CoachingEvalItem.__table__.columns
    assert Call.__table__.columns["legal_hold"] is not None
