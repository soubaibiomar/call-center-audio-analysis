"""Small synthetic run and evaluation receipts. Needs no database and no PyTorch."""

import hashlib
import json

SHA = {"dataset": "d" * 64, "config": "e" * 64, "source": "f" * 64, "base": "c" * 64}


def rows(errors, words):
    return [
        {"slice": name, "language": language, "clips": 3, "reference_words": words,
         "word_errors": count, "wer": count / words, "cer": 0.1}
        for (name, language), count in errors.items()
    ]  # fmt: skip


def write(root, *, candidate=(8, 2), words=20, name="pilot"):
    """Baseline has 10 test errors and 2 replay errors. Returns run, evaluation, model dir."""
    model = root / "model"
    model.mkdir(parents=True)
    (model / "model.safetensors").write_bytes(b"weights of " + name.encode())
    (model / "config.json").write_text("{}")
    weights = hashlib.sha256((model / "model.safetensors").read_bytes()).hexdigest()
    run = {
        "status": "completed", "model_sha256": weights, "optimizer_steps": 12, "epochs": 2.0,
        "config": {"name": name, "base_repo": "example/base", "base_revision": "a" * 40,
                   "weights_sha256": SHA["base"], "learning_rate": 1e-5, "seed": 34},
        "config_sha256": SHA["config"], "source_sha256": SHA["source"],
        "dataset": {"name": "demo", "sha256": SHA["dataset"], "train_samples": 4,
                    "validation_samples": 2},
        "parameters": {"trainable": 10, "total": 100}, "train_seconds": 3.5, "device": "cpu",
        "peak_vram_mib": 900, "training_loss_before": 2.5, "validation_loss_before": 2.0,
        "history": [{"epoch": 1.0, "training_loss": 1.5, "validation_loss": 1.4},
                    {"epoch": 2.0, "training_loss": 1.1, "validation_loss": 1.2}],
        "versions": {"python": "3.11", "torch": "2"},
    }  # fmt: skip
    test, replay = ("demo:test", "fr"), ("synthetic:en", "en")
    change = candidate[0] - 10
    verdict = "better_on_test" if change < 0 else "worse_on_test" if change else "no_difference"
    enough = words >= 1000
    better = change < 0 and candidate[1] <= 2 and enough
    evaluation = {
        "dataset_sha256": SHA["dataset"],
        "models": {"baseline": {"weights_sha256": SHA["base"]},
                   "candidate": {"weights_sha256": weights}},
        "baseline": rows({test: 10, replay: 2}, words),
        "candidate": rows({test: candidate[0], replay: candidate[1]}, words),
        "comparison": {
            "test_slice": "demo:test", "sufficient_evidence": enough,
            "verdict": verdict,
            "recommendation": "eligible_for_review" if better else "do_not_promote",
        },
    }  # fmt: skip
    (root / "run.json").write_text(json.dumps(run))
    (root / "evaluation.json").write_text(json.dumps(evaluation))
    return root / "run.json", root / "evaluation.json", model
