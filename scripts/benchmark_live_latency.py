"""Reproducible live end-to-end latency and GPU-limit scenarios (STEP_28).

Run:  python -m scripts.benchmark_live_latency --scenarios tests/performance/scenarios.json \\
          --output docs/implementation/evidence/step28-.../latency-benchmark.json [--only NAME ...]

Each scenario paces one-second PCM frames at wall-clock speed through the real ``LiveBroker``
(HTTP/WebRTC are excluded and measured separately in the browser test). Every customer
stream has its own two-party room; the silent agent participant subscribes to grounded
assistance when ``assist`` is true. Metrics:

* stage percentiles from the broker's ``LatencyRecorder`` (decoder, queue wait, ready->event);
* ``speech_end_to_final_ms``: last recognised speech sample captured -> final transcript event
  emitted. It includes 1 s framing, the 600 ms silence hangover, queueing and decoding;
* ``speech_end_to_suggestion_ms``: same start -> private suggestion (ready/abstained) emitted;
* frame admission, coalescing, paused rooms, effective RTF, VRAM/RSS peaks via ``GpuSampler``;
* a WER sanity check against the known synthetic script (not an accuracy benchmark).

The ``oom`` scenario first fills the GPU with extra CTranslate2 models until a real CUDA
allocation error occurs, then runs the live scenario under that pressure.
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import json
import re
import statistics
import time
import unicodedata
import wave
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from services.api.auth import Principal
from services.knowledge.grounding import RankedPolicyService
from services.streaming.asr import LocalWhisper, register_cuda_dlls
from services.streaming.broker import LiveBroker
from services.streaming.contracts import LiveConsent, LiveEvent, LivePeer
from services.streaming.degradation import is_gpu_oom
from services.streaming.settings import LiveSettings
from services.streaming.telemetry import GpuSampler, environment, nearest_rank, read_gpu
from src.agents.live_assist import LiveAssistGraph
from tests.live_assist.fixtures import MemoryStore, chunks_for, documents

ROOT = Path(__file__).resolve().parents[1]


def dist(values: list[float]) -> dict[str, float | int | None]:
    return {
        "n": len(values),
        "p50": nearest_rank(values, 50),
        "p95": nearest_rank(values, 95),
        "p99": nearest_rank(values, 99),
        "max": round(max(values), 3) if values else None,
        "mean": round(statistics.fmean(values), 3) if values else None,
    }


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    return re.findall(r"[\w']+", text)


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = words(reference), words(hypothesis)
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        previous, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (r != h))
    return round(row[-1] / max(1, len(ref)), 4)


def read_pcm(path: Path, seconds: int) -> bytes:
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
            raise ValueError("Expected mono 16 kHz PCM16 WAV")
        pcm = source.readframes(seconds * 16000)
    return pcm.ljust(seconds * 32000, b"\0")


def assist_factory(identity: Principal) -> LiveAssistGraph:
    tenant = UUID(identity.tenant_id)
    memory = MemoryStore(list(chunks_for(documents(tenant)).values()))
    service = RankedPolicyService(
        memory.retriever(tenant, "support", identity.role),
        tenant_id=tenant,
        department="support",
        role=identity.role,
    )
    return LiveAssistGraph(service)


async def replay(
    adapter: LocalWhisper, pcm: bytes, streams: int, seconds: int, assist: bool, interval: float
) -> dict[str, Any]:
    settings = LiveSettings(
        enabled=True,
        origins=("http://127.0.0.1:8794",),
        assist_enabled=assist,
        assist_min_interval_seconds=interval,
    )
    broker = LiveBroker(settings, adapter, assist_factory if assist else None)
    tenant = str(uuid4())
    sessions = []
    for _ in range(streams):
        speaker, agent = (Principal(tenant, str(uuid4()), "agent") for _ in range(2))
        view = broker.create(
            agent,
            LivePeer(user_id=UUID(agent.user_id), display_name="Synthetic agent"),
            LivePeer(user_id=UUID(speaker.user_id), display_name="Synthetic customer"),
        )
        room = broker.room(str(view.id), agent)
        for identity in (agent, speaker):
            broker.attach(room.id, broker.issue(room, identity, time.time() + 900).ticket)
        for identity in (agent, speaker):
            broker.consent(room, identity, LiveConsent(microphone=True, analysis=True))
        for identity in (agent, speaker):
            broker.connection(room, identity, "connected")
        if assist and broker.assistant is not None:
            broker.assistant.toggle(room, agent, True, room.revision)
        sessions.append((room, speaker, agent))
    events: list[tuple[str, LiveEvent]] = []

    def drain() -> None:
        # Both sockets must be drained (a full queue ends the room); the agent's copy holds
        # every broadcast event plus its private suggestions.
        for room, speaker, agent in sessions:
            mine = room.participants[speaker.user_id].queue
            while mine is not None and not mine.empty():
                mine.get_nowait()
            queue = room.participants[agent.user_id].queue
            while queue is not None and not queue.empty():
                events.append((room.id, queue.get_nowait()))

    drain()
    events.clear()
    pushed: dict[str, list[float]] = {room.id: [] for room, _, _ in sessions}
    accepted = rejected = peak_pending = 0
    started = time.perf_counter()
    for second in range(seconds):
        tick = time.perf_counter()
        for index, (room, speaker, _) in enumerate(sessions):
            # Stagger sources across the second instead of a synchronised burst.
            await asyncio.sleep(max(0.0, tick + index / streams - time.perf_counter()))
            if not broker.allowed(room):
                continue
            try:
                broker.audio(
                    room,
                    speaker,
                    pcm[second * 32000 : (second + 1) * 32000],
                    second,
                    second * 16000,
                    room.revision,
                )
                pushed[room.id].append(time.time())
                accepted += 1
            except Exception as error:
                if getattr(error, "status_code", None) not in {429, 403}:
                    raise
                rejected += 1
            peak_pending = max(peak_pending, broker.work.qsize())
        drain()
        await asyncio.sleep(max(0.0, tick + 1 - time.perf_counter()))
    for room, speaker, _ in sessions:
        if broker.allowed(room):
            try:
                broker.flush(room, speaker, room.revision)
            except Exception as error:
                if getattr(error, "status_code", None) not in {429, 403}:
                    raise
    while broker.worker is not None and not broker.worker.done():
        await asyncio.sleep(0.05)
        drain()
    if broker.assistant is not None:
        tasks = [
            sub.task
            for state in broker.assistant.rooms.values()
            for sub in state.subscribers.values()
            if sub.task is not None
        ]
        await asyncio.gather(*tasks, return_exceptions=True)
    drain()
    wall = time.perf_counter() - started

    anchors = {
        room.id: room.participants[speaker.user_id].anchor or 0.0 for room, speaker, _ in sessions
    }

    def captured_at(room_id: str, stream_seconds: float) -> float | None:
        frames = pushed[room_id]
        index = int(stream_seconds)
        if index >= len(frames):
            index = len(frames) - 1
        if index < 0:
            return None
        return frames[index] - (index + 1 - stream_seconds)

    finals: dict[str, tuple[str, float]] = {}
    e2e_final, e2e_suggestion, texts = [], [], {room.id: [] for room, _, _ in sessions}
    states: dict[str, int] = {}
    notices: list[str] = []
    for room_id, event in events:
        if event.type == "notice" and event.code:
            notices.append(event.code)
        transcript = event.transcript
        if event.type == "transcript" and transcript is not None:
            states[transcript.state] = states.get(transcript.state, 0) + 1
            if transcript.state == "final" and event.emitted_at_unix_ms:
                end = transcript.end_seconds - anchors[room_id]
                capture = captured_at(room_id, end)
                if transcript.text and capture is not None:
                    e2e_final.append(event.emitted_at_unix_ms - capture * 1000)
                    finals[str(transcript.utterance_id)] = (room_id, end)
                texts[room_id].append(transcript.text)
        assist_event = event.assist
        if event.type == "assist" and assist_event is not None:
            key = f"assist_{assist_event.state}"
            states[key] = states.get(key, 0) + 1
            trigger = str(assist_event.trigger_utterance_id)
            if assist_event.state in {"ready", "abstained"} and trigger in finals:
                room_id, end = finals[trigger]
                capture = captured_at(room_id, end)
                if capture is not None and event.emitted_at_unix_ms:
                    e2e_suggestion.append(event.emitted_at_unix_ms - capture * 1000)
    stats = {s.stage: vars(s) for s in broker.telemetry.stats() if s.n}
    decode = broker.telemetry.values("partial_asr") + broker.telemetry.values("stable_asr")
    paused = sum(not broker.allowed(room) for room, _, _ in sessions)
    result = {
        "streams": streams,
        "seconds": seconds,
        "wall_seconds": round(wall, 3),
        "accepted_frames": accepted,
        "expected_frames": streams * seconds,
        "rejected_frames": rejected,
        "paused_rooms": paused,
        "coalesced_windows": broker.coalesced,
        "peak_pending_windows": peak_pending,
        "event_counts": states,
        "notices": notices,
        "degradation": {
            "mode": broker.degradation.mode,
            "gpu_oom_events": broker.degradation.gpu_oom_events,
            "asr_device_after": adapter.device,
        },
        "speech_end_to_final_ms": dist(e2e_final),
        "speech_end_to_suggestion_ms": dist(e2e_suggestion),
        "stages": stats,
        "effective_rtf": round(sum(decode) / 1000 / (streams * seconds), 4),
        "transcripts": [" ".join(t) for t in texts.values()],
    }
    await broker.close()
    return result


def fill_gpu(model_path: str) -> dict[str, Any]:
    """Load extra FP32 replicas until CUDA refuses; keep them alive to hold the memory."""
    from faster_whisper import WhisperModel

    register_cuda_dlls()
    hogs: list[Any] = []
    steps = []
    error_text = None
    for _ in range(12):
        try:
            hogs.append(
                WhisperModel(
                    model_path, device="cuda", compute_type="float32", local_files_only=True
                )
            )
            reading = read_gpu()
            steps.append(reading.used_mb if reading else None)
        except Exception as error:  # the real allocation failure is the measurement
            error_text = f"{type(error).__name__}: {str(error)[:200]}"
            classified = is_gpu_oom(error)
            break
    else:
        classified = False
    return {
        "hogs": hogs,
        "replicas_loaded": len(hogs),
        "used_mb_after_each": steps,
        "allocation_error": error_text,
        "classified_as_gpu_oom": classified,
    }


def run(scenario: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    seconds = int(scenario.get("seconds", config["settings"]["seconds"]))
    audio = config["audio"][scenario["audio"]]
    pcm = read_pcm(ROOT / audio["file"], seconds)
    model_path = str(ROOT / config["models"][scenario["model"]])
    pressure: dict[str, Any] | None = None
    if scenario.get("oom"):
        pressure = fill_gpu(model_path)
    adapter = LocalWhisper(model_path, device=scenario["device"], language=scenario.get("language"))
    load_ms: float | None = None
    warm_ms: list[float] = []
    load_error = None
    try:
        before = time.perf_counter()
        adapter._loaded_model()
        load_ms = round((time.perf_counter() - before) * 1000, 1)
        # Three warm-up decodes (first CUDA call JIT-compiles kernels), excluded from timings.
        warm_ms = []
        for _ in range(3):
            before = time.perf_counter()
            adapter.transcribe_words(pcm[:64000])
            warm_ms.append(round((time.perf_counter() - before) * 1000, 1))
    except Exception as error:
        if not (scenario.get("oom") and is_gpu_oom(error)):
            raise
        load_error = f"{type(error).__name__}: {str(error)[:200]}"
        adapter.model = None  # the live path will meet the same failure and degrade
    with GpuSampler(interval=0.25) as sampler:
        result = asyncio.run(
            replay(
                adapter,
                pcm,
                int(scenario["streams"]),
                seconds,
                bool(scenario.get("assist")),
                float(config["settings"]["assist_min_interval_seconds"]),
            )
        )
    result.update(
        name=scenario["name"],
        model=scenario["model"],
        model_dir=config["models"][scenario["model"]],
        device=scenario["device"],
        compute_type="float16" if scenario["device"] == "cuda" else "int8",
        audio=scenario["audio"],
        assist=bool(scenario.get("assist")),
        language=scenario.get("language") or "auto",
        model_load_ms=load_ms,
        warmup_ms=warm_ms,
        warmup_error=load_error,
        resources=sampler.summary(),
        wer_sanity=[wer(audio["reference"], text) for text in result["transcripts"]],
    )
    result["transcripts"] = result["transcripts"][:1]
    if pressure is not None:
        hogs = pressure.pop("hogs")
        result["gpu_pressure"] = pressure
        del hogs
    del adapter
    gc.collect()
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", type=Path, default=ROOT / "tests/performance/scenarios.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    config = json.loads(args.scenarios.read_text(encoding="utf-8"))
    receipt = ROOT / ".local/models/receipt.json"
    output: dict[str, Any] = {
        "environment": environment(),
        "model_receipt": json.loads(receipt.read_text()) if receipt.exists() else None,
        "scenario_file": str(args.scenarios.relative_to(ROOT)),
        "definitions": __doc__,
        "results": [],
    }
    if args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        skip = set(args.only or [])
        output["results"] = [r for r in previous.get("results", []) if r["name"] not in skip]
    for scenario in config["scenarios"]:
        if args.only and scenario["name"] not in args.only:
            continue
        print(f"running {scenario['name']} ...", flush=True)
        try:
            result = run(scenario, config)
        except Exception as error:
            result = {"name": scenario["name"], "error": f"{type(error).__name__}: {error}"[:400]}
        output["results"] = [r for r in output["results"] if r["name"] != scenario["name"]]
        output["results"].append(result)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", "utf-8")
        summary = {
            k: result.get(k)
            for k in ("name", "accepted_frames", "expected_frames", "paused_rooms", "error")
        }
        summary["final_p95"] = result.get("speech_end_to_final_ms", {}).get("p95")
        summary["suggestion_p95"] = result.get("speech_end_to_suggestion_ms", {}).get("p95")
        summary["stable_asr_p95"] = result.get("stages", {}).get("stable_asr", {}).get("p95_ms")
        summary["vram_peak"] = result.get("resources", {}).get("peak_used_mb")
        print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
