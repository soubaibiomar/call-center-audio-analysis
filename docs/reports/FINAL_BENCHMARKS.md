# Final benchmarks

Compiled by `python -m ml.evaluation.final_benchmarks` at HEAD `49d8e5a`. Every value links to the evidence file and the command that produced it. Values nobody measured are written **Not available**. No number here comes from the design mock-ups.

**Read this first.** All accuracy samples are tiny, unreviewed or synthetic. They test the method, not production quality. No metric below comes from real Moroccan call-centre audio, because no such reviewed, rights-cleared set exists in the project.

## 1. Speech recognition (WER / CER)

| Set | Language | Model | WER | CER | Sample | 95 % limits (WER) | p50 / p95 per item | RTF | Source |
|---|---|---|---|---|---|---|---|---|---|
| 5 telephone calls, 3,781.6 s, unreviewed source references | unverified (non-commercial sample) | faster-whisper tiny, CPU int8 (upstream default family) | 36.5 % | 26.3 % | 5/5 calls | Not available (5 calls; word counts not stored) | 13.66 s / 29.07 s | 0.0218 | [asr_step13_whisper](../../docs/implementation/evidence/step13-unidata-20261028/whisper-aggregate.json) |
| 5 telephone calls, 3,781.6 s, unreviewed source references | unverified (non-commercial sample) | Qwen3-ASR 0.6B, GPU FP16 (candidate) | 26.2 % | 17.9 % | 5/5 calls | Not available (5 calls; word counts not stored) | 53.15 s / 126.23 s | 0.0794 | [asr_step13_qwen](../../docs/implementation/evidence/step13-unidata-20261028/qwen-aggregate.json) |
| common-voice-22-fr:test | fr | Whisper small Darija base, baseline | 15.6 % | 10.4 % | 3 clips, 32 words | [0.069, 0.318] (Wilson, words treated as independent: optimistic) | Not available | Not available | [asr_step34](../../docs/implementation/evidence/step34-20261216/evaluation.json) |
| synthetic-call-phrases:en | en | Whisper small Darija base, baseline | 0.0 % | 0.0 % | 8 clips, 82 words | [0.000, 0.045] (Wilson, words treated as independent: optimistic) | Not available | Not available | [asr_step34](../../docs/implementation/evidence/step34-20261216/evaluation.json) |
| synthetic-call-phrases:fr | fr | Whisper small Darija base, baseline | 1.3 % | 0.2 % | 8 clips, 79 words | [0.002, 0.068] (Wilson, words treated as independent: optimistic) | Not available | Not available | [asr_step34](../../docs/implementation/evidence/step34-20261216/evaluation.json) |
| common-voice-22-fr:test | fr | Whisper small Darija base, candidate (fine-tuned, STEP_34) | 15.6 % | 10.4 % | 3 clips, 32 words | [0.069, 0.318] (Wilson, words treated as independent: optimistic) | Not available | Not available | [asr_step34](../../docs/implementation/evidence/step34-20261216/evaluation.json) |
| synthetic-call-phrases:en | en | Whisper small Darija base, candidate (fine-tuned, STEP_34) | 0.0 % | 0.0 % | 8 clips, 82 words | [0.000, 0.045] (Wilson, words treated as independent: optimistic) | Not available | Not available | [asr_step34](../../docs/implementation/evidence/step34-20261216/evaluation.json) |
| synthetic-call-phrases:fr | fr | Whisper small Darija base, candidate (fine-tuned, STEP_34) | 1.3 % | 0.2 % | 8 clips, 79 words | [0.002, 0.068] (Wilson, words treated as independent: optimistic) | Not available | Not available | [asr_step34](../../docs/implementation/evidence/step34-20261216/evaluation.json) |

* **Baseline vs candidate on the identical frozen test:** 0 word errors changed; verdict `no_difference`, recommendation `do_not_promote`, sufficient evidence `False` (minimum 1000 reference words; the test has 32). **Negative finding:** fine-tuning on 4 clips did not help.
* **Per language:** this table covers French and synthetic English/French phrases only. Darija and Arabic are in section 1b.
* **Upstream baseline:** the upstream app uses faster-whisper. On the same 5 calls, Qwen3-ASR had a lower WER (26.2 % vs 36.5 %), but was 3.9× slower per call (p50 53.2 s vs 13.7 s) on a different device. It is not hardware-normalised. The default was not changed.

