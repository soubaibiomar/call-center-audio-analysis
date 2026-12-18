"""Load the current and candidate models, measure serving, and rehearse a rollback (STEP_36).

python -m ml.evaluation.check_serving --baseline DIR --candidate DIR --snapshot DIR \\
    --source records.json --audio DIR --replay manifest.json --out serving.json

This is a technical rehearsal on this machine: no production traffic and no approval. The
output holds timings, counts and hashes, never text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from datetime import date
from pathlib import Path
from typing import Any

import torch

from ml.registry.gates import ServingCheck, ServingMeasurement
from ml.registry.serving import ModelLoadError, ModelRef, ModelSlot
from ml.training.clips import SAMPLE_RATE, Clip, permitted_snapshot, replay_clips, snapshot_clips
from ml.training.train_asr import MIB, file_sha256, load_checkpoint


class WhisperEngine:
    """A Transformers Whisper model on the GPU when there is one."""

    def __init__(self, directory: Path) -> None:
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        model, self.processor = load_checkpoint(directory, None)
        self.model = model.to(self.device).eval()
        self.model.config.forced_decoder_ids = None
        self.model.generation_config.forced_decoder_ids = None

    def transcribe(self, audio: object, language: str) -> str:
        features = self.processor.feature_extractor(
            audio, sampling_rate=SAMPLE_RATE, return_tensors="pt"
        ).input_features.to(self.device)
        with torch.inference_mode():
            tokens = self.model.generate(
                features, language=language, task="transcribe", num_beams=1, do_sample=False,
                max_new_tokens=200,
            )  # fmt: skip
        return str(self.processor.batch_decode(tokens, skip_special_tokens=True)[0])


def percentile(values: list[float], share: float) -> float:
    """Nearest-rank percentile: always a value that was really observed."""
    return sorted(values)[max(0, math.ceil(share * len(values)) - 1)]


def release() -> None:
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()


def measure(directory: Path, clips: list[Clip]) -> ServingMeasurement:
    release()
    start = time.perf_counter()
    engine = WhisperEngine(directory)
    engine.transcribe(clips[0].audio(), clips[0].language)  # warm-up, counted as loading
    load_seconds = time.perf_counter() - start
    times, factors, errors = [], [], 0
    for clip in clips:
        audio = clip.audio()
        start = time.perf_counter()
        try:
            engine.transcribe(audio, clip.language)
        except RuntimeError:  # includes CUDA out of memory
            errors += 1
        times.append(time.perf_counter() - start)
        factors.append(times[-1] / (len(audio) / SAMPLE_RATE))
    gpu = torch.cuda.is_available()
    return ServingMeasurement(
        model_sha256=file_sha256(directory / "model.safetensors"),
        clips=len(clips),
        errors=errors,
        load_seconds=round(load_seconds, 3),
        p50_seconds=round(percentile(times, 0.5), 4),
        p95_seconds=round(percentile(times, 0.95), 4),
        p95_real_time_factor=round(percentile(factors, 0.95), 4),
        peak_vram_mib=torch.cuda.max_memory_reserved() // MIB if gpu else None,
        device=torch.cuda.get_device_name() if gpu else "cpu",
    )


def rehearse(baseline: Path, candidate: Path, clips: list[Clip]) -> dict[str, Any]:
    """Activate, switch, refuse a wrong hash, roll back, and compare the restored answers."""
    release()
    slot = ModelSlot(
        load=WhisperEngine,
        health=lambda e: isinstance(e.transcribe(clips[0].audio(), clips[0].language), str),
    )
    old = ModelRef("baseline", file_sha256(baseline / "model.safetensors"), baseline)
    new = ModelRef("candidate", file_sha256(candidate / "model.safetensors"), candidate)

    def answers() -> str:
        joined = "\n".join(
            slot.transcribe(str(i), c.audio(), c.language).text for i, c in enumerate(clips)
        )
        return hashlib.sha256(joined.encode()).hexdigest()

    slot.activate(old)
    before = answers()
    slot.activate(new)
    activate_seconds = slot.timings["activate"]
    switched = answers()
    try:
        slot.activate(ModelRef("tampered", "0" * 64, candidate))
        refused = False
    except ModelLoadError:
        refused = slot.champion is not None and slot.champion.ref == new
    restored = slot.rollback()
    after = answers()
    return {
        "activate_seconds": round(activate_seconds, 3),
        "rollback_seconds": round(slot.timings["rollback"], 3),
        "restored_sha256": restored.sha256,
        "restored_is_previous": restored == old,
        "answers_identical_after_rollback": before == after,
        "candidate_answers_differed": before != switched,
        "wrong_hash_refused": refused,
        "clips": len(clips),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for name in ("baseline", "candidate", "snapshot", "source", "audio", "replay", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    snapshot = permitted_snapshot(args.snapshot, args.source, date.today())
    clips = snapshot_clips(snapshot, "test", args.audio) + replay_clips(args.replay)
    check = ServingCheck(
        baseline=measure(args.baseline, clips), candidate=measure(args.candidate, clips)
    )
    report = {
        "check": check.model_dump(mode="json"),
        "rehearsal": rehearse(args.baseline, args.candidate, clips),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
