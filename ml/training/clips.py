"""Audio clips for training and evaluation, read only after checksum verification."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
from faster_whisper.audio import decode_audio
from pydantic import TypeAdapter

from ml.datasets import store
from ml.datasets.snapshot import Snapshot, SourceRecord, assert_usable
from src.datasets.manifest import StrictModel
from src.datasets.split import Split

SAMPLE_RATE = 16_000


class Clip(StrictModel):
    """A verified clip held in memory. ``text`` is restricted: never log or print it."""

    sample_id: str
    slice: str
    language: str
    path: Path
    audio_sha256: str
    text: str
    seconds: float

    def audio(self) -> np.ndarray[Any, Any]:
        raw = self.path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != self.audio_sha256:
            raise ValueError("audio checksum mismatch")
        decoded: np.ndarray[Any, Any] = decode_audio(str(self.path), sampling_rate=SAMPLE_RATE)
        return decoded


def permitted_snapshot(snapshot_dir: Path, source: Path, today: Any) -> Snapshot:
    """The STEP_33 gate: refuse expired, revoked, removed or changed samples on the real day."""
    snapshot = store.load(snapshot_dir)
    current = TypeAdapter(list[SourceRecord]).validate_json(source.read_bytes())
    assert_usable(snapshot, today=today, current=current)
    return snapshot


def snapshot_clips(snapshot: Snapshot, split: Split, audio_dir: Path) -> list[Clip]:
    """Clips of one split only, so a caller has to name the test split to see it."""
    index = {
        row["sample_id"]: row
        for row in json.loads((audio_dir / "source-index.json").read_text(encoding="utf-8"))
    }
    clips = []
    for item in snapshot.items:
        if item.split != split:
            continue
        record, row = item.record, index[item.record.sample_id]
        text = row["reference_text"]
        if hashlib.sha256(text.encode()).hexdigest() != record.transcript_sha256:
            raise ValueError("transcript checksum mismatch")
        clips.append(
            Clip(
                sample_id=record.sample_id,
                slice=f"{record.source_id}:{split}",
                language=record.language,
                path=audio_dir / row["file"],
                audio_sha256=record.audio_sha256,
                text=text,
                seconds=record.duration_seconds,
            )
        )
    return clips


def replay_clips(manifest: Path) -> list[Clip]:
    """Evaluation-only synthetic speech used to detect forgetting. Never a training input."""
    return [
        Clip(
            sample_id=row["sample_id"],
            slice=row["slice"],
            language=row["language"],
            path=manifest.parent / row["file"],
            audio_sha256=row["audio_sha256"],
            text=row["text"],
            seconds=row["seconds"],
        )
        for row in json.loads(manifest.read_text(encoding="utf-8"))
    ]