## 1b. Earlier study: French, Arabic, Darija and English (October 2026)

Run on another laptop (RTX 4060, 8 GB) with the language given to the model. The audio expired on 2026-11-28, so these runs **cannot be repeated now**; the stored counts remain valid evidence. None of it is customer telephone audio.

| Set | Model | WER | CER | Clips / words | Source |
|---|---|---|---|---|---|
| French, read speech | Whisper Small | 9.8 % | 5.2 % | 40 / 389 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| Standard Arabic, read speech | Whisper Small | 30.7 % | 9.4 % | 40 / 704 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| French, read speech | Whisper Turbo | 6.7 % | 3.9 % | 40 / 389 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| Standard Arabic, read speech | Whisper Turbo | 12.5 % | 3.6 % | 40 / 704 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| French, read speech | Qwen3-ASR 0.6B | 6.2 % | 2.3 % | 40 / 389 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| Standard Arabic, read speech | Qwen3-ASR 0.6B | 16.9 % | 5.7 % | 40 / 704 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| French, read speech | Qwen3-ASR 1.7B | 3.1 % | 1.5 % | 40 / 389 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| Standard Arabic, read speech | Qwen3-ASR 1.7B | 9.5 % | 3.3 % | 40 / 704 | [asr_languages_october](../../docs/benchmarks/evidence/multilingual-20261029/summary.json) |
| Darija, broadcast | Whisper Small (as used live) | 99.5 % | 54.8 % | 100 / 1411 | [asr_darija_october](../../docs/benchmarks/evidence/darija-specialist-20261029/summary.json) |
| Darija, broadcast | Whisper Small Darija (current model) | 94.3 % | 55.6 % | 100 / 1411 | [asr_darija_october](../../docs/benchmarks/evidence/darija-specialist-20261029/summary.json) |
| Darija, broadcast | Whisper Turbo | 100.4 % | 56.0 % | 100 / 1411 | [asr_darija_october](../../docs/benchmarks/evidence/darija-specialist-20261029/summary.json) |
| Darija, broadcast | Qwen3-ASR 1.7B | 86.3 % | 39.6 % | 100 / 1411 | [asr_darija_october](../../docs/benchmarks/evidence/darija-specialist-20261029/summary.json) |
| Darija, broadcast | MoulSot v0.3 | 53.9 % | 20.9 % | 100 / 1411 | [asr_darija_october](../../docs/benchmarks/evidence/darija-specialist-20261029/summary.json) |

* **Main negative finding: Darija is not usable.** The current model has a word error rate of 94.3 % on Darija. Its Darija adaptation changed WER by -5.2 points, 95 % interval [-19.7, 6.1], which includes zero.
* **Best Darija model tested:** MoulSot v0.3, 53.9 % WER, -32.3 points against Qwen3-ASR 1.7B [-35.6, -29.2]. Still more than one word in two wrong, and it needed about 4.6 GB of GPU memory, more than this laptop has.
* **English call roleplays** (3 calls, 2,217 words): Whisper Small 26.2 %, Qwen3-ASR 1.7B 23.4 % WER ([models_october](../../docs/benchmarks/evidence/upgrade-20261029/summary.json)).
* **Code-switching (mixed Darija and French): Not available.**

## 2. Diarization (DER)

| Clip | DER | Reference speaker-seconds | Latency (after load) |
|---|---|---|---|
| wdvva | 5.09 % | 75.8 | 7.26 s |
| lubpm | 3.51 % | 54.37 | 3.29 s |

* **Weighted DER 4.43 %** over 2 VoxConverse clips (130.17 reference speaker-seconds), collar 0, overlap scored; peak PyTorch allocation 1629 MiB. Source: [diarization_step14](../../docs/implementation/evidence/step14-real-gpu-20261028/benchmark.json), STEP_14 `two-speaker-experiment.py` (Community-1 on GPU, pyannote.metrics).
* A constructed stereo fixture (4 reference speakers): DER 5.548 %, role accuracy 95.2 % ([diarization_step14_stereo](../../docs/implementation/evidence/step14-real-gpu-20261028/controlled-stereo-result.json)). A cut-up sample reached 37.5 % DER (STEP_14 report §18). That is a negative finding.
* **Upstream heuristic baseline DER: Not available** (never scored). **Real call-centre DER: Not available.** Confidence limits are not computed for 2 clips.

