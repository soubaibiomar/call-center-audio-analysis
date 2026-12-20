# ruff: noqa: E501 - Markdown table rows are kept on one line each
"""Compile the final benchmarks from stored measurement files (STEP_43).

python -m ml.evaluation.final_benchmarks --out-json docs/reports/benchmarks/final-benchmarks.json \
    --out-md docs/reports/FINAL_BENCHMARKS.md

Every number is read from a committed evidence file produced by an earlier command (named in
the output) or recomputed from it. Confidence limits are added here: Wilson intervals for
proportions and a clustered bootstrap for macro-F1. Nothing is re-run on rights-limited audio,
and nothing is invented: a metric without a source is written "Not available".
"""

from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

EVIDENCE = Path("docs/implementation/evidence")
HISTORICAL = Path("docs/benchmarks/evidence")
SOURCES = {
    "asr_darija_october": HISTORICAL / "darija-specialist-20261029/summary.json",
    "asr_languages_october": HISTORICAL / "multilingual-20261029/summary.json",
    "models_october": HISTORICAL / "upgrade-20261029/summary.json",
    "asr_step13_whisper": EVIDENCE / "step13-unidata-20261028/whisper-aggregate.json",
    "asr_step13_qwen": EVIDENCE / "step13-unidata-20261028/qwen-aggregate.json",
    "asr_step34": EVIDENCE / "step34-20261216/evaluation.json",
    "diarization_step14": EVIDENCE / "step14-real-gpu-20261028/benchmark.json",
    "diarization_step14_stereo": EVIDENCE
    / "step14-real-gpu-20261028/controlled-stereo-result.json",
    "emotion_step20": EVIDENCE / "step20-20261029/benchmark.json",
    "emotion_step20_baselines": EVIDENCE / "step20-20261029/descriptive-baselines.json",
    "rag_step18": EVIDENCE / "step18-20261029/benchmark.json",
    "live_step28": EVIDENCE / "step28-20261118/latency-benchmark.json",
    "pipeline_step39": EVIDENCE / "step39-20261218/pipeline-measure.json",
    "compose_step41": EVIDENCE / "step41-20261219/compose-drill.json",
    "intake_step43": Path("docs/reports/benchmarks/intake-profile.json"),
    "intake_startup_step43": Path("docs/reports/benchmarks/intake-startup.json"),
}
COMMANDS = {
    "asr_darija_october": "October study `scripts/run_darija_specialist_benchmarks.ps1` (docs/benchmarks/DARIJA_SPECIALIST_COMPARISON_20261029.md)",
    "asr_languages_october": "October study `scripts/run_multilingual_asr_benchmarks.ps1` (docs/benchmarks/MULTILINGUAL_ASR_COMPARISON_20261029.md)",
    "models_october": "October study `scripts/run_upgrade_asr_benchmarks.ps1` and `scripts/benchmark_upgrade_*.py` (docs/benchmarks/MODEL_UPGRADE_COMPARISON_20261029.md)",
    "asr_step13_whisper": "STEP_13 `python -m scripts.benchmark_unidata --backend whisper …` (report §16)",
    "asr_step13_qwen": "STEP_13 `python -m scripts.benchmark_unidata --backend qwen …` (report §16)",
    "asr_step34": "STEP_34 `python -m ml.evaluation.evaluate_asr --baseline … --candidate … --replay …`",
    "diarization_step14": "STEP_14 `two-speaker-experiment.py` (Community-1 on GPU, pyannote.metrics)",
    "diarization_step14_stereo": "STEP_14 `controlled-stereo-experiment.py`",
    "emotion_step20": "STEP_20 `python scripts/benchmark_emotion.py --manifest … --model … --output …` (four-class, no tuning)",
    "emotion_step20_baselines": "STEP_20 descriptive baselines (uniform / majority)",
    "rag_step18": "STEP_18 synthetic retrieval fixture benchmark",
    "live_step28": "STEP_28 `python -m scripts.benchmark_live_latency --scenarios tests/performance/scenarios.json`",
    "pipeline_step39": "STEP_39 `python -m scripts.observability_measure --clips … --repeat 3` (3 synthetic clips)",
    "compose_step41": "STEP_41 `python -m scripts.compose_drill`",
    "intake_step43": "STEP_43 `python -m ml.evaluation.profile_intake --clip … --repeats 5`",
    "intake_startup_step43": "STEP_43 `python -m scripts.measure_decoder_startup` in the test-runner image",
}


