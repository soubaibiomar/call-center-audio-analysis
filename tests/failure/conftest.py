"""Fault-injection fixtures: real PostgreSQL, an in-memory audio store, no Redis or MinIO."""

import hashlib
from uuid import UUID

import pytest

from services.api.auth import Principal
from services.workers.settings import QueueSettings
from services.workers.storage import IntegrityError
from tests.api.test_api import api as api
from tests.api.test_api import keys as keys


class MemoryStore:
    """Same contract as ``AudioStore``: verified put, size- and checksum-checked get."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted = 0

    @staticmethod
    def key(tenant: str, job: str) -> str:
        return f"tenants/{UUID(tenant)}/jobs/{UUID(job)}/audio"

    def put(self, tenant: str, job: str, data: bytes) -> str:
        self.objects[self.key(tenant, job)] = bytes(data)
        return hashlib.sha256(data).hexdigest()

    def get(self, tenant: str, job: str, digest: str, size: int) -> bytes:
        data = self.objects[self.key(tenant, job)]
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise IntegrityError("Audio checksum mismatch")
        return data


@pytest.fixture
def memjobs(request):
    context = request.getfixturevalue("api")
    settings = QueueSettings(
        redis_url="redis://127.0.0.1:1/0",
        endpoint_url="http://127.0.0.1:1",
        access_key="unused-in-memory",  # pragma: allowlist secret
        secret_key="unused-in-memory",  # pragma: allowlist secret
        tenants=(context[5],),
        max_attempts=2,
        backoff_seconds=0.01,
        republish_seconds=0.1,
        capacity=3,
    )
    identity = Principal(context[5], context[9]["agent"], "agent")
    return context[7], MemoryStore(), settings, identity