## 3. Emotion (macro-F1)

| Domain | Records / speakers | Raw macro-F1 [95 % CI] | With abstention policy [95 % CI] | Coverage | Uniform baseline | ECE |
|---|---|---|---|---|---|---|
| acted | 32 / 5 | 0.264 [0.175, 0.341] | 0.183 [0.125, 0.262] | 78.1 % | 0.100 | 0.479 |
| media | 32 / 15 | 0.448 [0.287, 0.582] | 0.000 [0.000, 0.000] | 0.0 % | 0.100 | 0.309 |

* Model `superb/wav2vec2-base-superb-er`, four classes, no training or calibration. Source: [emotion_step20](../../docs/implementation/evidence/step20-20261029/benchmark.json). The intervals come from a clustered bootstrap by speaker (2,000 resamples, seed 43), recomputed here from the stored predictions. Recomputed point values equal the stored ones.
* **Ablation (abstention policy removed vs kept):** abstaining lowers macro-F1 because every Unknown counts as a miss. On media it abstains on 100 % of clips. That is the intended NO-GO safeguard, not a model gain.
* **Negative finding:** both intervals lie above the uniform baseline (0.100), but they are wide and low, and calibration error is high (ECE 0.31–0.48). On media, the raw score is higher than on acted speech, yet the policy abstains on every clip. **Real-call emotion F1: Not available.** The UI keeps emotion labelled as a pilot.

## 4. Knowledge grounding (RAG) and QA agreement

* **Citation exact support:** 100 % of emitted answers. Supported answers 1, unsupported passages emitted 0. This is on 4 synthetic retrieval outcomes with deterministic extractive answers ([rag_step18](../../docs/implementation/evidence/step18-20261029/benchmark.json)).
* **Retrieval, earlier study:** recall@5 100.0 %, top-1 100.0 % with BGE-M3, on only 12 synthetic passages and 18 questions ([models_october](../../docs/benchmarks/evidence/upgrade-20261029/summary.json)). Too easy to predict real use.
* **Language model, earlier study:** qwen2.5-coder:7b: 18/18 valid outputs, 12/18 expected resolutions; qwen3.5:4b-q4_K_M: 18/18 valid outputs, 12/18 expected resolutions; qwen3.5:9b-q4_K_M: 18/18 valid outputs, 13/18 expected resolutions (9 synthetic cases, 2 passes). This checks format and one label, not the quality of summaries.
* **Groundedness of generated answers: Not available.** No language model runs on this computer.
* **QA reviewer agreement (coaching rubric, STEP_31):** 11 pairs, 63.6 % agreement, Cohen's κ 0.31 (bootstrap 95 % CI 0.00–0.74). Both reviewers were scripted by the coding agent, so this demonstrates the pipeline, not human reliability.
* **Model-vs-human QA score agreement (STEP_37 contract): Not available.** No reviewer override has a stored model score yet.

## 5. Live latency (speech end → final transcript)

