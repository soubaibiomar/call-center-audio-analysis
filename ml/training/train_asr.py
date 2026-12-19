"""Fine-tune a Whisper checkpoint on a permission-checked dataset snapshot (STEP_34).

python -m ml.training.train_asr memory --config c.json --checkpoint DIR
python -m ml.training.train_asr train  --config c.json --checkpoint DIR --snapshot DIR \\
    --source records.json --audio DIR --out DIR [--stop-after-epoch N | --resume]

The rights gate runs before the checkpoint is loaded. The test split is never read here. The
run receipt holds counts, hashes, losses and timings: no transcript and no sample name.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import time
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, Literal

import torch
import transformers
from pydantic import Field
from safetensors import SafetensorError, safe_open
from torch.utils.data import Dataset
from transformers import (
    Trainer,
    TrainerCallback,
    TrainingArguments,
    WhisperForConditionalGeneration,
    WhisperProcessor,
    set_seed,
)

from ml.datasets.snapshot import digest
from ml.training.clips import SAMPLE_RATE, Clip, permitted_snapshot, snapshot_clips
from services.observability.tracing import STORE, correlation, span
from src.datasets.manifest import Digest, StrictModel, Token

MIB = 1024 * 1024
DISK_MARGIN = 2048 * MIB
Trainable = Literal["last_2_layers", "last_4_layers", "decoder"]


class TrainingConfig(StrictModel):
    name: Token
    base_repo: str = Field(min_length=1, max_length=200)
    base_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    weights_sha256: Digest
    trainable: Trainable
    epochs: int = Field(ge=1, le=50)
    learning_rate: float = Field(gt=0, le=1e-3)
    weight_decay: float = Field(ge=0, le=1)
    batch_size: int = Field(ge=1, le=16)
    gradient_accumulation_steps: int = Field(ge=1, le=64)
    warmup_steps: int = Field(ge=0)
    max_grad_norm: float = Field(gt=0)
    max_label_tokens: int = Field(ge=8, le=448)
    precision: Literal["bf16", "fp32"]
    gradient_checkpointing: bool
    seed: int = Field(ge=0)
    max_vram_mib: int = Field(ge=512)


def load_config(path: Path) -> TrainingConfig:
    return TrainingConfig.model_validate_json(path.read_bytes())


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def source_sha256() -> str:
    """Hash of the code that decides what is trained, whether or not it is committed yet."""
    root = Path(__file__).resolve().parents[2]
    names = (
        "ml/training/train_asr.py",
        "ml/training/clips.py",
        "ml/datasets/snapshot.py",
        "ml/datasets/store.py",
    )
    # Line endings differ between Windows and Linux checkouts of the same code.
    return digest(
        {
            n: hashlib.sha256((root / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for n in names
        }
    )


def load_checkpoint(directory: Path, expected: str | None) -> tuple[Any, Any]:
    """Load local weights only. ``expected`` is the reviewed weights hash of a base model."""
    if expected and file_sha256(directory / "model.safetensors") != expected:
        raise ValueError("checkpoint weights do not match the reviewed hash")
    processor = WhisperProcessor.from_pretrained(directory, local_files_only=True)
    # 32-bit master weights: small updates are lost when parameters are stored in 16 bits.
    model = WhisperForConditionalGeneration.from_pretrained(
        directory, local_files_only=True, dtype=torch.float32
    )
    return model, processor


def set_trainable(model: Any, mode: Trainable) -> list[str]:
    """Freeze everything except the chosen decoder layers; return the trainable names.

    The encoder (acoustics) and the token embeddings (every language) always stay frozen: with
    very little data they can only be damaged.
    """
    model.requires_grad_(False)
    decoder = model.model.decoder
    layers = decoder.layers
    chosen = layers if mode == "decoder" else layers[-int(mode.split("_")[1]) :]
    for module in (chosen, decoder.layer_norm):
        module.requires_grad_(True)
    return [name for name, p in model.named_parameters() if p.requires_grad]


def parameter_digest(model: Any, trainable: bool) -> str:
    """Hash of the trainable (or the frozen) weights: proof of what a run changed."""
    total = hashlib.sha256()
    for name, value in sorted(model.named_parameters()):
        if value.requires_grad is trainable:
            total.update(name.encode())
            total.update(value.detach().to("cpu", torch.float32).contiguous().numpy().tobytes())
    return total.hexdigest()


class SpeechDataset(Dataset[dict[str, Any]]):
    """Log-mel features and label tokens, computed once and kept in memory."""

    def __init__(self, clips: list[Clip], processor: Any, max_label_tokens: int) -> None:
        self.rows = []
        for clip in clips:
            processor.tokenizer.set_prefix_tokens(language=clip.language, task="transcribe")
            labels = processor.tokenizer(clip.text).input_ids
            if len(labels) > max_label_tokens:
                raise ValueError("a transcript is longer than max_label_tokens")
            features = processor.feature_extractor(
                clip.audio(), sampling_rate=SAMPLE_RATE, return_tensors="pt"
            ).input_features[0]
            self.rows.append({"input_features": features, "labels": labels})

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> dict[str, Any]:
        return self.rows[index]


class Collator:
    """Stack features; pad labels with -100, which the loss ignores."""

    def __init__(self, decoder_start: int) -> None:
        self.decoder_start = decoder_start

    def __call__(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        # The model adds the start token itself; keeping it would shift every label by one.
        labels = [
            r["labels"][1:] if r["labels"][0] == self.decoder_start else r["labels"] for r in rows
        ]
        width = max(map(len, labels))
        return {
            "input_features": torch.stack([r["input_features"] for r in rows]),
            "labels": torch.tensor([x + [-100] * (width - len(x)) for x in labels]),
        }


class StopAfterEpoch(TrainerCallback):
    """Simulate an interruption after a saved epoch."""

    def __init__(self, epoch: int) -> None:
        self.epoch = epoch

    def on_epoch_end(self, args: Any, state: Any, control: Any, **kwargs: Any) -> Any:
        if state.epoch is not None and round(state.epoch) >= self.epoch:
            control.should_training_stop = True
        return control


def make_trainer(
    config: TrainingConfig, model: Any, train: Any, validation: Any, out: Path, device: str
) -> Trainer:
    args = TrainingArguments(
        output_dir=str(out / "checkpoints"),
        num_train_epochs=config.epochs,
        per_device_train_batch_size=config.batch_size,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=config.gradient_accumulation_steps,
        learning_rate=config.learning_rate,
        weight_decay=config.weight_decay,
        warmup_steps=config.warmup_steps,
        max_grad_norm=config.max_grad_norm,
        bf16=config.precision == "bf16" and device == "cuda",
        gradient_checkpointing=config.gradient_checkpointing,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        eval_strategy="epoch",
        save_strategy="epoch",
        logging_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="eval_validation_loss",
        greater_is_better=False,
        save_total_limit=1,
        seed=config.seed,
        data_seed=config.seed,
        full_determinism=True,
        use_cpu=device == "cpu",
        report_to=[],
        push_to_hub=False,
        remove_unused_columns=False,
        prediction_loss_only=True,
        disable_tqdm=True,
        dataloader_num_workers=0,
        dataloader_pin_memory=device == "cuda",
    )
    return Trainer(
        model=model,
        args=args,
        train_dataset=train,
        # Both losses are measured the same way. The "loss" that Trainer logs while training is
        # summed over accumulated batches, so it cannot be compared with validation.
        eval_dataset={"train": train, "validation": validation},
        data_collator=Collator(model.config.decoder_start_token_id),
    )


def require_disk(out: Path, model: Any) -> None:
    """Refuse to start rather than write truncated checkpoints on a full disk.

    Trainer keeps the best and the newest checkpoint and writes the next before deleting one, so
    three can exist at once, plus the final model. AdamW stores two values per trained weight.
    """
    weights = sum(p.numel() * p.element_size() for p in model.parameters())
    optimizer = 2 * sum(p.numel() * p.element_size() for p in model.parameters() if p.requires_grad)
    needed = 3 * (weights + optimizer) + weights + DISK_MARGIN
    out.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(out).free
    if free < needed:
        raise OSError(f"training needs {needed // MIB} MiB of free disk, only {free // MIB} left")


def latest_checkpoint(out: Path) -> Path:
    """The newest checkpoint that was written completely; a crash can leave a truncated one."""
    found = sorted(
        (out / "checkpoints").glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[1])
    )
    for path in reversed(found):
        try:
            with safe_open(path / "model.safetensors", framework="pt") as weights:
                weights.keys()
            json.loads((path / "trainer_state.json").read_text(encoding="utf-8"))
        except (OSError, SafetensorError, ValueError):
            continue
        # torch.save writes a zip whose index comes last, so a truncated file has none.
        if all(
            zipfile.is_zipfile(path / n) for n in ("optimizer.pt", "scheduler.pt", "rng_state.pth")
        ):
            return path
    raise FileNotFoundError("no complete checkpoint to resume from")


def train(
    config: TrainingConfig,
    *,
    checkpoint: Path,
    snapshot_dir: Path,
    source: Path,
    audio: Path,
    out: Path,
    today: date,
    stop_after_epoch: int | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    snapshot = permitted_snapshot(snapshot_dir, source, today)  # before anything is loaded
    if (out / "model").exists() or (out.exists() and any(out.iterdir()) and not resume):
        raise FileExistsError("choose a new output directory, or pass --resume")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    resume_from = str(latest_checkpoint(out)) if resume else None
    set_seed(config.seed)
    model, processor = load_checkpoint(checkpoint, config.weights_sha256)
    names = set_trainable(model, config.trainable)
    require_disk(out, model)
    # Generation settings do not matter for the loss, and the cache conflicts with checkpointing.
    model.config.use_cache = False
    before = {n: p.detach().clone() for n, p in model.named_parameters() if p.requires_grad}
    frozen_before = parameter_digest(model, trainable=False)
    trained_before = parameter_digest(model, trainable=True)
    data = {
        split: SpeechDataset(
            snapshot_clips(snapshot, split, audio), processor, config.max_label_tokens
        )
        for split in ("train", "validation")
    }
    trainer = make_trainer(config, model, data["train"], data["validation"], out, device)
    if stop_after_epoch:
        trainer.add_callback(StopAfterEpoch(stop_after_epoch))
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    with span("training", "evaluate_before", family="asr"):
        initial = trainer.evaluate()
    initial_loss = initial["eval_validation_loss"]
    start = time.perf_counter()
    with span("training", "fit", family="asr"):
        trainer.train(resume_from_checkpoint=resume_from)
    seconds = time.perf_counter() - start
    peak = torch.cuda.max_memory_reserved() // MIB if device == "cuda" else None
    if peak is not None and peak > config.max_vram_mib:
        raise RuntimeError(f"peak GPU memory {peak} MiB exceeds the configured limit")
    state = trainer.state
    best = state.best_metric
    # Never ship a model that is worse on validation than the one we started from.
    improved = best is not None and best < initial_loss
    model = trainer.model.to("cpu")
    update = sum(
        float(((p.detach() - before[n]) ** 2).sum())
        for n, p in model.named_parameters()
        if n in before
    )
    by_epoch: dict[float, dict[str, Any]] = {}
    for row in state.log_history:
        by_epoch.setdefault(round(row.get("epoch") or 0.0, 4), {}).update(row)
    receipt = {
        "schema_version": "asr-training-run-v1",
        "status": "interrupted" if stop_after_epoch else "completed",
        "config": config.model_dump(mode="json"),
        "config_sha256": digest(config.model_dump(mode="json")),
        "dataset": {
            "name": snapshot.name,
            "sha256": snapshot.sha256(),
            "checked_on": today.isoformat(),
            "train_samples": len(data["train"]),
            "validation_samples": len(data["validation"]),
        },
        "parameters": {
            "total": sum(p.numel() for p in model.parameters()),
            "trainable": sum(p.numel() for p in model.parameters() if p.requires_grad),
            "trainable_tensors": len(names),
            "frozen_unchanged": parameter_digest(model, trainable=False) == frozen_before,
            "trainable_changed": parameter_digest(model, trainable=True) != trained_before,
            "update_l2_norm": update**0.5,
            "trained_sha256": parameter_digest(model, trainable=True),
        },
        "optimizer_steps": state.global_step,
        "epochs": state.epoch,
        "resumed": resume,
        "training_loss_before": initial["eval_train_loss"],
        "validation_loss_before": initial_loss,
        "best_validation_loss": best,
        "best_checkpoint": Path(state.best_model_checkpoint or "").name,
        "validation_improved": improved,
        "history": [
            {
                "epoch": epoch,
                "training_loss": values["eval_train_loss"],
                "validation_loss": values["eval_validation_loss"],
            }
            for epoch, values in by_epoch.items()
            if epoch and {"eval_train_loss", "eval_validation_loss"} <= values.keys()
        ],
        "train_seconds": round(seconds, 2),
        "device": torch.cuda.get_device_name() if device == "cuda" else "cpu",
        "peak_vram_mib": peak,
        "source_sha256": source_sha256(),
        "versions": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "transformers": transformers.__version__,
        },
    }
    if not stop_after_epoch:
        model.config.use_cache = True
        model.save_pretrained(out / "model")
        processor.save_pretrained(out / "model")
        receipt["model_sha256"] = file_sha256(out / "model" / "model.safetensors")
        (out / "run.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def measure_memory(config: TrainingConfig, checkpoint: Path) -> list[dict[str, Any]]:
    """Two real optimizer steps per option on random inputs: peak memory before any training."""
    if not torch.cuda.is_available():
        raise RuntimeError("no GPU")
    rows: list[dict[str, Any]] = []
    for mode in ("last_2_layers", "last_4_layers", "decoder"):
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        row: dict[str, Any] = {"trainable": mode, "batch_size": config.batch_size}
        try:
            model, _ = load_checkpoint(checkpoint, None)
            set_trainable(model, mode)
            model.config.use_cache = False
            if config.gradient_checkpointing:
                model.gradient_checkpointing_enable({"use_reentrant": False})
            model.to("cuda").train()
            optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad])
            features = torch.randn(config.batch_size, 80, 3000, device="cuda")
            labels = torch.randint(0, 50000, (config.batch_size, 64), device="cuda")
            for _ in range(2):
                with torch.autocast("cuda", torch.bfloat16, enabled=config.precision == "bf16"):
                    loss = model(input_features=features, labels=labels).loss
                loss.backward()
                optimizer.step()
                optimizer.zero_grad()
            row["trainable_parameters"] = sum(
                p.numel() for p in model.parameters() if p.requires_grad
            )
            row["peak_reserved_mib"] = torch.cuda.max_memory_reserved() // MIB
            row["peak_allocated_mib"] = torch.cuda.max_memory_allocated() // MIB
            row["within_limit"] = row["peak_reserved_mib"] <= config.max_vram_mib
            del loss, optimizer, features, labels
        except torch.cuda.OutOfMemoryError:
            row["within_limit"] = False
            row["error"] = "out of memory"
        model = None
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("memory", "train"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--checkpoint", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        if name == "train":
            for option in ("--snapshot", "--source", "--audio"):
                command.add_argument(option, type=Path, required=True)
            group = command.add_mutually_exclusive_group()
            group.add_argument("--stop-after-epoch", type=int)
            group.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    if args.command == "memory":
        result: Any = {
            "gpu": torch.cuda.get_device_name(),
            "total_mib": torch.cuda.get_device_properties(0).total_memory // MIB,
            "limit_mib": config.max_vram_mib,
            "options": measure_memory(config, args.checkpoint),
        }
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        # STEP_39: content-free spans of this run, written next to its outputs.
        with correlation(), span("training", "run", family="asr"):
            result = train(
                config,
                checkpoint=args.checkpoint,
                snapshot_dir=args.snapshot,
                source=args.source,
                audio=args.audio,
                out=args.out,
                today=date.today(),
                stop_after_epoch=args.stop_after_epoch,
                resume=args.resume,
            )
        STORE.export_jsonl(args.out / "trace.jsonl")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
