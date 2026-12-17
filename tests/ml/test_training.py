"""ASR training on a tiny random Whisper (CPU): gates, real updates and recovery."""

import hashlib
import json
import math
import shutil
import struct
import wave
from datetime import date

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

from pydantic import TypeAdapter, ValidationError  # noqa: E402
from transformers import WhisperConfig, WhisperForConditionalGeneration  # noqa: E402

from ml.datasets import store  # noqa: E402
from ml.datasets.snapshot import (  # noqa: E402
    SnapshotNotUsableError,
    SourceRecord,
    build,
    key_digest,
)
from ml.training import train_asr  # noqa: E402
from ml.training.clips import snapshot_clips  # noqa: E402
from ml.training.train_asr import Collator, TrainingConfig, load_config, set_trainable  # noqa: E402

TODAY = date(2026, 12, 16)
START = 50


def tiny():
    torch.manual_seed(0)
    return WhisperForConditionalGeneration(
        WhisperConfig(
            vocab_size=64, d_model=16, encoder_layers=1, decoder_layers=4,
            encoder_attention_heads=2, decoder_attention_heads=2, encoder_ffn_dim=16,
            decoder_ffn_dim=16, max_source_positions=1500, max_target_positions=32,
            decoder_start_token_id=START, bos_token_id=START, pad_token_id=51, eos_token_id=51,
            suppress_tokens=None, begin_suppress_tokens=None,
        )
    )  # fmt: skip


class StubProcessor:
    """Letters as tokens and a fixed feature map; the real tokenizer needs a checkpoint."""

    class tokenizer:  # noqa: N801
        @staticmethod
        def set_prefix_tokens(language, task):
            assert (language, task) == ("fr", "transcribe")

        def __new__(cls, text):
            ids = [START, *(ord(c) % 48 for c in text), 51]
            return type("Encoded", (), {"input_ids": ids})

    @staticmethod
    def feature_extractor(audio, sampling_rate, return_tensors):
        level = torch.tensor(float(abs(audio).mean()))
        features = torch.linspace(-1, 1, 3000).repeat(80, 1) * (1 + level)
        return type("Features", (), {"input_features": features[None]})

    @staticmethod
    def save_pretrained(directory):
        (directory / "processor.txt").write_text("stub")


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    """A real snapshot over generated tones, and a config pointing at the tiny model."""
    audio = tmp_path / "audio"
    audio.mkdir()
    index, records = [], []
    for i in range(12):
        path = audio / f"tone-{i}.wav"
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1), out.setsampwidth(2), out.setframerate(16000)
            tone = (int(9000 * math.sin(t * (i + 2) / 20)) for t in range(8000))
            out.writeframes(b"".join(struct.pack("<h", v) for v in tone))
        text = f"phrase {i}"
        index.append({"sample_id": f"tone-{i}", "file": path.name, "reference_text": text})
        records.append(
            SourceRecord(
                sample_id=f"tone-{i}", origin="public", source_id="tones", source_version="v1",
                audio_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                transcript_sha256=hashlib.sha256(text.encode()).hexdigest(),
                group_keys=(key_digest("speaker", str(i)),), language="fr", duration_seconds=0.5,
                label_status="human_verified", label_evidence_ref="synthetic",
                rights_status="approved", rights_basis="license", rights_evidence_ref="synthetic",
                train=True, evaluate=True, reviewed_on=TODAY, retention_until=date(2027, 1, 31),
            )
        )  # fmt: skip
    (audio / "source-index.json").write_text(json.dumps(index), encoding="utf-8")
    source = tmp_path / "records.json"
    source.write_bytes(TypeAdapter(list[SourceRecord]).dump_json(records))
    store.save(build(records, name="tones", as_of=TODAY, seed="s1"), tmp_path / "snapshot")
    loads = []

    def load(directory, expected):
        loads.append(directory)
        return tiny(), StubProcessor()

    monkeypatch.setattr(train_asr, "load_checkpoint", load)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    base = load_config_file().model_dump(mode="json")
    config = TrainingConfig.model_validate(
        base | {"epochs": 4, "learning_rate": 1e-3, "trainable": "last_2_layers"}
    )

    def run(out, **options):
        arguments = {
            "checkpoint": tmp_path, "snapshot_dir": tmp_path / "snapshot", "source": source,
            "audio": audio, "today": TODAY,
        }  # fmt: skip
        return train_asr.train(config, out=tmp_path / out, **(arguments | options))

    return run, loads, tmp_path, records


def load_config_file():
    from pathlib import Path

    return load_config(Path("configs/training/whisper-small-fr-pilot.json"))


