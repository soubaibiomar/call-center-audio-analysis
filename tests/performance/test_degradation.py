"""GPU OOM: prioritised degradation that never corrupts live session state."""

import asyncio
from uuid import UUID, uuid4

import pytest

from ml.asr.incremental import Word
from services.api.auth import Principal
from services.streaming.asr import LocalWhisper
from services.streaming.broker import LiveBroker
from services.streaming.contracts import LivePeer, TranscriptRevision
from services.streaming.degradation import LADDER, DegradationController, is_gpu_oom
from services.streaming.settings import LiveSettings
from src.agents.live_assist import AssistDraft, ExtractiveDrafter, LiveAssistGraph, QwenDrafter

VOICE = b"\xb8\x0b" * 16000
TENANT, A, B = str(uuid4()), str(uuid4()), str(uuid4())


@pytest.mark.parametrize(
    "error,expected",
    [
        (RuntimeError("CUDA failed with error out of memory"), True),
        (RuntimeError("cuBLAS failed with status CUBLAS_STATUS_ALLOC_FAILED"), True),
        (RuntimeError("cuDNN failed with status CUDNN_STATUS_ALLOC_FAILED"), True),
        (RuntimeError("model requires more system memory (4.2 GiB) ... out of memory"), True),
        (MemoryError("host"), False),
        (ValueError("Expected up to eight seconds"), False),
        (RuntimeError("private inference diagnostic"), False),
    ],
)
def test_gpu_oom_classification(error, expected):
    assert is_gpu_oom(error) is expected


def test_ladder_only_degrades_automatically_and_restores_explicitly():
    state = DegradationController()
    assert state.llm_allowed and state.assist_allowed and state.asr_gpu_allowed
    assert state.degrade_to("asr_cpu", "oom") is True
    assert state.degrade_to("assist_extractive", "later, milder") is False
    assert state.mode == "asr_cpu"
    assert not state.llm_allowed and not state.assist_allowed and not state.asr_gpu_allowed
    state.restore()
    assert state.mode == "full" and [t.mode for t in state.history] == ["asr_cpu", "full"]
    assert LADDER[0] == "full" and LADDER[-1] == "analysis_paused"


class OomOnGpu(LocalWhisper):
    """Real adapter class; the decoder is replaced so CUDA allocation failure is forced."""

    def __init__(self, path, fail=True):
        super().__init__(path, device="cuda")
        self.fail, self.calls = fail, []

    def transcribe_words(self, pcm):
        self.calls.append(self.device)
        if self.device == "cuda" and self.fail:
            raise RuntimeError("CUDA failed with error out of memory")
        seconds = len(pcm) / 32000
        return [Word(0.0, min(0.5, seconds), "parcel"), Word(0.5, min(1.0, seconds), " late")]


def broker(asr, fallback=True):
    settings = LiveSettings(
        enabled=True, origins=("http://127.0.0.1:8788",), asr_cpu_fallback=fallback
    )
    live = LiveBroker(settings, asr)
    view = live.create(
        Principal(TENANT, A, "agent"),
        LivePeer(user_id=UUID(A), display_name="A"),
        LivePeer(user_id=UUID(B), display_name="B"),
    )
    room = live.rooms[str(view.id)]
    for p in room.participants.values():
        p.microphone, p.analysis, p.media_state = True, True, "connected"
        p.queue = asyncio.Queue(maxsize=32)
    live.reset_capture(room)
    return live, room


def events(room, user=A):
    queue = room.participants[user].queue
    out = []
    while not queue.empty():
        out.append(queue.get_nowait())
    return out


