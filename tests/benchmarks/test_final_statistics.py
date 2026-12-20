"""Statistics behind docs/reports/FINAL_BENCHMARKS.md (STEP_43)."""

import math

import pytest

from ml.evaluation.final_benchmarks import (
    cluster_bootstrap,
    compile_all,
    macro_f1,
    markdown,
    nearest_rank,
    wilson,
)


def test_nearest_rank_returns_observed_values():
    values = [5.0, 1.0, 3.0, 2.0, 4.0]
    assert nearest_rank(values, 0.5) == 3.0
    assert nearest_rank(values, 0.95) == 5.0  # small n: p95 and p99 are the maximum
    assert nearest_rank(values, 0.0) == 1.0
    with pytest.raises(ValueError):
        nearest_rank([], 0.5)


def test_wilson_interval_known_values_and_edges():
    low, high = wilson(5, 32)
    assert math.isclose(low, 0.0686, abs_tol=1e-3) and math.isclose(high, 0.3175, abs_tol=1e-3)
    assert wilson(0, 10)[0] == 0.0 and wilson(10, 10)[1] == 1.0
    assert wilson(9, 9)[0] > 0.6  # 9/9 failures still leaves uncertainty
    with pytest.raises(ValueError):
        wilson(3, 2)


def test_macro_f1_counts_unknown_as_a_miss():
    truth = ["a", "a", "b", "b"]
    assert macro_f1(truth, truth, ["a", "b"]) == 1.0
    assert macro_f1(truth, ["a", "Unknown", "b", "b"], ["a", "b"]) == pytest.approx((2 / 3 + 1) / 2)
    assert macro_f1(truth, ["Unknown"] * 4, ["a", "b"]) == 0.0


def test_cluster_bootstrap_is_deterministic_and_resamples_speakers():
    rows = [{"speaker": s, "hit": h} for s, h in [("x", 1), ("x", 1), ("y", 0), ("z", 1)]]

    def mean(sample):
        return sum(r["hit"] for r in sample) / len(sample)

    first = cluster_bootstrap(rows, "speaker", mean, resamples=500, seed=1)
    assert first == cluster_bootstrap(rows, "speaker", mean, resamples=500, seed=1)
    assert 0.0 <= first[0] <= mean(rows) <= first[1] <= 1.0


def test_compiled_values_equal_the_stored_evidence():
    result = compile_all()
    for domain in ("acted", "media"):
        emotion = result["emotion"][domain]
        assert emotion["raw_macro_f1"] == emotion["stored_macro_f1"]
        assert emotion["operational_macro_f1"] == emotion["stored_operational_macro_f1"]
        assert emotion["raw_ci"][0] <= emotion["raw_macro_f1"] <= emotion["raw_ci"][1]
    assert result["diarization"]["weighted_der"] == pytest.approx(0.0443, abs=1e-4)
    assert result["jobs"]["pipeline_failed"] == result["jobs"]["pipeline_runs"] == 9


def test_darija_result_of_the_current_model_is_published():
    result = compile_all()
    rows = {(r["set"], r["model"]): r for r in result["historical"]["rows"]}
    current = rows["Darija, broadcast", "Whisper Small Darija (current model)"]
    assert current["reference_words"] == 1411
    assert current["wer"] == pytest.approx(0.9433, abs=1e-4)
    assert "94.3 %" in markdown(result)