def test_training_updates_only_the_chosen_layers(prepared):
    run, _, root, _ = prepared
    receipt = run("a")
    parameters = receipt["parameters"]
    assert receipt["status"] == "completed" and receipt["optimizer_steps"] >= 4
    assert parameters["trainable_changed"] and parameters["frozen_unchanged"]
    assert parameters["update_l2_norm"] > 0 and parameters["trainable"] < parameters["total"]
    assert receipt["best_validation_loss"] < receipt["validation_loss_before"]
    assert [row["epoch"] for row in receipt["history"]] == [1, 2, 3, 4]
    # Same scale as the starting point: not multiplied by the accumulation steps.
    assert receipt["history"][0]["training_loss"] < receipt["training_loss_before"]
    assert receipt["source_sha256"] == train_asr.source_sha256()
    saved = (root / "a" / "run.json").read_text()
    assert "tone-" not in saved and "phrase" not in saved  # no sample name or transcript
    with pytest.raises(FileExistsError):
        run("a")


def test_an_interrupted_run_resumes_to_the_same_weights(prepared):
    run, _, root, _ = prepared
    whole = run("whole")
    partial = run("cut", stop_after_epoch=2)
    assert partial["status"] == "interrupted" and not (root / "cut" / "model").exists()
    resumed = run("cut", resume=True)
    assert resumed["optimizer_steps"] == whole["optimizer_steps"]
    assert resumed["parameters"]["trained_sha256"] == whole["parameters"]["trained_sha256"]
    loaded = WhisperForConditionalGeneration.from_pretrained(root / "cut" / "model")
    set_trainable(loaded, "last_2_layers")
    assert (
        train_asr.parameter_digest(loaded, trainable=True)
        == (whole["parameters"]["trained_sha256"])
    )


def test_a_truncated_checkpoint_is_skipped_on_resume(prepared):
    run, _, root, _ = prepared
    whole = run("whole")
    run("cut", stop_after_epoch=2)
    saved = train_asr.latest_checkpoint(root / "cut")
    # What a full disk leaves behind: a newer checkpoint whose weights stop half way.
    broken = saved.with_name("checkpoint-99")
    shutil.copytree(saved, broken)
    data = (broken / "model.safetensors").read_bytes()
    (broken / "model.safetensors").write_bytes(data[: len(data) // 2])
    assert train_asr.latest_checkpoint(root / "cut") == saved
    (broken / "model.safetensors").write_bytes(data)
    (broken / "optimizer.pt").write_bytes(b"PK")
    assert train_asr.latest_checkpoint(root / "cut") == saved
    resumed = run("cut", resume=True)
    assert resumed["parameters"]["trained_sha256"] == whole["parameters"]["trained_sha256"]


def test_resuming_without_a_complete_checkpoint_is_refused(prepared):
    run, _, root, _ = prepared
    with pytest.raises(FileNotFoundError, match="no complete checkpoint"):
        run("empty", resume=True)


def test_training_refuses_to_start_without_disk_space(prepared, monkeypatch):
    run, _, root, _ = prepared
    monkeypatch.setattr(train_asr, "DISK_MARGIN", 1 << 60)
    with pytest.raises(OSError, match="free disk"):
        run("full")
    assert not list((root / "full").iterdir())


def test_rights_are_checked_before_any_model_is_loaded(prepared):
    run, loads, root, records = prepared
    with pytest.raises(SnapshotNotUsableError, match="retention_expired"):
        run("expired", today=date(2027, 2, 1))
    changed = [records[0].model_copy(update={"rights_status": "revoked"}), *records[1:]]
    source = root / "revoked.json"
    source.write_bytes(TypeAdapter(list[SourceRecord]).dump_json(changed))
    with pytest.raises(SnapshotNotUsableError, match="revoked"):
        run("revoked", source=source)
    assert loads == [] and not (root / "expired").exists()


def test_swapped_audio_or_transcript_is_refused(prepared):
    _, _, root, _ = prepared
    snapshot = store.load(root / "snapshot")
    clip = snapshot_clips(snapshot, "train", root / "audio")[0]
    clip.path.write_bytes(clip.path.read_bytes() + b"\0\0")
    with pytest.raises(ValueError, match="audio checksum"):
        clip.audio()
    index = root / "audio" / "source-index.json"
    index.write_text(index.read_text().replace("phrase", "other"))
    with pytest.raises(ValueError, match="transcript checksum"):
        snapshot_clips(snapshot, "train", root / "audio")


def test_trainable_modes_never_include_encoder_or_embeddings():
    sizes = []
    for mode in ("last_2_layers", "decoder"):
        names = set_trainable(tiny(), mode)
        assert names and all(
            n.startswith(("model.decoder.layers.", "model.decoder.layer_norm")) for n in names
        )
        sizes.append(len(names))
    assert sizes[0] < sizes[1]


def test_collator_drops_the_start_token_and_masks_padding():
    features = torch.zeros(80, 3000)
    batch = Collator(START)(
        [
            {"input_features": features, "labels": [START, 1, 2, 51]},
            {"input_features": features, "labels": [START, 3, 51]},
        ]
    )
    assert batch["labels"].tolist() == [[1, 2, 51], [3, 51, -100]]


def test_config_rejects_unknown_or_unsafe_values():
    base = load_config_file().model_dump(mode="json")
    for change in ({"learning_rate": 1.0}, {"trainable": "everything"}, {"push_to_hub": True}):
        with pytest.raises(ValidationError):
            TrainingConfig.model_validate(base | change)