@pytest.mark.asyncio
async def test_gpu_oom_moves_asr_to_cpu_and_keeps_session_intact(tmp_path):
    (tmp_path / "model.bin").touch()
    asr = OomOnGpu(str(tmp_path))
    live, room = broker(asr)
    identity = Principal(TENANT, A, "agent")
    revision = room.revision
    for seq in range(2):
        live.audio(room, identity, VOICE, seq, seq * 16000, revision)
    await live.worker
    live.flush(room, identity, revision)
    await live.worker
    seen = events(room)
    notices = [e.code for e in seen if e.type == "notice"]
    revisions = [e.transcript for e in seen if e.type == "transcript"]
    assert notices == ["degraded_asr_cpu"]
    assert asr.calls[:2] == ["cuda", "cpu"] and asr.device == "cpu"
    assert all(r.state != "failed" for r in revisions)
    assert revisions[-1].state == "final" and revisions[-1].text == "parcel late"
    assert len({r.utterance_id for r in revisions}) == 1
    assert [r.revision for r in revisions] == sorted(r.revision for r in revisions)
    assert all(e.emitted_at_unix_ms for e in seen)
    # Session and consent epoch are untouched; the call and analysis continue.
    assert room.id in live.rooms and room.revision == revision and live.allowed(room)
    assert live.degradation.mode == "asr_cpu" and live.degradation.gpu_oom_events == 1
    stats = {s.stage: s for s in live.telemetry.stats()}
    assert stats["partial_asr"].n + stats["stable_asr"].n >= 2 and stats["queue_wait"].n >= 2
    assert stats["final_ready_to_event"].n == 1 and stats["vad"].n == 2
    live.restore_full()
    assert asr.device == "cuda" and live.degradation.mode == "full"
    await live.close()


@pytest.mark.asyncio
async def test_without_cpu_fallback_analysis_pauses_but_call_survives(tmp_path):
    (tmp_path / "model.bin").touch()
    live, room = broker(OomOnGpu(str(tmp_path)), fallback=False)
    identity = Principal(TENANT, A, "agent")
    for seq in range(2):
        live.audio(room, identity, VOICE, seq, seq * 16000, room.revision)
    await live.worker
    seen = events(room)
    assert [e.code for e in seen if e.type == "notice"] == ["gpu_unavailable"]
    assert not any(e.type == "transcript" and e.transcript.state == "failed" for e in seen)
    assert room.id in live.rooms  # WebRTC call keeps going; only analysis is off
    assert all(p.microphone and not p.analysis for p in room.participants.values())
    assert live.work.empty() and live.degradation.mode == "analysis_paused"
    await live.close()


class Policy:
    def answer(self, query):
        raise AssertionError("not used")


class Graph(LiveAssistGraph):
    def __init__(self, drafter):
        super().__init__(Policy(), drafter)

    def run(self, turns):
        return AssistDraft(status="ready", text=self.drafter.name, generator=self.drafter.name)

    def extractive(self):
        # Production LiveAssistGraph.extractive() is asserted separately below.
        return Graph(ExtractiveDrafter())


def final(text):
    return TranscriptRevision(
        utterance_id=uuid4(), revision=1, state="final", text=text, start_seconds=0,
        end_seconds=1, agreed_prefix_words=0, reason="silence", timing="word",
        window_start_seconds=0, window_end_seconds=1, ready_to_event_ms=1, inference_ms=1,
    )  # fmt: skip


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,expected", [("full", "qwen"), ("assist_extractive", "extractive"), ("asr_cpu", None)]
)
async def test_assistance_sheds_llm_then_pauses(mode, expected):
    graph = Graph(QwenDrafter(model=None))
    settings = LiveSettings(
        enabled=True, origins=("http://127.0.0.1:8788",), assist_enabled=True,
        assist_min_interval_seconds=2,
    )  # fmt: skip
    live = LiveBroker(settings, asr=object(), assist=lambda identity: graph)
    view = live.create(
        Principal(TENANT, A, "agent"),
        LivePeer(user_id=UUID(A), display_name="A"),
        LivePeer(user_id=UUID(B), display_name="B"),
    )
    room = live.rooms[str(view.id)]
    for p in room.participants.values():
        p.microphone, p.analysis, p.media_state = True, True, "connected"
        p.queue = asyncio.Queue(maxsize=32)
    live.reset_capture(room)
    live.assistant.toggle(room, Principal(TENANT, A, "agent"), True, room.revision)
    if mode != "full":
        live.degradation.degrade_to(mode, "test")
    live.assistant.observe(room, B, final("My parcel is late."), room.revision)
    sub = live.assistant.rooms[room.id].subscribers[A]
    if sub.task is not None:
        await sub.task
    delivered = [e.assist for e in events(room) if e.type == "assist"]
    if expected is None:
        assert [(s.state, s.reason) for s in delivered] == [
            ("failed", "Assistance paused to protect live transcription")
        ]
    else:
        assert delivered[-1].state == "ready" and delivered[-1].generator == expected
        base = LiveAssistGraph(Policy(), QwenDrafter(model=None))
        assert isinstance(base.extractive().drafter, ExtractiveDrafter)
        assert base.extractive() is base.extractive()
        assert live.telemetry.values("suggestion_total")
    await live.close()
