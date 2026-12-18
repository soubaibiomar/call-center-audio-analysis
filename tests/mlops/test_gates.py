"""A candidate passes only when every criterion was measured and met."""

import pytest

from ml.registry.entry import RegistryEntry
from ml.registry.gates import ServingCheck, ServingMeasurement, evaluate, load_policy
from ml.training.summary import TrainingSummary, summarize
from tests.mlops.receipts import SHA, write

POLICY = load_policy()


def scored(root, **options):
    run, evaluation, _ = write(root, **options)
    return summarize(run, evaluation)


def complete(summary):
    """The same scores with the two remaining languages measured."""
    extra = [
        summary.slices[1].model_dump() | {"slice": f"old:{lang}", "language": lang}
        for lang in ("ar", "ary")
    ]
    return TrainingSummary.model_validate(
        summary.model_dump() | {"slices": [s.model_dump() for s in summary.slices] + extra}
    )


def entry(summary, sha=None):
    return RegistryEntry(
        experiment="asr-fine-tuning", run_id="a" * 32, registered_model="pilot",
        registered_version=1, model_sha256=sha or summary.model_sha256, artifact_bytes=10,
        artifact_verified_at="2026-12-17T10:00:00Z", dataset_sha256=SHA["dataset"],
        config_sha256=SHA["config"], source_sha256=SHA["source"], code_commit="1" * 40,
        logged_metrics=5,
    )  # fmt: skip


def serving(summary, **change):
    base = {"clips": 20, "errors": 0, "load_seconds": 2, "p50_seconds": 0.4, "p95_seconds": 0.6,
            "p95_real_time_factor": 0.2, "peak_vram_mib": 1500, "device": "gpu"}  # fmt: skip
    return ServingCheck(
        baseline=ServingMeasurement(model_sha256=SHA["base"], **base),
        candidate=ServingMeasurement(**({"model_sha256": summary.model_sha256} | base | change)),
    )


def failing(report):
    return {g.name: g.status for g in report.gates if g.status != "passed"}


def test_a_fully_measured_better_candidate_passes(tmp_path):
    summary = complete(scored(tmp_path, words=2000))
    report = evaluate(summary, entry(summary), serving(summary), POLICY)
    assert report.passed and failing(report) == {}


def test_a_small_pilot_is_refused(tmp_path):
    summary = scored(tmp_path, words=20)
    report = evaluate(summary, entry(summary), serving(summary), POLICY)
    assert failing(report) == {
        "sufficient_evidence": "failed",
        "language_coverage": "not_measured",
    }


def test_a_language_regression_is_refused_even_if_the_test_improves(tmp_path):
    summary = complete(scored(tmp_path, words=2000, candidate=(5, 3)))
    report = evaluate(summary, entry(summary), serving(summary), POLICY)
    assert summary.verdict == "better_on_test"
    assert failing(report)["no_slice_regression"] == "failed"


def test_nothing_measured_means_nothing_passed(tmp_path):
    summary = complete(scored(tmp_path, words=2000))
    report = evaluate(summary, None, None, POLICY)
    assert set(failing(report)) == {
        "artifact_integrity",
        "serving_health",
        "latency",
        "gpu_memory",
    }
    assert set(failing(report).values()) == {"not_measured"}


@pytest.mark.parametrize(
    ("change", "gate"),
    [
        ({"errors": 1}, "serving_health"),
        ({"clips": 2}, "serving_health"),
        ({"p95_seconds": 0.9}, "latency"),
        ({"p95_real_time_factor": 0.9}, "latency"),
        ({"peak_vram_mib": 4000}, "gpu_memory"),
        ({"model_sha256": "9" * 64}, "gpu_memory"),
    ],
)
def test_each_serving_limit_is_enforced(tmp_path, change, gate):
    summary = complete(scored(tmp_path, words=2000))
    assert gate in failing(evaluate(summary, entry(summary), serving(summary, **change), POLICY))


def test_other_weights_in_the_registry_are_refused(tmp_path):
    summary = complete(scored(tmp_path, words=2000))
    report = evaluate(summary, entry(summary, "8" * 64), serving(summary), POLICY)
    assert failing(report) == {"artifact_integrity": "failed"}
