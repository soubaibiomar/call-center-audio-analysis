"""Opt-in grounded live assistance attached to the ephemeral call broker (STEP_27).

Boundaries kept by this module:

* Triggers only on *final* transcript revisions spoken by the other participant; provisional
  text never reaches retrieval or a model.
* One suggestion in flight per subscriber, a minimum interval between suggestions and one
  global generation slot, so a laptop CPU/GPU is never asked for parallel inference.
* Cancellation (explicit, consent change, disable, call end) invalidates the in-flight token;
  a worker thread that is already inside a model call may finish but can no longer publish.
* Suggestions are delivered only to the subscriber's own socket queue. There is no code path
  that sends text to the other participant, a customer channel or any tool.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from fastapi import HTTPException

from services.api.auth import Principal
from services.streaming.contracts import (
    AssistCitation,
    AssistFeedback,
    AssistMetrics,
    AssistSuggestion,
    LiveEvent,
    TranscriptRevision,
)
from services.streaming.settings import LiveSettings
from src.agents.live_assist import AssistDraft, ContextTurn, LiveAssistGraph

if TYPE_CHECKING:
    from services.streaming.broker import LiveBroker, Room

AssistFactory = Callable[[Principal], LiveAssistGraph | None]
MAX_ROOM_TURNS = 12
MAX_DELIVERED_IDS = 20


@dataclass
class Subscriber:
    identity: Principal
    graph: LiveAssistGraph
    enabled: bool = True
    task: asyncio.Task[None] | None = None
    token: int = 0
    last_started: float = float("-inf")
    delivered: deque[UUID] = field(default_factory=lambda: deque(maxlen=MAX_DELIVERED_IDS))
    feedback: set[tuple[UUID, str]] = field(default_factory=set)


@dataclass
class RoomAssist:
    turns: deque[tuple[str, str, str]] = field(default_factory=lambda: deque(maxlen=MAX_ROOM_TURNS))
    subscribers: dict[str, Subscriber] = field(default_factory=dict)


@dataclass
class TenantMetrics:
    counts: dict[str, int] = field(default_factory=dict)
    latency: deque[float] = field(default_factory=lambda: deque(maxlen=512))
    prompt_tokens_max: int = 0

    def add(self, key: str) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1


def nearest_rank(values: list[float], percentile: int) -> float | None:
    """Nearest-rank percentile with integer arithmetic (no float ceil artefacts)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, -(-percentile * len(ordered) // 100))
    return round(ordered[rank - 1], 3)


class LiveAssistant:
    def __init__(self, broker: LiveBroker, factory: AssistFactory, settings: LiveSettings) -> None:
        self.broker = broker
        self.factory = factory
        self.settings = settings
        self.rooms: dict[str, RoomAssist] = {}
        self.metrics: dict[str, TenantMetrics] = {}
        self.slot = asyncio.Semaphore(1)

    # ----------------------------------------------------------------- subscriptions
    def toggle(self, room: Room, identity: Principal, enabled: bool, revision: int) -> bool:
        state = self.rooms.setdefault(room.id, RoomAssist())
        current = state.subscribers.get(identity.user_id)
        if not enabled:
            if current is not None:
                self._cancel(room, current, "Assistance turned off", notify=False)
                current.enabled = False
            return False
        if not self.broker.allowed(room):
            raise HTTPException(403)
        if revision != room.revision:
            raise HTTPException(409)
        if current is None:
            graph = self.factory(identity)
            if graph is None:
                raise HTTPException(503)
            state.subscribers[identity.user_id] = Subscriber(identity, graph)
        else:
            current.enabled = True
        return True

    # ----------------------------------------------------------------- triggering
    def observe(self, room: Room, speaker: str, update: TranscriptRevision, revision: int) -> None:
        """Called by the broker after a redacted revision was broadcast."""
        if update.state != "final" or not update.text.strip():
            return
        state = self.rooms.get(room.id)
        if state is None:
            return
        state.turns.append((speaker, update.text, str(update.utterance_id)))
        for user_id, sub in state.subscribers.items():
            if sub.enabled and user_id != speaker:
                self._trigger(room, state, user_id, sub, update.utterance_id, revision)

    def _trigger(
        self,
        room: Room,
        state: RoomAssist,
        user_id: str,
        sub: Subscriber,
        utterance: UUID,
        revision: int,
    ) -> None:
        metrics = self._metrics(room.tenant)
        if not self.broker.degradation.assist_allowed:
            metrics.add("failed")
            self._deliver(
                room,
                user_id,
                AssistSuggestion(
                    suggestion_id=uuid4(),
                    state="failed",
                    trigger_utterance_id=utterance,
                    reason="Assistance paused to protect live transcription",
                ),
                revision,
            )
            return
        now = time.monotonic()
        busy = sub.task is not None and not sub.task.done()
        wait = self.settings.assist_min_interval_seconds - (now - sub.last_started)
        if busy or wait > 0:
            metrics.add("rate_limited")
            self._deliver(
                room,
                user_id,
                AssistSuggestion(
                    suggestion_id=uuid4(),
                    state="rate_limited",
                    trigger_utterance_id=utterance,
                    reason="A suggestion is already being prepared"
                    if busy
                    else "Suggestions are rate-limited",
                    retry_after_seconds=None if busy else round(max(wait, 0.0), 2),
                ),
                revision,
            )
            return
        metrics.add("requested")
        sub.last_started = now
        sub.token += 1
        suggestion_id = uuid4()
        turns = [
            ContextTurn(
                speaker="agent" if who == user_id else "customer",
                text=text,
                utterance_id=uid,
            )
            for who, text, uid in state.turns
        ]
        self._deliver(
            room,
            user_id,
            AssistSuggestion(
                suggestion_id=suggestion_id,
                state="pending",
                trigger_utterance_id=utterance,
            ),
            revision,
        )
        sub.task = asyncio.create_task(
            self._run(room, user_id, sub, sub.token, revision, turns, suggestion_id, utterance)
        )

    async def _run(
        self,
        room: Room,
        user_id: str,
        sub: Subscriber,
        token: int,
        revision: int,
        turns: list[ContextTurn],
        suggestion_id: UUID,
        utterance: UUID,
    ) -> None:
        metrics = self._metrics(room.tenant)
        started = time.perf_counter()
        try:
            async with self.slot:
                if not self._current(room, user_id, sub, token, revision):
                    return
                graph = sub.graph if self.broker.degradation.llm_allowed else sub.graph.extractive()
                draft = await asyncio.wait_for(
                    asyncio.to_thread(graph.run, turns),
                    timeout=self.settings.assist_timeout_seconds,
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if self._current(room, user_id, sub, token, revision):
                metrics.add("failed")
                self._deliver(
                    room,
                    user_id,
                    AssistSuggestion(
                        suggestion_id=suggestion_id,
                        state="failed",
                        trigger_utterance_id=utterance,
                        reason="Suggestion timed out"
                        if isinstance(exc, TimeoutError)
                        else "Suggestion unavailable",
                    ),
                    revision,
                )
            return
        if not self._current(room, user_id, sub, token, revision):
            return
        suggestion = self._public(draft, suggestion_id, utterance)
        metrics.add(suggestion.state)
        if suggestion.state == "ready" and suggestion.total_ms is not None:
            metrics.latency.append(suggestion.total_ms)
        metrics.prompt_tokens_max = max(metrics.prompt_tokens_max, draft.prompt_token_estimate)
        sub.delivered.append(suggestion_id)
        self._deliver(room, user_id, suggestion, revision)
        telemetry = self.broker.telemetry
        if draft.status == "ready" or draft.retrieval_ms:
            telemetry.record("retrieval", draft.retrieval_ms)
        if draft.status == "ready":
            telemetry.record("generation", draft.generation_ms, generator=draft.generator or "")
        telemetry.record("suggestion_total", (time.perf_counter() - started) * 1000)

    @staticmethod
    def _public(draft: AssistDraft, suggestion_id: UUID, utterance: UUID) -> AssistSuggestion:
        evidence = draft.evidence
        citation = (
            AssistCitation(
                source_id=evidence.source_id,
                passage=evidence.passage[:4000],
                section=evidence.section,
                source=evidence.source,
                effective_date=evidence.effective_date.isoformat()
                if evidence.effective_date
                else None,
                relevance=evidence.relevance,
            )
            if evidence is not None
            else None
        )
        return AssistSuggestion(
            suggestion_id=suggestion_id,
            state="ready" if draft.status == "ready" else "abstained",
            text=draft.text,
            citation=citation,
            risk=draft.risk,
            reason=draft.reason,
            generator=draft.generator,
            trigger_utterance_id=utterance,
            retrieval_ms=draft.retrieval_ms,
            generation_ms=draft.generation_ms,
            total_ms=draft.total_ms,
            prompt_chars=draft.prompt_chars,
            prompt_token_estimate=draft.prompt_token_estimate,
            context_chars=draft.context_chars,
        )

    def _current(self, room: Room, user_id: str, sub: Subscriber, token: int, rev: int) -> bool:
        state = self.rooms.get(room.id)
        return (
            self.broker.rooms.get(room.id) is room
            and room.revision == rev
            and self.broker.allowed(room)
            and state is not None
            and state.subscribers.get(user_id) is sub
            and sub.enabled
            and sub.token == token
        )

    # ----------------------------------------------------------------- cancellation
    def cancel(self, room: Room, identity: Principal) -> int:
        sub = self.rooms.get(room.id, RoomAssist()).subscribers.get(identity.user_id)
        if sub is None:
            return 0
        return self._cancel(room, sub, "Cancelled by agent", notify=True)

    def _cancel(self, room: Room, sub: Subscriber, reason: str, *, notify: bool) -> int:
        sub.token += 1
        running = sub.task is not None and not sub.task.done()
        if running and sub.task is not None:
            sub.task.cancel()
        sub.task = None
        if running:
            self._metrics(room.tenant).add("cancelled")
            if notify:
                self._deliver(
                    room,
                    sub.identity.user_id,
                    AssistSuggestion(suggestion_id=uuid4(), state="cancelled", reason=reason),
                    room.revision,
                )
        return int(running)

    def reset(self, room: Room) -> None:
        """Consent epoch changed: cancel work and forget transcript context."""
        state = self.rooms.get(room.id)
        if state is None:
            return
        for sub in state.subscribers.values():
            self._cancel(room, sub, "Consent changed", notify=False)
        state.turns.clear()

    def drop(self, room: Room) -> None:
        self.reset(room)
        self.rooms.pop(room.id, None)

    async def close(self) -> None:
        tasks = [
            sub.task
            for state in self.rooms.values()
            for sub in state.subscribers.values()
            if sub.task is not None
        ]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.rooms.clear()

    # ----------------------------------------------------------------- feedback/metrics
    def feedback(self, room: Room, identity: Principal, data: AssistFeedback) -> bool:
        sub = self.rooms.get(room.id, RoomAssist()).subscribers.get(identity.user_id)
        if sub is None or data.suggestion_id not in sub.delivered:
            raise HTTPException(404)
        key = (data.suggestion_id, data.action)
        if key in sub.feedback:
            return False
        sub.feedback.add(key)
        metrics = self._metrics(room.tenant)
        if data.action == "rated":
            metrics.add("helpful" if data.helpful else "not_helpful")
        else:
            metrics.add(data.action)
        return True

    def snapshot(self, tenant: str) -> AssistMetrics:
        metrics = self._metrics(tenant)
        samples = list(metrics.latency)
        count = metrics.counts.get
        return AssistMetrics(
            requested=count("requested", 0),
            ready=count("ready", 0),
            abstained=count("abstained", 0),
            rate_limited=count("rate_limited", 0),
            cancelled=count("cancelled", 0),
            failed=count("failed", 0),
            copied=count("copied", 0),
            used=count("used", 0),
            dismissed=count("dismissed", 0),
            helpful=count("helpful", 0),
            not_helpful=count("not_helpful", 0),
            latency_samples=len(samples),
            latency_p50_ms=round(statistics.median(samples), 3) if samples else None,
            latency_p95_ms=nearest_rank(samples, 95),
            prompt_token_estimate_max=metrics.prompt_tokens_max,
        )

    def _metrics(self, tenant: str) -> TenantMetrics:
        return self.metrics.setdefault(tenant, TenantMetrics())

    def _deliver(self, room: Room, user_id: str, suggestion: AssistSuggestion, rev: int) -> None:
        self.broker.deliver(
            room,
            user_id,
            LiveEvent(type="assist", consent_revision=rev, assist=suggestion),
        )


def assist_factory_from_env() -> AssistFactory | None:
    """Local-only wiring from explicit configuration; ``None`` keeps assistance off.

    Requires LIVE_ASSIST_KNOWLEDGE_URL_FILE (pgvector store), LIVE_ASSIST_EMBEDDING_PATH and
    LIVE_ASSIST_EMBEDDING_REVISION (pinned local BGE-M3) and LIVE_ASSIST_DEPARTMENT. Set
    LIVE_ASSIST_DRAFTER=qwen to phrase cited passages with the verified-local Ollama model.
    """
    url_file = os.getenv("LIVE_ASSIST_KNOWLEDGE_URL_FILE", "")
    model_path = os.getenv("LIVE_ASSIST_EMBEDDING_PATH", "")
    revision = os.getenv("LIVE_ASSIST_EMBEDDING_REVISION", "")
    department = os.getenv("LIVE_ASSIST_DEPARTMENT", "")
    if not (url_file and model_path and revision and department):
        return None
    import psycopg

    from services.knowledge.embeddings import BgeM3
    from services.knowledge.grounding import RankedPolicyService
    from services.knowledge.ingestion import Chunk
    from services.knowledge.store import KnowledgeStore
    from src.agents.live_assist import Drafter, ExtractiveDrafter, QwenDrafter
    from src.utils.llm_factory import get_llm

    url = Path(url_file).read_text(encoding="utf-8").strip()
    encoder = BgeM3(Path(model_path), revision)
    drafter: Drafter = (
        QwenDrafter(get_llm("ollama", timeout=15))
        if os.getenv("LIVE_ASSIST_DRAFTER", "extractive") == "qwen"
        else ExtractiveDrafter()
    )

    def factory(identity: Principal) -> LiveAssistGraph | None:
        if identity.role not in {"agent", "supervisor", "admin"}:
            return None
        tenant = UUID(identity.tenant_id)

        def retrieve(query: str) -> list[tuple[Chunk, float]]:
            vector = encoder.encode([query])[0]
            with psycopg.connect(url, autocommit=True) as connection, connection.transaction():
                # Row-level security hides every passage until a tenant is set. `true` makes the
                # setting local to this transaction: it cannot reach another search or room.
                connection.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))
                return KnowledgeStore(connection).search_scored(
                    vector,
                    tenant_id=tenant,
                    department=department,
                    role=identity.role,
                    revision=revision,
                    limit=3,
                )

        policy = RankedPolicyService(
            retrieve, tenant_id=tenant, department=department, role=identity.role
        )
        return LiveAssistGraph(policy, drafter)

    return factory
