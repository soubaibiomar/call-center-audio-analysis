# Live end-to-end latency and GPU limits (STEP_28)

Measured on 2026-11-18 on one Windows 11 laptop. Raw results:
[latency-benchmark.json](../implementation/evidence/step28-20261118/latency-benchmark.json),
browser timings:
[browser-results.json](../implementation/evidence/step28-20261118/browser-results.json).
These are measurements of *this* configuration, not service-level guarantees.

## Configuration

| Item | Value |
|---|---|
| CPU / RAM | Intel Core (family 6 model 186), 16 logical CPUs; OneDrive was actively syncing the project folder during all runs and was the top CPU consumer |
| GPU | NVIDIA GeForce RTX 3050 Laptop, 4,096 MB, driver 546.10 (WDDM) |
| Software | Python 3.11.9, faster-whisper 1.2.1, CTranslate2 4.8.3, CUDA 12 wheels from `requirements.gpu.txt` (cuBLAS 12.9.2.10, cuDNN 9.27.0.42, NVRTC 12.9.86) |
| Models | `Systran/faster-whisper-tiny` `d90ca5fe…`, `Systran/faster-whisper-small` `536b0662…`; CPU INT8 (4 threads), CUDA FP16, greedy decoding |
| Audio | `scripts/generate_speech_fixtures.ps1`: English (SAPI Zira, 32 s, 6 sentences) and French (SAPI Hortense, 19 s, 4 sentences), each separated by 1.4 s pauses |
| Pipeline | Real `LiveBroker`: RMS speech windows, 4 pending windows, one decode worker, STEP_27 assistance (extractive, synthetic policies, 4 s interval) |
| Scenarios | `tests/performance/scenarios.json`; one two-party room per stream; streams staggered across each second; three warm-up decodes excluded (one for the first CPU Small runs) |

## Metric definitions

* **Stable ASR**: decoder time of a final window (`stable_asr`).
* **Speech end → final**: when the last recognised speech sample was captured (paced replay
  clock) → when the final transcript event was emitted by the server. It includes 1 s
  frame batching, the 600 ms silence hangover, queueing and decoding. Network/UI are excluded
  here and measured in the browser.
* **Speech end → suggestion**: same start → private suggestion event (ready or abstained).
* **Queue wait**: window ready → decoding started.
* **Effective RTF**: total decode seconds ÷ audio seconds sent by all streams.
* **Percentiles**: nearest rank (p95 of 6 samples is the maximum). Sample counts are in
  brackets. With n ≤ 24, p95/p99 are rough indicators.
* **VRAM**: device-wide `nvidia-smi` polling every 250 ms; RSS is the benchmark process.
* **WER**: one sanity number per scenario against the known script, not an accuracy result.

## Results

