"""Log an evaluated training run to MLflow and register its model as a candidate (STEP_35).

python -m ml.registry.tracking --run run.json --evaluation evaluation.json --model DIR \\
    --commit SHA --out entry.json

Runs inside the MLflow image. The address and credentials come from the standard MLflow
environment variables. Nothing here deploys a model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mlflow import MlflowClient
from mlflow.entities import Metric, Param, RunTag

from ml.registry.entry import RegistryEntry
from ml.training.summary import TrainingSummary, summarize

EXPERIMENT = "asr-fine-tuning"
WEIGHTS = "model.safetensors"
# Formats that can run code when they are loaded.
UNSAFE = {".bin", ".pt", ".pth", ".pkl", ".pickle", ".ckpt", ".py"}


class ArtifactMismatchError(ValueError):
    """The stored or local weights are not the ones that were evaluated."""


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def metrics(summary: TrainingSummary, now: int) -> list[Metric]:
    """Scores for both models on every slice, and losses per epoch (step 0 = untrained)."""
    rows = [
        Metric("training_loss", summary.training_loss_before, now, 0),
        Metric("validation_loss", summary.validation_loss_before, now, 0),
        Metric("train_seconds", summary.train_seconds, now, 0),
        Metric("optimizer_steps", summary.optimizer_steps, now, 0),
    ]
    if summary.peak_vram_mib is not None:
        rows.append(Metric("peak_vram_mib", summary.peak_vram_mib, now, 0))
    for loss in summary.losses:
        step = round(loss.epoch)
        rows.append(Metric("training_loss", loss.training_loss, now, step))
        rows.append(Metric("validation_loss", loss.validation_loss, now, step))
    for s in summary.slices:
        for role in ("baseline", "candidate"):
            for kind in ("wer", "cer"):
                rows.append(
                    Metric(f"{s.slice}.{role}.{kind}", getattr(s, f"{role}_{kind}"), now, 0)
                )
        rows.append(Metric(f"{s.slice}.reference_words", s.reference_words, now, 0))
    return rows


def verify_registered(client: MlflowClient, name: str, version: str, expected: str) -> int:
    """Download the weights the registry points to and hash them. Returns their size."""
    source = client.get_model_version(name, version).source
    run_id = client.get_model_version(name, version).run_id
    if not source or not run_id or run_id not in source:
        raise ArtifactMismatchError("the registered version does not point at its own run")
    with tempfile.TemporaryDirectory() as folder:
        stored = Path(client.download_artifacts(run_id, f"model/{WEIGHTS}", folder))
        if file_sha256(stored) != expected:
            raise ArtifactMismatchError("the stored weights differ from the evaluated weights")
        return stored.stat().st_size


def register(
    client: MlflowClient, *, run_path: Path, evaluation_path: Path, model_dir: Path, commit: str
) -> RegistryEntry:
    # Refuses a run and an evaluation that do not belong together.
    summary = summarize(run_path, evaluation_path)
    run: dict[str, Any] = json.loads(run_path.read_text(encoding="utf-8"))
    unsafe = sorted(p.name for p in model_dir.rglob("*") if p.suffix.lower() in UNSAFE)
    if unsafe:
        raise ArtifactMismatchError(f"refused: files that can run code when loaded: {unsafe}")
    if file_sha256(model_dir / WEIGHTS) != summary.model_sha256:
        raise ArtifactMismatchError("the local weights differ from the evaluated weights")

    experiment = client.get_experiment_by_name(EXPERIMENT)
    experiment_id = experiment.experiment_id if experiment else client.create_experiment(EXPERIMENT)
    same = client.search_runs(
        [experiment_id],
        f"tags.model_sha256 = '{summary.model_sha256}' and attributes.status = 'FINISHED'",
    )
    if same:
        raise ValueError(f"this model is already logged as run {same[0].info.run_id}")

    now = int(datetime.now(UTC).timestamp() * 1000)
    logged = metrics(summary, now)
    created = client.create_run(experiment_id, run_name=summary.name)
    run_id = created.info.run_id
    try:
        tags = {
            "model_sha256": summary.model_sha256,
            "base_model": f"{summary.base_model}@{summary.base_revision}",
            "dataset": summary.dataset_name,
            "dataset_sha256": summary.dataset_sha256,
            "config_sha256": run["config_sha256"],
            "source_sha256": run["source_sha256"],
            "code_commit": commit,
            "device": summary.device,
            "verdict": summary.verdict,
            "recommendation": summary.recommendation,
            **{f"version.{k}": v for k, v in run["versions"].items()},
        }
        client.log_batch(
            run_id,
            metrics=logged,
            params=[Param(k, str(v)) for k, v in run["config"].items()],
            tags=[RunTag(k, v) for k, v in tags.items()],
        )
        for path in (run_path, evaluation_path):
            client.log_artifact(run_id, str(path), "receipts")
        client.log_artifacts(run_id, str(model_dir), "model")
        if not client.search_registered_models(f"name = '{summary.name}'"):
            client.create_registered_model(summary.name)
        version = client.create_model_version(
            summary.name,
            source=f"{created.info.artifact_uri}/model",
            run_id=run_id,
            tags={"model_sha256": summary.model_sha256, "recommendation": summary.recommendation},
        )
        size = verify_registered(client, summary.name, version.version, summary.model_sha256)
    except BaseException:
        client.set_terminated(run_id, "FAILED")
        raise
    client.set_registered_model_alias(summary.name, "candidate", version.version)
    client.set_terminated(run_id, "FINISHED")
    return RegistryEntry(
        experiment=EXPERIMENT,
        run_id=run_id,
        registered_model=summary.name,
        registered_version=int(version.version),
        model_sha256=summary.model_sha256,
        artifact_bytes=size,
        artifact_verified_at=datetime.now(UTC),
        dataset_sha256=summary.dataset_sha256,
        config_sha256=run["config_sha256"],
        source_sha256=run["source_sha256"],
        code_commit=commit,
        logged_metrics=len(logged),
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for option in ("--run", "--evaluation", "--model", "--out"):
        parser.add_argument(option, type=Path, required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    entry = register(
        MlflowClient(),
        run_path=args.run,
        evaluation_path=args.evaluation,
        model_dir=args.model,
        commit=args.commit,
    )
    args.out.write_text(entry.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(entry.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