| Scenario | Streams | Model / device | n | p50 | p95 | p99* | Suggestion p95 | RTF | Frames accepted | GPU OOM |
|---|---|---|---|---|---|---|---|---|---|---|
| seq-small-cpu | 1 | small / cpu | 0 | Not available | Not available | Not available | Not available | 0.7323 | 24/32 | 0 |
| conc2-small-cpu | 2 | small / cpu | 0 | Not available | Not available | Not available | Not available | 0.5002 | 37/64 | 0 |
| conc4-small-cpu | 4 | small / cpu | 0 | Not available | Not available | Not available | Not available | 0.2514 | 53/128 | 0 |
| conc4-tiny-cpu | 4 | tiny / cpu | 6 | 30,418 ms | 31,186 ms | 31,186 ms | 31,200 ms | 0.4652 | 61/128 | 0 |
| seq-tiny-cpu | 1 | tiny / cpu | 6 | 8,832 ms | 11,458 ms | 11,458 ms | 11,468 ms | 1.2196 | 32/32 | 0 |
| seq-small-cuda | 1 | small / cuda | 6 | 960 ms | 5,029 ms | 5,029 ms | 5,034 ms | 0.4238 | 32/32 | 0 |
| seq-small-cuda-fr | 1 | small / cuda | 4 | 1,082 ms | 1,538 ms | 1,538 ms | 1,559 ms | 0.3045 | 19/19 | 0 |
| conc2-small-cuda | 2 | small / cuda | 12 | 1,744 ms | 8,225 ms | 8,225 ms | 8,235 ms | 0.3741 | 64/64 | 0 |
| conc4-small-cuda | 4 | small / cuda | 9 | 3,884 ms | 14,375 ms | 14,375 ms | 14,389 ms | 0.2066 | 76/128 | 0 |
| conc6-small-cuda | 6 | small / cuda | 9 | 1,885 ms | 10,521 ms | 10,521 ms | 10,534 ms | 0.1152 | 82/192 | 0 |
| conc8-small-cuda | 8 | small / cuda | 6 | 9,682 ms | 18,933 ms | 18,933 ms | 18,940 ms | 0.1208 | 69/256 | 0 |
| seq-small-cuda-en-pinned | 1 | small / cuda | 6 | 833 ms | 1,410 ms | 1,410 ms | 1,425 ms | 0.2203 | 32/32 | 0 |
| conc2-small-cuda-en-pinned | 2 | small / cuda | 12 | 874 ms | 1,531 ms | 1,531 ms | 1,545 ms | 0.1898 | 64/64 | 0 |
| conc4-small-cuda-en-pinned | 4 | small / cuda | 24 | 1,556 ms | 3,005 ms | 3,142 ms | 3,014 ms | 0.1981 | 128/128 | 0 |
| oom-small-cuda | 1 | small / cuda | 6 | 111,201 ms | 147,881 ms | 147,881 ms | 6,505 ms | 5.3976 | 32/32 | 1 |
| seq-tiny-cpu-en-pinned | 1 | tiny / cpu | 6 | 3,367 ms | 7,619 ms | 7,619 ms | 7,631 ms | 0.8521 | 32/32 | 0 |

\* Nearest rank. With n < 100, p99 is the maximum observation, not a stable tail estimate. Source: [live_step28](../../docs/implementation/evidence/step28-20261118/latency-benchmark.json), STEP_28 `python -m scripts.benchmark_live_latency --scenarios tests/performance/scenarios.json`. GPU: NVIDIA GeForce RTX 3050 Laptop GPU 4096 MB. Synthetic TTS speech.

* **Ablation, language pinned vs auto-detect** (small, CUDA, 1 stream): p95 1,410 ms vs 5,029 ms. Auto-detect re-runs language identification on every window.
* **Ablation, device:** small on CPU produced **no final transcript** in 32 s (n = 0). Tiny on CPU: p50 8.8 s. Small on CUDA: p50 0.96 s.
* **Throughput:** 4 pinned CUDA streams kept up with real time (128/128 frames, p95 3.0 s). At 8 auto-detect streams, 69/256 frames were accepted and p95 was 18.9 s. That is the measured saturation point. Without a fix, it is a negative finding.
* **Live suggestion latency with a real LLM: Not available.** Suggestions here are extractive, with no language model.

## 6. Batch processing, jobs, memory

* **Job failure: 9/9 runs (100.0 %, Wilson 95 % [0.70, 1.00]).** Every run stops at summary/QA, because no language model is reachable. Transcription and every earlier stage succeeded. Source: [pipeline_step39](../../docs/implementation/evidence/step39-20261218/pipeline-measure.json). The Compose drill shows the same: both jobs ended `analysis_failed` after 3 attempts ([compose_step41](../../docs/implementation/evidence/step41-20261219/compose-drill.json)). **Completion rate with a language model: Not available.**
* **Run time:** p50 1,587 ms, p95 15,548 ms (n = 9; the p95 includes a cold model load).
* **Per stage (p50 / p95):** asr 69.8 / 13851.0 ms (n = 9); audio 1435.9 / 1611.1 ms (n = 9); graph 0.0 / 10.9 ms (n = 81); rag 0.0 / 0.1 ms (n = 9); request 1586.8 / 15547.9 ms (n = 9).
* **Memory:** GPU peak 748 MB device-wide; process RSS peak 784.2 MB. Compose stack about 720 MiB in use (STEP_41). ASR evaluation peak VRAM 1,190 MiB (STEP_34). Community-1 1629 MiB.

### Intake profiling (new in STEP_43)