| Scenario | Lang | Frames accepted | Paused rooms | Stable ASR p50 / p95 / p99 (n) | Speech end → final p50 / p95 / p99 (n) | → suggestion p95 (n) | Queue wait p95 | RTF | VRAM peak MB | RSS MB | WER |
|---|---|---|---:|---|---|---|---|---:|---:|---:|---:|
| `seq-tiny-cpu` | auto | 32/32 | 0 | 2.92 s / 9.71 s / 9.71 s (6) | 8.83 s / 11.46 s / 11.46 s (6) | 11.47 s (4) | 5.99 s | 1.22 | 0 | 336 | 0.92 |
| `seq-tiny-cpu-en-pinned` | en | 32/32 | 0 | 1.58 s / 7.18 s / 7.18 s (6) | 3.37 s / 7.62 s / 7.62 s (6) | 7.63 s (4) | 3.00 s | 0.85 | 0 | 337 | 0.36 |
| `seq-small-cpu` | auto | 24/32 | 1 | no decode completed before backpressure | — | — | — | — | 0 | 1007 | — |
| `conc2-small-cpu` | auto | 37/64 | 2 | same | — | — | — | — | 0 | 1022 | — |
| `conc4-small-cpu` | auto | 53/128 | 4 | same | — | — | — | — | 0 | 1036 | — |
| `conc4-tiny-cpu` | auto | 61/128 | 3 | 5.72 s / 15.81 s / 15.81 s (7) | 30.42 s / 31.19 s / 31.19 s (6) | 31.20 s (5) | 25.39 s | 0.47 | 0 | 381 | 1.00 |
| `seq-small-cuda` | auto | 32/32 | 0 | 549 ms / 4.07 s / 4.07 s (6) | 960 ms / 5.03 s / 5.03 s (6) | 5.03 s (5) | 1.97 s | 0.42 | 980 | 728 | 0.51 |
| **`seq-small-cuda-en-pinned`** | en | 32/32 | 0 | 419 ms / **595 ms** / 595 ms (6) | 833 ms / **1.41 s** / 1.41 s (6) | **1.43 s** (5) | 0 ms | 0.22 | 724 | 699 | 0.17 |
| `seq-small-cuda-fr` | auto (fr) | 19/19 | 0 | 667 ms / 941 ms / 941 ms (4) | 1.08 s / 1.54 s / 1.54 s (4) | 1.56 s (3) | 0 ms | 0.30 | 732 | 729 | 0.10 |
| `conc2-small-cuda` | auto | 64/64 | 0 | 647 ms / 4.72 s / 4.72 s (12) | 1.74 s / 8.23 s / 8.23 s (12) | 8.23 s (9) | 3.77 s | 0.37 | 932 | 733 | 0.51 |
| **`conc2-small-cuda-en-pinned`** | en | 64/64 | 0 | 429 ms / 707 ms / 707 ms (12) | 874 ms / 1.53 s / 1.53 s (12) | 1.55 s (11) | 121 ms | 0.19 | 732 | 703 | 0.17 |
| `conc4-small-cuda` | auto | 76/128 | 3 | 690 ms / 5.42 s / 5.42 s (11) | 3.88 s / 14.38 s / 14.38 s (9) | 14.39 s (6) | 9.48 s | 0.21 | 972 | 735 | 0.51 |
| **`conc4-small-cuda-en-pinned`** | en | **128/128** | **0** | 528 ms / 669 ms / 723 ms (24) | 1.56 s / **3.00 s** / 3.14 s (24) | 3.01 s (22) | 1.83 s | 0.20 | 740 | 705 | 0.17 |
| `conc6-small-cuda` | auto | 82/192 | 5 | 705 ms / 4.13 s / 4.13 s (10) | 1.88 s / 10.52 s / 10.52 s (9) | 10.53 s (7) | 5.43 s | 0.12 | 1012 | 736 | 0.51 |
| `conc8-small-cuda` | auto | 69/256 | 7 | 740 ms / 8.90 s / 8.90 s (6) | 9.68 s / 18.93 s / 18.93 s (6) | 18.94 s (2) | 14.29 s | 0.12 | 956 | 737 | 1.00 |
| `oom-small-cuda` | auto | 32/32 | 0 | 17.84 s / 90.44 s / 90.44 s (6) | 111.2 s / 147.9 s / 147.9 s (6) | 6.51 s (1) | 130.1 s | 5.40 | 3948 | 3101 | 0.45 |

"Paused rooms" are rooms whose analysis stopped on the bounded queue (`backpressure`); the
call itself continues. The OOM scenario is described below.

### Browser (real Chrome WebRTC, real Whisper Small CUDA, language `en`)

| Measurement | p50 | p95 | p99 | n |
|---|---:|---:|---:|---:|
| Server emit → browser receipt (transcript and suggestion events) | 8 ms | 140 ms | 211 ms | 28 |
| Audio upload round trip (1 s PCM frame, loopback HTTP) | 125 ms | 477 ms | 481 ms | 38 |
| WebRTC receive jitter (inbound-rtp, single reading) | 1 ms | — | — | 1 |
| Panel snapshot: stable transcript lag (final window ready → event) | 656 ms | 2.22 s | 2.22 s | 19 |
| Panel snapshot: final decoder time | 484 ms | 828 ms | 891 ms | 21 |

Both browsers ran on the same machine, so receipt latency shares one clock and has no
network path. Remote clients add network time and clock skew.

## GPU out-of-memory

`fill_gpu` loaded FP32 Whisper Small replicas until CUDA refused:

