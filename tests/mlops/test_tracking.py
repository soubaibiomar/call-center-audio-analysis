"""MLflow logging and registration against a real local store (runs in the MLflow image)."""

import pytest

mlflow = pytest.importorskip("mlflow")

from ml.registry.entry import Provenance, provenance  # noqa: E402
from ml.registry.tracking import ArtifactMismatchError, register, verify_registered  # noqa: E402
from tests.mlops.receipts import SHA, write  # noqa: E402

COMMIT = "1" * 40


@pytest.fixture
def store(tmp_path):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}")
    client.create_experiment("asr-fine-tuning", (tmp_path / "artifacts").as_uri())

    def log(folder, **options):
        run, evaluation, model = write(tmp_path / folder, **options)
        return register(
            client, run_path=run, evaluation_path=evaluation, model_dir=model, commit=COMMIT
        )

    return client, log, tmp_path


def test_a_run_is_queryable_with_its_lineage_and_scores(store):
    client, log, _ = store
    entry = log("one")
    experiment = client.get_experiment_by_name("asr-fine-tuning").experiment_id
    found = client.search_runs([experiment], f"tags.dataset_sha256 = '{SHA['dataset']}'")
    assert [r.info.run_id for r in found] == [entry.run_id]
    run = found[0]
    assert run.data.tags["code_commit"] == COMMIT and run.data.params["seed"] == "34"
    assert run.data.metrics["demo:test.baseline.wer"] == 0.5
    assert run.data.metrics["demo:test.candidate.wer"] == 0.4
    history = client.get_metric_history(entry.run_id, "validation_loss")
    assert [(m.step, m.value) for m in history] == [(0, 2.0), (1, 1.4), (2, 1.2)]


def test_a_candidate_points_to_verified_weights_and_is_not_a_champion(store):
    client, log, _ = store
    entry = log("one")
    model = client.get_registered_model("pilot")
    assert {k: int(v) for k, v in model.aliases.items()} == {"candidate": 1}
    assert entry.uri == "models:/pilot/1" and entry.alias == "candidate"
    assert verify_registered(client, "pilot", "1", entry.model_sha256) == entry.artifact_bytes


def test_changed_weights_are_detected(store):
    client, log, root = store
    entry = log("one")
    next((root / "artifacts").rglob("model.safetensors")).write_bytes(b"something else")
    with pytest.raises(ArtifactMismatchError, match="stored weights differ"):
        verify_registered(client, "pilot", "1", entry.model_sha256)


def test_refused_models_never_reach_the_registry(store):
    client, log, root = store
    run, evaluation, model = write(root / "bad")
    (model / "model.safetensors").write_bytes(b"other weights")

    def attempt():
        register(client, run_path=run, evaluation_path=evaluation, model_dir=model, commit=COMMIT)

    with pytest.raises(ArtifactMismatchError, match="local weights differ"):
        attempt()
    (model / "training_args.bin").write_bytes(b"pickle")
    with pytest.raises(ArtifactMismatchError, match="can run code"):
        attempt()
    assert client.search_registered_models() == []
    log("one")
    with pytest.raises(ValueError, match="already logged"):
        log("again")


def test_provenance_counts_missing_entries(store):
    entry = store[1]("one")
    assert provenance([entry]).percent == 100
    assert provenance([entry, None]).model_dump() == {"recorded": 5, "required": 10, "percent": 50}
    assert Provenance(recorded=0, required=0).percent is None
