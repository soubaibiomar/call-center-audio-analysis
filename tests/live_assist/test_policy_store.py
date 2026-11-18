"""Actual pgvector retrieval: suggestions cite ingested, ACL-permitted policies only."""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from services.knowledge.grounding import RankedPolicyService
from services.knowledge.store import KnowledgeStore
from src.agents.live_assist import ContextTurn, LiveAssistGraph
from tests.live_assist.fixtures import chunks_for, documents, embed

REVISION = "hashing-test-double-v1"


@pytest.fixture
def store():
    path = os.getenv("PROJECT28_KNOWLEDGE_TEST_URL_FILE")
    if not path:
        pytest.skip("Configure isolated knowledge pgvector test URL")
    with psycopg.connect(
        Path(path).read_text().strip(), autocommit=True, connect_timeout=10
    ) as connection:
        assert connection.info.dbname == "knowledge_test"
        knowledge = KnowledgeStore(connection)
        knowledge.initialize()
        yield knowledge


def test_pgvector_scored_retrieval_cites_actual_ingested_policy(store):
    tenant = uuid4()
    docs = documents(tenant)
    chunks = chunks_for(docs)
    for name, doc in docs.items():
        store.replace(doc, [chunks[name]], embed([chunks[name].text]), REVISION)
    # Same wording in another department and in an expired version must never be cited.
    hidden = documents(tenant, department="billing")["delivery"]
    hidden_chunk = chunks_for({"delivery": hidden})["delivery"]
    store.replace(hidden, [hidden_chunk], embed([hidden_chunk.text]), REVISION)

    scored = store.search_scored(
        embed(["late parcel delivery"])[0],
        tenant_id=tenant,
        department="support",
        role="agent",
        revision=REVISION,
        limit=3,
    )
    assert scored[0][0].citation_id == chunks["delivery"].citation_id
    assert scored[0][1] > scored[1][1] and -1 <= scored[-1][1] <= 1

    service = RankedPolicyService.from_store(
        store, embed, revision=REVISION, tenant_id=tenant, department="support", role="agent"
    )
    graph = LiveAssistGraph(service)

    def ask(text):
        return graph.run([ContextTurn(speaker="customer", text=text, utterance_id="u1")])

    delivery = ask("My parcel delivery is late, the tracking has not moved.")
    assert delivery.status == "ready"
    assert delivery.evidence.source_id == chunks["delivery"].citation_id
    assert delivery.evidence.source == "synthetic-delivery-policy.md"
    duplicate = ask("J'ai reçu une facture en double ce mois-ci.")
    assert duplicate.evidence.source_id == chunks["facturation"].citation_id
    assert ask("What is the capital of Australia?").status == "abstained"

    store.delete(tenant, docs["delivery"].id)
    after = ask("My parcel delivery is late, the tracking has not moved.")
    assert after.status == "abstained" or after.evidence.source_id != hidden_chunk.citation_id
    assert after.evidence is None or after.evidence.source_id != chunks["delivery"].citation_id
    for doc in [*docs.values(), hidden]:
        store.delete(tenant, doc.id)
    assert (
        store.search_scored(
            embed(["late parcel"])[0],
            tenant_id=tenant,
            department="support",
            role="agent",
            revision=REVISION,
        )
        == []
    )