* VRAM reached 3,940 MB after the 5th replica.
* The WDDM driver then kept accepting replicas 5–8 by spilling into system memory.
* The 9th replica raised `RuntimeError: CUDA failed with error out of memory`.

`is_gpu_oom` classified that error correctly. Under this pressure the live FP16 model loaded
and warmed up slowly (about 3.8 s per 4 s window), then the live path hit an out-of-memory
error once. The broker moved ASR to CPU INT8 (`asr_cpu`, notice `degraded_asr_cpu`) and
retried the same window. Session integrity held:

* 32/32 frames were accepted.
* No room was paused.
* 6 final rows were produced, with **0 failed rows**.
* Utterance ids and the consent epoch were unchanged.
* Suggestions were paused as designed (5 `failed` with the reason "Assistance paused to
  protect live transcription").

Latency, however, became unusable: the final p95 reached 147.9 s, because Small on CPU is not
real-time here and 8 GPU replicas held 3.1 GB of host memory.

## Interpretation

1. **The GPU is required for live use on this laptop.** Small on CPU could not finish one
   window before the bounded queue overflowed, even with one stream. Tiny on CPU was
   barely real-time (RTF 0.85 with the language pinned) and had a 7.6 s final p95. OneDrive
   synchronisation was competing for CPU during these runs.
2. **Language detection drives tail latency.** With automatic detection, English windows
   from this voice were sometimes detected as French and re-decoded through Whisper's
   temperature fallback. That raised stable-ASR p95 from 595 ms to 4.07 s and WER from 0.17
   to 0.51. Setting `LIVE_ASR_LANGUAGE=en` removed the problem for single-language calls.
   French audio was detected correctly (p95 941 ms).
3. **Capacity.** With the language pinned, Small CUDA sustained **4 concurrent streams**
   with no backpressure (128/128 frames) at a speech-end-to-final p95 of 3.0 s. With
   automatic detection only 2 streams were sustained, and 4–8 streams paused rooms.
   6 and 8 streams with the language pinned were not run.
4. **VRAM is not the bottleneck for ASR alone.** Small FP16 used 700–1,000 MB
   device-wide, and the decode worker is serial. Queue wait, not memory, limits
   concurrency. The remaining roughly 3 GB is what a co-located Qwen and emotion model
   would have to share (§ degradation).
5. **Suggestions add almost nothing.** Retrieval p95 is 1–5 ms and the whole
   final-to-suggestion path is 6–21 ms with extractive drafting. The suggestion p95 is
   therefore dominated by stable ASR. Qwen drafting was not measured (no model on this
   machine).

## Degradation policy (`services/streaming/degradation.py`)

Priority order, from what is protected most to what is shed first:

1. The call itself: WebRTC audio never transits the server.
2. Final transcription.
3. Provisional transcription.
4. Suggestions.
5. Local-LLM phrasing and batch emotion.

| Mode | Trigger | Effect |
|---|---|---|
| `full` | default / operator restore | Configured devices; Qwen drafting if configured |
| `assist_extractive` | LLM pressure (manual today) | Suggestions quote cited passages; no Qwen calls |
| `assist_paused` | further pressure | No suggestions; transcription untouched |
| `asr_cpu` | CUDA OOM during live ASR (automatic, `LIVE_ASR_CPU_FALLBACK=true`) | ASR reloads on CPU INT8; the failed window is retried; suggestions paused |
| `analysis_paused` | CUDA OOM without CPU fallback | Analysis stops for all rooms (`gpu_unavailable`); calls continue |

Modes only move down automatically. `POST /api/v1/live/degradation/restore` (supervisor or
admin) returns to `full`. Given result 1, the CPU fallback on this laptop protects session
integrity but not latency. The recommended deployment setting here is to keep Qwen and emotion
off the GPU during live calls, rather than relying on the fallback. Emotion runs only in
batch today, so it should be scheduled outside live calls.

## Not measured

* Qwen (Ollama) drafting latency and VRAM.
* BGE-M3 retrieval latency.
* Emotion model co-residency.
* RTX 4060 numbers on this code.
* Remote or network jitter beyond loopback.
* Telephony audio.
* Calls longer than 32 s.
* 6 and 8 streams with the language pinned.
