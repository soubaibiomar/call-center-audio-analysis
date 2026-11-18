"""Reuse real signed identities and isolated PostgreSQL fixtures for assistance tests."""

from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from services.api.app import create_app
from services.knowledge.grounding import RankedPolicyService
from services.streaming.settings import LiveSettings
from src.agents.live_assist import LiveAssistGraph
from tests.api.test_api import api as api
from tests.api.test_api import keys as keys
from tests.live_assist.fixtures import MemoryStore, chunks_for, documents
from tests.streaming.test_transport import ORIGIN, Recorder


@pytest.fixture
def assisted(api):  # noqa: F811 - pytest fixture injection
    """Live app with assistance on; policies are synthetic and scoped to the test tenant."""
    asr = Recorder()
    scopes: dict[str, dict] = {}

    def factory(identity):
        tenant = UUID(identity.tenant_id)
        if identity.tenant_id not in scopes:
            scopes[identity.tenant_id] = chunks_for(documents(tenant))
        memory = MemoryStore(list(scopes[identity.tenant_id].values()))
        service = RankedPolicyService(
            memory.retriever(tenant, "support", identity.role),
            tenant_id=tenant,
            department="support",
            role=identity.role,
        )
        return LiveAssistGraph(service)

    settings = api[0].app.user_middleware[0].kwargs["auth"].settings
    app = create_app(
        settings,
        api[7],
        live_settings=LiveSettings(
            enabled=True,
            origins=(ORIGIN,),
            assist_enabled=True,
            assist_min_interval_seconds=30,
        ),
        live_asr=asr,
        live_assist=factory,
    )
    with TestClient(app) as client:
        yield client, api[1], app.state.live_broker, asr, api, scopes