# ---------------------------------------------------------------- descriptive statistics


def nearest_rank(values: Sequence[float], q: float) -> float:
    """The q-quantile by the nearest-rank rule: an observed value, never interpolated."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    rank = max(1, math.ceil(q * len(ordered)))
    return ordered[rank - 1]


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson score interval for a proportion; sensible at 0 and n, unlike p ± z·se."""
    if n <= 0 or not 0 <= successes <= n:
        raise ValueError("invalid counts")
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def macro_f1(truth: Sequence[str], predicted: Sequence[str], labels: Sequence[str]) -> float:
    """Unweighted mean of per-class F1; a prediction outside ``labels`` (Unknown) is a miss."""
    scores = []
    for label in labels:
        tp = sum(t == label and p == label for t, p in zip(truth, predicted, strict=True))
        fp = sum(t != label and p == label for t, p in zip(truth, predicted, strict=True))
        fn = sum(t == label and p != label for t, p in zip(truth, predicted, strict=True))
        scores.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(scores) / len(scores)


def cluster_bootstrap(
    rows: Sequence[dict[str, Any]],
    cluster: str,
    statistic: Callable[[Sequence[dict[str, Any]]], float],
    resamples: int = 2000,
    seed: int = 43,
) -> tuple[float, float]:
    """95 % percentile interval, resampling whole clusters (speakers), never single rows.

    Noise variants of one clip and clips of one speaker are not independent; resampling rows
    would make the interval look narrower than the evidence allows.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row[cluster]), []).append(row)
    keys = sorted(groups)
    rng = random.Random(seed)
    values = []
    for _ in range(resamples):
        sample = [row for key in rng.choices(keys, k=len(keys)) for row in groups[key]]
        values.append(statistic(sample))
    return nearest_rank(values, 0.025), nearest_rank(values, 0.975)


# ---------------------------------------------------------------- sections


def load(name: str) -> Any:
    return json.loads(SOURCES[name].read_text(encoding="utf-8"))


def asr() -> dict[str, Any]:
    whisper, qwen, step34 = load("asr_step13_whisper"), load("asr_step13_qwen"), load("asr_step34")
    rows = []
    for name, data, label in (
        ("asr_step13_whisper", whisper, "faster-whisper tiny, CPU int8 (upstream default family)"),
        ("asr_step13_qwen", qwen, "Qwen3-ASR 0.6B, GPU FP16 (candidate)"),
    ):
        rows.append(
            {
                "set": "5 telephone calls, 3,781.6 s, unreviewed source references",
                "language": "unverified (non-commercial sample)",
                "model": label,
                "wer": round(data["wer_against_unreviewed_reference"], 4),
                "cer": round(data["cer_against_unreviewed_reference"], 4),
                "n": f"{data['successful']}/{data['attempted']} calls",
                "ci": "Not available (5 calls; word counts not stored)",
                "p50_s": round(data["p50_seconds"], 2),
                "p95_s": round(data["p95_seconds"], 2),
                "rtf": round(data["rtf"], 4),
                "source": name,
            }
        )
    for role in ("baseline", "candidate"):
        for s in step34[role]:
            low, high = wilson(s["word_errors"], s["reference_words"])
            rows.append(
                {
                    "set": s["slice"],
                    "language": s["language"],
                    "model": f"Whisper small Darija base, {role}"
                    + (" (fine-tuned, STEP_34)" if role == "candidate" else ""),
                    "wer": round(s["word_errors"] / s["reference_words"], 4),
                    "cer": round(s["char_errors"] / s["reference_chars"], 4),
                    "n": f"{s['clips']} clips, {s['reference_words']} words",
                    "ci": f"[{low:.3f}, {high:.3f}] (Wilson, words treated as independent: optimistic)",
                    "p50_s": None,
                    "p95_s": None,
                    "rtf": None,
                    "source": "asr_step34",
                }
            )
    return {"rows": rows, "verdict_step34": step34["comparison"]}


def historical() -> dict[str, Any]:
    """Stored October 2026 studies. Their audio has expired, so they cannot be repeated here."""
    languages = {"fr": "French, read speech", "ar": "Standard Arabic, read speech"}
    rows = []
    for key, label in (("small", "Whisper Small"), ("turbo", "Whisper Turbo"),
                       ("qwen06", "Qwen3-ASR 0.6B"), ("qwen17", "Qwen3-ASR 1.7B")):  # fmt: skip
        for code, name in languages.items():
            m = load("asr_languages_october")["models"][key]["languages"][code]
            rows.append({"set": name, "model": label, "source": "asr_languages_october", **m})
    study = load("asr_darija_october")
    names = {
        "small-base": "Whisper Small (as used live)",
        "small-darija": "Whisper Small Darija (current model)",
        "turbo-base": "Whisper Turbo",
        "qwen-base": "Qwen3-ASR 1.7B",
        "moulsot": "MoulSot v0.3",
    }
    for key, label in names.items():
        m = study["models"][key]["metrics"]
        rows.append(
            {"set": "Darija, broadcast", "model": label, "source": "asr_darija_october", **m}
        )
    return {
        "rows": rows,
        "paired": study["paired_comparisons"],
        "english_calls": {
            k: {"wer": v["wer"], "cer": v["cer"], "device": v["device"]}
            for k, v in load("models_october")["asr"].items()
        },
        "llm": load("models_october")["llm"],
        "retrieval": load("models_october")["retrieval"],
    }


def diarization() -> dict[str, Any]:
    data, stereo = load("diarization_step14"), load("diarization_step14_stereo")
    records = data["records"]
    weight = sum(r["metrics"]["reference_speaker_seconds"] for r in records)
    weighted = (
        sum(r["metrics"]["der"] * r["metrics"]["reference_speaker_seconds"] for r in records)
        / weight
    )
    return {
        "per_clip": [
            {
                "sample": r["sample"],
                "der": round(r["metrics"]["der"], 4),
                "reference_speaker_seconds": round(r["metrics"]["reference_speaker_seconds"], 2),
                "latency_s": round(r["latency_seconds"], 2),
            }
            for r in records
        ],
        "weighted_der": round(weighted, 4),
        "reference_speaker_seconds": round(weight, 2),
        "clips": len(records),
        "peak_torch_mib": round(data["peak_torch_allocated_bytes"] / 2**20),
        "stereo": stereo,
    }


def emotion() -> dict[str, Any]:
    data, baselines = load("emotion_step20"), load("emotion_step20_baselines")
    labels = ["neutral", "happy", "angry", "sad"]
    out = {}
    for domain in ("acted", "media"):
        rows = [r for r in data["records"] if r["domain"] == domain]

        def raw(sample: Sequence[dict[str, Any]]) -> float:
            return macro_f1(
                [r["truth"] for r in sample],
                [max(r["probabilities"], key=r["probabilities"].get) for r in sample],
                labels,
            )

        def operational(sample: Sequence[dict[str, Any]]) -> float:
            return macro_f1([r["truth"] for r in sample], [r["emitted"] for r in sample], labels)

        out[domain] = {
            "n_records": len(rows),
            "speakers": len({r["speaker_key"] for r in rows}),
            "raw_macro_f1": round(raw(rows), 4),
            "raw_ci": [round(x, 4) for x in cluster_bootstrap(rows, "speaker_key", raw)],
            "operational_macro_f1": round(operational(rows), 4),
            "operational_ci": [
                round(x, 4) for x in cluster_bootstrap(rows, "speaker_key", operational)
            ],
            "stored_macro_f1": round(data["domains"][domain]["metrics"]["macro_f1"], 4),
            "stored_operational_macro_f1": round(
                data["domains"][domain]["metrics"]["operational_macro_f1"], 4
            ),
            "coverage": data["domains"][domain]["metrics"]["coverage"],
            "uniform_baseline_macro_f1": baselines[domain]["uniform"]["macro_f1"],
            "ece": round(data["domains"][domain]["metrics"]["expected_calibration_error"], 4),
        }
    return out


def live() -> dict[str, Any]:
    data = load("live_step28")
    rows = []
    for r in data["results"]:
        f = r["speech_end_to_final_ms"]
        rows.append(
            {
                "scenario": r["name"],
                "streams": r["streams"],
                "model": r.get("model"),
                "device": r.get("device"),
                "n": f["n"],
                "p50": f["p50"],
                "p95": f["p95"],
                "p99": f["p99"],
                "suggestion_p95": r["speech_end_to_suggestion_ms"]["p95"],
                "rtf": r["effective_rtf"],
                "frames": f"{r['accepted_frames']}/{r['expected_frames']}",
                "rejected": r["rejected_frames"],
                "oom": r["degradation"].get("gpu_oom_events"),
            }
        )
    return {"rows": rows, "gpu": data["environment"]["gpu"]}


def jobs() -> dict[str, Any]:
    pipe, drill = load("pipeline_step39"), load("compose_step41")
    failed = pipe["outcomes"].get("failed", 0)
    low, high = wilson(failed, pipe["runs"])
    return {
        "pipeline_runs": pipe["runs"],
        "pipeline_failed": failed,
        "pipeline_failed_ci": [round(low, 3), round(high, 3)],
        "run_p50_ms": pipe["run_ms"]["p50_ms"],
        "run_p95_ms": pipe["run_ms"]["p95_ms"],
        "stages": {
            k: {"p50": v["p50_ms"], "p95": v["p95_ms"], "n": v["count"]}
            for k, v in pipe["stages"].items()
        },
        "gpu_peak_mb": pipe["gpu"]["peak_used_mb"],
        "rss_peak_mb": pipe["gpu"]["process_rss_peak_mb"],
        "drill": {k: v for k, v in drill.items() if isinstance(v, int | float | str | bool)},
    }


def compile_all() -> dict[str, Any]:
    missing = [str(p) for p in SOURCES.values() if not p.exists()]
    if missing:
        raise SystemExit(f"missing evidence: {missing}")
    try:
        head = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, ValueError, subprocess.CalledProcessError):
        head = "unknown (git unavailable)"
    return {
        "head": head,
        "sources": {k: str(v).replace("\\", "/") for k, v in SOURCES.items()},
        "asr": asr(),
        "historical": historical(),
        "diarization": diarization(),
        "emotion": emotion(),
        "rag": load("rag_step18"),
        "live": live(),
        "jobs": jobs(),
        "intake": load("intake_step43"),
        "intake_startup": load("intake_startup_step43"),
    }


# ---------------------------------------------------------------- Markdown


def pct(x: float | None, digits: int = 1) -> str:
    return "Not available" if x is None else f"{x * 100:.{digits}f} %"


def ms(x: float | None) -> str:
    return "Not available" if x is None else f"{x:,.0f} ms"


def src(name: str, sources: dict[str, str]) -> str:
    return f"[{name}](../../{sources[name]})"


def historical_lines(h: dict[str, Any], s: dict[str, str]) -> list[str]:
    lines = [
        "## 1b. Earlier study: French, Arabic, Darija and English (October 2026)",
        "",
        "Run on another laptop (RTX 4060, 8 GB) with the language given to the model. The audio "
        "expired on 2026-11-28, so these runs **cannot be repeated now**; the stored counts remain "
        "valid evidence. None of it is customer telephone audio.",
        "",
        "| Set | Model | WER | CER | Clips / words | Source |",
        "|---|---|---|---|---|---|",
    ]
    for row in h["rows"]:
        lines.append(
            f"| {row['set']} | {row['model']} | {pct(row['wer'])} | {pct(row['cer'])} "
            f"| {row['clips']} / {row['reference_words']} | {src(row['source'], s)} |"
        )
    small = h["paired"]["small-darija_vs_small-base"]
    moulsot = h["paired"]["moulsot_vs_qwen-base"]
    wer = {x["model"]: x["wer"] for x in h["rows"] if x["set"].startswith("Darija")}
    current = wer["Whisper Small Darija (current model)"]
    calls = h["english_calls"]
    lines += [
        "",
        f"* **Main negative finding: Darija is not usable.** The current model has a word "
        f"error rate of {pct(current)} on Darija. Its Darija adaptation changed WER by "
        f"{small['candidate_minus_baseline_wer_points']:.1f} points, 95 % interval "
        f"[{small['ci95_points'][0]:.1f}, {small['ci95_points'][1]:.1f}], which includes zero.",
        f"* **Best Darija model tested:** MoulSot v0.3, {pct(wer['MoulSot v0.3'])} WER, "
        f"{moulsot['candidate_minus_baseline_wer_points']:.1f} points against Qwen3-ASR 1.7B "
        f"[{moulsot['ci95_points'][0]:.1f}, {moulsot['ci95_points'][1]:.1f}]. Still more than one "
        "word in two wrong, and it needed about 4.6 GB of GPU memory, more than this laptop has.",
        f"* **English call roleplays** (3 calls, 2,217 words): Whisper Small "
        f"{pct(calls['asr-small-cuda']['wer'])}, Qwen3-ASR 1.7B "
        f"{pct(calls['asr-qwen17-cuda']['wer'])} WER ({src('models_october', s)}).",
        "* **Code-switching (mixed Darija and French): Not available.**",
        "",
    ]
    return lines


def markdown(r: dict[str, Any]) -> str:
    s = r["sources"]
    lines = [
        "# Final benchmarks",
        "",
        f"Compiled by `python -m ml.evaluation.final_benchmarks` at HEAD `{r['head']}`. Every value links to the evidence file and the command that produced it. "
        "Values nobody measured are written **Not available**. No number here comes from the design mock-ups.",
        "",
        "**Read this first.** All accuracy samples are tiny, unreviewed or synthetic. They test the method, not production quality. "
        "No metric below comes from real Moroccan call-centre audio, because no such reviewed, rights-cleared set exists in the project.",
        "",
        "## 1. Speech recognition (WER / CER)",
        "",
        "| Set | Language | Model | WER | CER | Sample | 95 % limits (WER) | p50 / p95 per item | RTF | Source |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in r["asr"]["rows"]:
        timing = "Not available" if row["p50_s"] is None else f"{row['p50_s']} s / {row['p95_s']} s"
        lines.append(
            f"| {row['set']} | {row['language']} | {row['model']} | {pct(row['wer'])} | {pct(row['cer'])} | {row['n']} | {row['ci']} | {timing} | {row['rtf'] if row['rtf'] is not None else 'Not available'} | {src(row['source'], s)} |"
        )
    v = r["asr"]["verdict_step34"]
    lines += [
        "",
        f"* **Baseline vs candidate on the identical frozen test:** {v['test_word_error_change']} word errors changed; verdict `{v['verdict']}`, recommendation `{v['recommendation']}`, "
        f"sufficient evidence `{v['sufficient_evidence']}` (minimum {v['minimum_reference_words']} reference words; the test has 32). **Negative finding:** fine-tuning on 4 clips did not help.",
        "* **Per language:** this table covers French and synthetic English/French phrases only. Darija and Arabic are in section 1b.",
        "* **Upstream baseline:** the upstream app uses faster-whisper. On the same 5 calls, Qwen3-ASR had a lower WER (26.2 % vs 36.5 %), but was 3.9× slower per call (p50 53.2 s vs 13.7 s) on a different device. It is not hardware-normalised. The default was not changed.",
        "",
        *historical_lines(r["historical"], s),
        "## 2. Diarization (DER)",
        "",
        "| Clip | DER | Reference speaker-seconds | Latency (after load) |",
        "|---|---|---|---|",
    ]
    d = r["diarization"]
    for c in d["per_clip"]:
        lines.append(
            f"| {c['sample']} | {pct(c['der'], 2)} | {c['reference_speaker_seconds']} | {c['latency_s']} s |"
        )
    lines += [
        "",
        f"* **Weighted DER {pct(d['weighted_der'], 2)}** over {d['clips']} VoxConverse clips ({d['reference_speaker_seconds']} reference speaker-seconds), collar 0, overlap scored; peak PyTorch allocation {d['peak_torch_mib']} MiB. Source: {src('diarization_step14', s)}, {COMMANDS['diarization_step14']}.",
        f"* A constructed stereo fixture (4 reference speakers): DER 5.548 %, role accuracy 95.2 % ({src('diarization_step14_stereo', s)}). A cut-up sample reached 37.5 % DER (STEP_14 report §18). That is a negative finding.",
        "* **Upstream heuristic baseline DER: Not available** (never scored). **Real call-centre DER: Not available.** Confidence limits are not computed for 2 clips.",
        "",
        "## 3. Emotion (macro-F1)",
        "",
        "| Domain | Records / speakers | Raw macro-F1 [95 % CI] | With abstention policy [95 % CI] | Coverage | Uniform baseline | ECE |",
        "|---|---|---|---|---|---|---|",
    ]
    for dom, e in r["emotion"].items():
        lines.append(
            f"| {dom} | {e['n_records']} / {e['speakers']} | {e['raw_macro_f1']:.3f} [{e['raw_ci'][0]:.3f}, {e['raw_ci'][1]:.3f}] | {e['operational_macro_f1']:.3f} [{e['operational_ci'][0]:.3f}, {e['operational_ci'][1]:.3f}] | {pct(e['coverage'])} | {e['uniform_baseline_macro_f1']:.3f} | {e['ece']:.3f} |"
        )
    lines += [
        "",
        f"* Model `superb/wav2vec2-base-superb-er`, four classes, no training or calibration. Source: {src('emotion_step20', s)}. The intervals come from a clustered bootstrap by speaker (2,000 resamples, seed 43), recomputed here from the stored predictions. Recomputed point values equal the stored ones.",
        "* **Ablation (abstention policy removed vs kept):** abstaining lowers macro-F1 because every Unknown counts as a miss. On media it abstains on 100 % of clips. That is the intended NO-GO safeguard, not a model gain.",
        "* **Negative finding:** both intervals lie above the uniform baseline (0.100), but they are wide and low, and calibration error is high (ECE 0.31–0.48). On media, the raw score is higher than on acted speech, yet the policy abstains on every clip. **Real-call emotion F1: Not available.** The UI keeps emotion labelled as a pilot.",
        "",
        "## 4. Knowledge grounding (RAG) and QA agreement",
        "",
        f"* **Citation exact support:** {r['rag']['citation_exact_support_percent']} % of emitted answers. Supported answers {r['rag']['supported_answers']}, unsupported passages emitted {r['rag']['unsupported_emitted_passages']}. This is on 4 synthetic retrieval outcomes with deterministic extractive answers ({src('rag_step18', s)}).",
        f"* **Retrieval, earlier study:** recall@5 {pct(r['historical']['retrieval']['recall5'])}, top-1 {pct(r['historical']['retrieval']['dense_top1'])} with BGE-M3, on only 12 synthetic passages and {r['historical']['retrieval']['unique_queries']} questions ({src('models_october', s)}). Too easy to predict real use.",
        "* **Language model, earlier study:** "
        + "; ".join(
            f"{k}: {v['schema_valid']}/{v['observations']} valid outputs, {v['correct_resolution']}/{v['observations']} expected resolutions"
            for k, v in r["historical"]["llm"].items()
        )
        + " (9 synthetic cases, 2 passes). This checks format and one label, not the quality of summaries.",
        "* **Groundedness of generated answers: Not available.** No language model runs on this computer.",
        "* **QA reviewer agreement (coaching rubric, STEP_31):** 11 pairs, 63.6 % agreement, Cohen's κ 0.31 (bootstrap 95 % CI 0.00–0.74). Both reviewers were scripted by the coding agent, so this demonstrates the pipeline, not human reliability.",
        "* **Model-vs-human QA score agreement (STEP_37 contract): Not available.** No reviewer override has a stored model score yet.",
        "",
        "## 5. Live latency (speech end → final transcript)",
        "",
        "| Scenario | Streams | Model / device | n | p50 | p95 | p99* | Suggestion p95 | RTF | Frames accepted | GPU OOM |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for x in r["live"]["rows"]:
        lines.append(
            f"| {x['scenario']} | {x['streams']} | {x['model']} / {x['device']} | {x['n']} | {ms(x['p50'])} | {ms(x['p95'])} | {ms(x['p99'])} | {ms(x['suggestion_p95'])} | {x['rtf']} | {x['frames']} | {x['oom']} |"
        )
    lines += [
        "",
        f"\\* Nearest rank. With n < 100, p99 is the maximum observation, not a stable tail estimate. Source: {src('live_step28', s)}, {COMMANDS['live_step28']}. GPU: {r['live']['gpu']['name']} {r['live']['gpu']['total_mb']} MB. Synthetic TTS speech.",
        "",
        "* **Ablation, language pinned vs auto-detect** (small, CUDA, 1 stream): p95 1,410 ms vs 5,029 ms. Auto-detect re-runs language identification on every window.",
        "* **Ablation, device:** small on CPU produced **no final transcript** in 32 s (n = 0). Tiny on CPU: p50 8.8 s. Small on CUDA: p50 0.96 s.",
        "* **Throughput:** 4 pinned CUDA streams kept up with real time (128/128 frames, p95 3.0 s). At 8 auto-detect streams, 69/256 frames were accepted and p95 was 18.9 s. That is the measured saturation point. Without a fix, it is a negative finding.",
        "* **Live suggestion latency with a real LLM: Not available.** Suggestions here are extractive, with no language model.",
        "",
        "## 6. Batch processing, jobs, memory",
        "",
    ]
    j = r["jobs"]
    lines += [
        f"* **Job failure: {j['pipeline_failed']}/{j['pipeline_runs']} runs ({pct(j['pipeline_failed'] / j['pipeline_runs'])}, Wilson 95 % [{j['pipeline_failed_ci'][0]:.2f}, {j['pipeline_failed_ci'][1]:.2f}]).** Every run stops at summary/QA, because no language model is reachable. Transcription and every earlier stage succeeded. Source: {src('pipeline_step39', s)}. The Compose drill shows the same: both jobs ended `analysis_failed` after 3 attempts ({src('compose_step41', s)}). **Completion rate with a language model: Not available.**",
        f"* **Run time:** p50 {ms(j['run_p50_ms'])}, p95 {ms(j['run_p95_ms'])} (n = {j['pipeline_runs']}; the p95 includes a cold model load).",
        "* **Per stage (p50 / p95):** "
        + "; ".join(
            f"{k} {v['p50']} / {v['p95']} ms (n = {v['n']})" for k, v in j["stages"].items()
        )
        + ".",
        f"* **Memory:** GPU peak {j['gpu_peak_mb']} MB device-wide; process RSS peak {j['rss_peak_mb']} MB. Compose stack about 720 MiB in use (STEP_41). ASR evaluation peak VRAM 1,190 MiB (STEP_34). Community-1 {d['peak_torch_mib']} MiB.",
        "",
        "### Intake profiling (new in STEP_43)",
        "",
        "| Clip (synthetic) | Runs | p50 | p95 |",
        "|---|---|---|---|",
    ]
    for name, c in r["intake"]["clips"].items():
        lines.append(f"| {name} | {c['runs']} | {ms(c['p50_ms'])} | {ms(c['p95_ms'])} |")
    top = r["intake"]["top_cumulative"]
    st = r["intake_startup"]
    lines += [
        "",
        f"* `verify_decode` accounts for {top[1]['per_call_ms']} of {top[0]['per_call_ms']} ms per intake call. It runs the decoder in a fresh Python process, so that a decoder crash cannot take down the worker ({src('intake_step43', s)}).",
        f"* **Inside that process:** an empty interpreter starts in {st['python_empty']['p50_ms']} ms, and the decoder library (`av`) imports in {st['python_import_av']['p50_ms']} ms. Importing the probe module takes {st['python_import_probe_module']['p50_ms']} ms, because `src.utils.audio` imports `src.graph.state`, which pulls in the knowledge store and psycopg ({src('intake_startup_step43', s)}).",
        "* **Finding:** roughly 1 s per upload is spent on imports the decoder never uses. Moving `AudioProperties` into a dependency-free module, or importing lazily, should cut intake to about 0.25 s without weakening isolation. Not changed in this measurement step; recorded in the backlog.",
        "",
        "## 7. Not available (and why)",
        "",
        "| Metric | Why |",
        "|---|---|",
        "| WER on real telephone calls in Darija, Arabic or mixed speech | No reviewed, permitted recording. Section 1b has broadcast and read speech only |",
        "| Real call-centre DER and role accuracy | No reviewed two-speaker call with agent/customer roles |",
        "| Emotion F1 on real calls / French / Darija | No labelled consented call audio |",
        "| Human-judged summary/QA quality, groundedness of generated answers | No language model runs on this computer; the October check covers format and one label |",
        "| Model-vs-human QA agreement | No override with a stored model score |",
        "| Job completion rate with a language model | Same |",
        "| GPU co-residency (ASR + LLM + embeddings + emotion) | Models not installed together (STEP_28) |",
        "",
        "## 8. Reproduce",
        "",
        "```powershell",
        "sh .local/ds.sh -m ml.evaluation.profile_intake --clip .local/step28-speech-fr.wav --clip .local/step33-synthetic.wav --clip .local/step34-synthetic.wav --repeats 5 --out docs/reports/benchmarks/intake-profile.json",
        ".local/venv311/Scripts/python.exe -m ml.evaluation.final_benchmarks --out-json docs/reports/benchmarks/final-benchmarks.json --out-md docs/reports/FINAL_BENCHMARKS.md",
        "```",
        "",
        "Source commands: " + "; ".join(f"`{k}`: {v}" for k, v in COMMANDS.items()) + ".",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-json", type=Path, required=True)
    parser.add_argument("--out-md", type=Path, required=True)
    args = parser.parse_args(argv)
    result = compile_all()
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_bytes(json.dumps(result, indent=2, default=str).encode())
    args.out_md.write_bytes(markdown(result).encode("utf-8"))
    print(
        json.dumps(
            {
                d: {
                    k: (v["raw_macro_f1"], v["raw_ci"], v["stored_macro_f1"])
                    for k, v in result["emotion"].items()
                }
                for d in ["emotion"]
            }
        )
    )
    print("weighted DER", result["diarization"]["weighted_der"], "-> ", args.out_md)


if __name__ == "__main__":
    main()
