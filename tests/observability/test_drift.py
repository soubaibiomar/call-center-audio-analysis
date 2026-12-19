"""Measured error and drift indicators are computed and labelled separately; alarms obey limits."""

import json
from collections import Counter
from pathlib import Path

import yaml

from services.observability.drift import alarm, load_thresholds, plain, psi, word_errors

ROOT = Path(__file__).resolve().parents[2]


def test_word_errors_count_substitutions_insertions_and_deletions():
    assert word_errors(plain("Bonjour, je veux payer."), plain("bonjour je veux payer")) == 0
    assert word_errors(["a", "b", "c"], ["a", "x", "c", "d"]) == 2
    assert word_errors(["a", "b"], []) == 2


def test_population_stability_index_is_zero_for_the_same_mix_and_grows_with_change():
    same = Counter({"fr": 30, "ar": 20})
    assert psi(same, same) == 0
    assert psi(Counter({"fr": 5, "ar": 45}), same) > 0.25


def test_alarm_states_need_enough_samples():
    assert alarm("x", 0.5, 0.1, 5, 20).state == "insufficient_data"
    assert alarm("x", None, 0.1, 50, 20).state == "insufficient_data"
    assert alarm("x", 0.5, 0.1, 50, 20).state == "firing"
    assert alarm("x", 0.1, 0.1, 50, 20).state == "normal"


def test_prometheus_alert_rules_use_the_same_thresholds():
    thresholds = load_thresholds()
    rules = yaml.safe_load((ROOT / "infrastructure/monitoring/alerts.yml").read_text())
    exprs = {r["alert"]: r["expr"] for g in rules["groups"] for r in g["rules"]}
    assert f"> {thresholds.job_p95_seconds:g}" in exprs["Project28JobP95High"]
    assert f"> {thresholds.error_rate:g}" in exprs["Project28ServerErrorsHigh"]
    assert f"> {thresholds.gpu_memory_ratio:g}" in exprs["Project28GpuMemoryHigh"]
    scrape = yaml.safe_load((ROOT / "infrastructure/monitoring/prometheus.yml").read_text())
    job = scrape["scrape_configs"][0]
    assert job["metrics_path"] == "/api/v1/observability/metrics"
    assert job["authorization"]["credentials_file"].startswith("/run/secrets/")
    assert json.loads((ROOT / "infrastructure/monitoring/thresholds.json").read_text())["window"]
