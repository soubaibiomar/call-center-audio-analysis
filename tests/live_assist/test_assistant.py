"""Broker-level assistance scheduling: stable triggers, rate limit, cancel and privacy."""

import asyncio
import threading
import time
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from services.api.auth import Principal
from services.streaming.assistant import nearest_rank
from services.streaming.broker import LiveBroker
from services.streaming.contracts import LivePeer, TranscriptRevision
from services.streaming.settings import LiveSettings
from src.agents.live_assist import AssistDraft, LiveAssistGraph

TENANT = str(uuid4())
AGENT, CUSTOMER = str(uuid4()), str(uuid4())


class Policy:
    def answer(self, query):
        raise AssertionError("graph replaced in these scheduling tests")


class Graph(LiveAssistGraph):
    """Real graph class with a controllable ``run`` for scheduling assertions."""

    def __init__(self, delay=0.0, gate=None, fail=False):
        super().__init__(Policy())
        self.delay, self.gate, self.fail, self.seen = delay, gate, fail, []

    def run(self, turns):
        self.seen.append(list(turns))
        if self.gate is not None:
            self.gate.wait(5)
        time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("private model diagnostic")
        return AssistDraft(status="ready", text="Offer a delivery ticket.", total_ms=12.5)


def broker(graph, interval=2.0, timeout=5.0):
    settings = LiveSettings(
        enabled=True,
        origins=("http://127.0.0.1:8788",),
        assist_enabled=True,
        assist_min_interval_seconds=interval,
        assist_timeout_seconds=timeout,
    )
    live = LiveBroker(settings, asr=object(), assist=lambda identity: graph)
    me = LivePeer(user_id=UUID(AGENT), display_name="Agent")
    peer = LivePeer(user_id=UUID(CUSTOMER), display_name="Customer")
    view = live.create(Principal(TENANT, AGENT, "agent"), me, peer)
    room = live.rooms[str(view.id)]
    for p in room.participants.values():
        p.microphone, p.analysis, p.media_state = True, True, "connected"
        p.queue = asyncio.Queue(maxsize=32)
    live.reset_capture(room)
    return live, room


def final(text, state="final"):
    return TranscriptRevision(
        utterance_id=uuid4(),
        revision=1,
        state=state,
        text=text,
        start_seconds=0,
        end_seconds=1,
        agreed_prefix_words=0,
        reason="silence" if state == "final" else "partial",
        timing="word",
        window_start_seconds=0,
        window_end_seconds=1,
        ready_to_event_ms=1,
        inference_ms=1,
    )


def drain(queue):
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    return [e.assist for e in events if e.type == "assist"]


async def settle(live, room):
    sub = live.assistant.rooms[room.id].subscribers[AGENT]
    if sub.task is not None:
        await asyncio.gather(sub.task, return_exceptions=True)


@pytest.mark.asyncio
async def test_only_final_customer_turns_trigger_private_suggestions():
    graph = Graph()
    live, room = broker(graph)
    identity = Principal(TENANT, AGENT, "agent")
    assert live.assistant.toggle(room, identity, True, room.revision) is True
    live.assistant.observe(room, CUSTOMER, final("my parcel is la", "provisional"), room.revision)
    live.assistant.observe(room, AGENT, final("How can I help?"), room.revision)
    assert graph.seen == []
    live.assistant.observe(room, CUSTOMER, final("My parcel is late."), room.revision)
    await settle(live, room)
    mine = drain(room.participants[AGENT].queue)
    assert [s.state for s in mine] == ["pending", "ready"]
    assert mine[1].delivery == "agent_only" and mine[1].auto_send is False
    assert drain(room.participants[CUSTOMER].queue) == []
    turns = graph.seen[0]
    assert [(t.speaker, t.text) for t in turns] == [
        ("agent", "How can I help?"),
        ("customer", "My parcel is late."),
    ]


@pytest.mark.asyncio
async def test_rate_limit_and_single_flight():
    gate = threading.Event()
    graph = Graph(gate=gate)
    live, room = broker(graph, interval=2.0)
    live.assistant.toggle(room, Principal(TENANT, AGENT, "agent"), True, room.revision)
    live.assistant.observe(room, CUSTOMER, final("First question."), room.revision)
    live.assistant.observe(room, CUSTOMER, final("Second question."), room.revision)
    gate.set()
    await settle(live, room)
    live.assistant.observe(room, CUSTOMER, final("Third question."), room.revision)
    states = [(s.state, s.reason) for s in drain(room.participants[AGENT].queue)]
    assert states[0][0] == "pending"
    assert states[1] == ("rate_limited", "A suggestion is already being prepared")
    assert states[2][0] == "ready"
    assert states[3] == ("rate_limited", "Suggestions are rate-limited")
    assert len(graph.seen) == 1
    metrics = live.assistant.snapshot(TENANT)
    assert (metrics.requested, metrics.ready, metrics.rate_limited) == (1, 1, 2)