| Clip (synthetic) | Runs | p50 | p95 |
|---|---|---|---|
| step28-speech-fr.wav | 5 | 703 ms | 1,616 ms |
| step33-synthetic.wav | 5 | 641 ms | 808 ms |
| step34-synthetic.wav | 5 | 816 ms | 1,012 ms |

* `verify_decode` accounts for 818.1 of 819.1 ms per intake call. It runs the decoder in a fresh Python process, so that a decoder crash cannot take down the worker ([intake_step43](../../docs/reports/benchmarks/intake-profile.json)).
* **Inside that process:** an empty interpreter starts in 19.7 ms, and the decoder library (`av`) imports in 226.9 ms. Importing the probe module takes 1208.9 ms, because `src.utils.audio` imports `src.graph.state`, which pulls in the knowledge store and psycopg ([intake_startup_step43](../../docs/reports/benchmarks/intake-startup.json)).
* **Finding:** roughly 1 s per upload is spent on imports the decoder never uses. Moving `AudioProperties` into a dependency-free module, or importing lazily, should cut intake to about 0.25 s without weakening isolation. Not changed in this measurement step; recorded in the backlog.

## 7. Not available (and why)

| Metric | Why |
|---|---|
| WER on real telephone calls in Darija, Arabic or mixed speech | No reviewed, permitted recording. Section 1b has broadcast and read speech only |
| Real call-centre DER and role accuracy | No reviewed two-speaker call with agent/customer roles |
| Emotion F1 on real calls / French / Darija | No labelled consented call audio |
| Human-judged summary/QA quality, groundedness of generated answers | No language model runs on this computer; the October check covers format and one label |
| Model-vs-human QA agreement | No override with a stored model score |
| Job completion rate with a language model | Same |
| GPU co-residency (ASR + LLM + embeddings + emotion) | Models not installed together (STEP_28) |

## 8. Reproduce

```powershell
sh .local/ds.sh -m ml.evaluation.profile_intake --clip .local/step28-speech-fr.wav --clip .local/step33-synthetic.wav --clip .local/step34-synthetic.wav --repeats 5 --out docs/reports/benchmarks/intake-profile.json
.local/venv311/Scripts/python.exe -m ml.evaluation.final_benchmarks --out-json docs/reports/benchmarks/final-benchmarks.json --out-md docs/reports/FINAL_BENCHMARKS.md
```

Source commands: `asr_darija_october`: October study `scripts/run_darija_specialist_benchmarks.ps1` (docs/benchmarks/DARIJA_SPECIALIST_COMPARISON_20261029.md); `asr_languages_october`: October study `scripts/run_multilingual_asr_benchmarks.ps1` (docs/benchmarks/MULTILINGUAL_ASR_COMPARISON_20261029.md); `models_october`: October study `scripts/run_upgrade_asr_benchmarks.ps1` and `scripts/benchmark_upgrade_*.py` (docs/benchmarks/MODEL_UPGRADE_COMPARISON_20261029.md); `asr_step13_whisper`: STEP_13 `python -m scripts.benchmark_unidata --backend whisper …` (report §16); `asr_step13_qwen`: STEP_13 `python -m scripts.benchmark_unidata --backend qwen …` (report §16); `asr_step34`: STEP_34 `python -m ml.evaluation.evaluate_asr --baseline … --candidate … --replay …`; `diarization_step14`: STEP_14 `two-speaker-experiment.py` (Community-1 on GPU, pyannote.metrics); `diarization_step14_stereo`: STEP_14 `controlled-stereo-experiment.py`; `emotion_step20`: STEP_20 `python scripts/benchmark_emotion.py --manifest … --model … --output …` (four-class, no tuning); `emotion_step20_baselines`: STEP_20 descriptive baselines (uniform / majority); `rag_step18`: STEP_18 synthetic retrieval fixture benchmark; `live_step28`: STEP_28 `python -m scripts.benchmark_live_latency --scenarios tests/performance/scenarios.json`; `pipeline_step39`: STEP_39 `python -m scripts.observability_measure --clips … --repeat 3` (3 synthetic clips); `compose_step41`: STEP_41 `python -m scripts.compose_drill`; `intake_step43`: STEP_43 `python -m ml.evaluation.profile_intake --clip … --repeats 5`; `intake_startup_step43`: STEP_43 `python -m scripts.measure_decoder_startup` in the test-runner image.
