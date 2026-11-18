"""Synthetic policies and a deterministic lexical embedding test double.

``HashingEmbedder`` is NOT a semantic model: it hashes word stems into a 1024-dimensional
bag-of-words vector so that the real pgvector store, ACL filtering and relevance gating can
be exercised without downloading BGE-M3. Results obtained with it measure the pipeline and
safeguards, not neural retrieval quality.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from services.knowledge.ingestion import Chunk, Document, extract_chunks, permitted

STOP = {
    "the", "and", "for", "you", "your", "are", "was", "with", "that", "this", "can", "will",
    "have", "has", "not", "but", "our", "les", "des", "une", "est", "pour", "que", "qui",
    "dans", "sur", "pas", "vous", "votre", "mon", "mes", "elle", "il", "je", "please", "what",
    "how", "when", "why", "who", "would", "could", "like", "want", "need", "hello", "bonjour",
}  # fmt: skip


def stem(word: str) -> str:
    word = unicodedata.normalize("NFKD", word.lower())
    word = "".join(c for c in word if not unicodedata.combining(c))
    for suffix in ("ements", "ement", "ations", "ation", "ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    for text in texts:
        vector = [0.0] * 1024
        for word in re.findall(r"\w+", text, re.UNICODE):
            if len(word) < 3 or word.lower() in STOP:
                continue
            digest = hashlib.sha256(stem(word).encode()).digest()
            vector[int.from_bytes(digest[:4], "big") % 1024] += 1.0
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            vector[0], norm = 1.0, 1.0
        vectors.append([v / norm for v in vector])
    return vectors


POLICIES: dict[str, str] = {
    "refunds": (
        "# Refund requests\n"
        "Refunds for unused annual plans require supervisor approval before any promise is made. "
        "Explain that a refund request can be opened and a supervisor will review it within "
        "two business days.\n"
    ),
    "delivery": (
        "# Delivery delays\n"
        "When a parcel delivery is late, confirm the tracking number on screen and explain that "
        "late parcels are investigated after five business days. Offer to open a delivery "
        "investigation ticket.\n"
    ),
    "password": (
        "# Account access\n"
        "Never ask a customer to read their password aloud. Direct them to the self-service "
        "reset link sent to the registered email address.\n"
    ),
    "facturation": (
        "# Facture en double\n"
        "Si un client signale une facture en double, vérifiez les deux numéros de facture et "
        "expliquez que le service facturation corrige les doublons sous trois jours ouvrés.\n"
    ),
}


def documents(
    tenant: UUID, *, department: str = "support", now: datetime | None = None
) -> dict[str, Document]:
    now = now or datetime.now(UTC)
    return {
        name: Document(
            id=uuid4(),
            tenant_id=tenant,
            department=department,
            roles=frozenset({"agent", "supervisor"}),
            version=1,
            source=f"synthetic-{name}-policy.md",
            expires_at=now + timedelta(days=30),
            approved=True,
            effective_at=now - timedelta(days=1),
        )
        for name in POLICIES
    }


def chunks_for(docs: dict[str, Document]) -> dict[str, Chunk]:
    return {
        name: extract_chunks(doc, POLICIES[name].encode(), f"{name}.md")[0]
        for name, doc in docs.items()
    }


class MemoryStore:
    """In-process scored retrieval over the same chunks; mirrors KnowledgeStore ACL rules."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.items = [(chunk, embed([chunk.text])[0]) for chunk in chunks]

    def retriever(self, tenant: UUID, department: str, role: str, limit: int = 3):
        def retrieve(query: str) -> list[tuple[Chunk, float]]:
            vector = embed([query])[0]
            now = datetime.now(UTC)
            scored = [
                (chunk, sum(a * b for a, b in zip(vector, stored, strict=True)))
                for chunk, stored in self.items
                if permitted(chunk, tenant, department, role, now)
            ]
            return sorted(scored, key=lambda hit: hit[1], reverse=True)[:limit]

        return retrieve