@pytest.mark.asyncio
async def test_explicit_cancel_and_consent_change_discard_in_flight_results():
    gate = threading.Event()
    graph = Graph(gate=gate)
    live, room = broker(graph, interval=2.0)
    identity = Principal(TENANT, AGENT, "agent")
    live.assistant.toggle(room, identity, True, room.revision)
    live.assistant.observe(room, CUSTOMER, final("Question one."), room.revision)
    await asyncio.sleep(0.05)
    assert live.assistant.cancel(room, identity) == 1
    assert live.assistant.cancel(room, identity) == 0
    gate.set()
    await asyncio.sleep(0.2)
    states = [s.state for s in drain(room.participants[AGENT].queue)]
    assert states == ["pending", "cancelled"]

    gate.clear()
    sub = live.assistant.rooms[room.id].subscribers[AGENT]
    sub.last_started = float("-inf")
    live.assistant.observe(room, CUSTOMER, final("Question two."), room.revision)
    await asyncio.sleep(0.05)
    live.reset_capture(room)  # consent epoch changes while the model is still running
    gate.set()
    await asyncio.sleep(0.2)
    assert [s.state for s in drain(room.participants[AGENT].queue)] == ["pending"]
    assert len(live.assistant.rooms[room.id].turns) == 0
    assert live.assistant.snapshot(TENANT).cancelled == 2


@pytest.mark.asyncio
async def test_timeout_failure_and_end_cleanup():
    live, room = broker(Graph(delay=1.5), timeout=1.0)
    identity = Principal(TENANT, AGENT, "agent")
    live.assistant.toggle(room, identity, True, room.revision)
    live.assistant.observe(room, CUSTOMER, final("Slow question."), room.revision)
    queue = room.participants[AGENT].queue
    await settle(live, room)
    assert [(s.state, s.reason) for s in drain(queue)][-1] == ("failed", "Suggestion timed out")
    live.end(room, "ended")
    assert room.id not in live.assistant.rooms
    await live.close()


@pytest.mark.asyncio
async def test_toggle_requires_current_two_party_consent_and_scope():
    live, room = broker(Graph())
    identity = Principal(TENANT, AGENT, "agent")
    with pytest.raises(HTTPException) as stale:
        live.assistant.toggle(room, identity, True, room.revision - 1)
    assert stale.value.status_code == 409
    room.participants[CUSTOMER].analysis = False
    with pytest.raises(HTTPException) as denied:
        live.assistant.toggle(room, identity, True, room.revision)
    assert denied.value.status_code == 403
    assert live.assistant.toggle(room, identity, False, room.revision) is False
    unavailable = LiveBroker(live.settings, asr=object(), assist=lambda identity: None)
    view = unavailable.create(
        identity,
        LivePeer(user_id=UUID(AGENT), display_name="A"),
        LivePeer(user_id=UUID(CUSTOMER), display_name="C"),
    )
    other = unavailable.rooms[str(view.id)]
    for p in other.participants.values():
        p.microphone, p.analysis, p.media_state = True, True, "connected"
        p.queue = asyncio.Queue()
    with pytest.raises(HTTPException) as missing:
        unavailable.assistant.toggle(other, identity, True, other.revision)
    assert missing.value.status_code == 503


def test_assistance_is_absent_unless_explicitly_enabled():
    settings = LiveSettings(enabled=True, origins=("http://127.0.0.1:8788",))
    assert LiveBroker(settings, None, assist=lambda identity: None).assistant is None
    with pytest.raises(ValueError):
        LiveSettings(assist_min_interval_seconds=0.5)


def test_nearest_rank_percentile():
    assert nearest_rank([], 95) is None
    assert nearest_rank([5.0], 95) == 5.0
    assert nearest_rank([float(v) for v in range(1, 101)], 95) == 95.0
    assert nearest_rank([float(v) for v in range(1, 21)], 95) == 19.0
