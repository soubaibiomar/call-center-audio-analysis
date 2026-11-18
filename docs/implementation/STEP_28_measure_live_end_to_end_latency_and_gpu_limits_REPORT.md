# STEP_28 — Measure live end-to-end latency and GPU limits

**DONE — PASS WITH LIMITATIONS.** All three gates passed:

* the latency report includes sample counts;
* the scenarios are reproducible;
* a real GPU out-of-memory error is handled without corrupting sessions.

Qwen, BGE-M3 and emotion co-residency on the GPU were **not measured**: no such model is on
this machine, and the user authorised only Whisper and the CUDA runtime wheels.

| Field | Value |
|---|---|
| Step / owner | STEP_28, Both. ML: model timings, degradation ladder. Platform: instrumentation, API, UI. Executed by Claude Code (Opus 5.5) |
| Date | 2026-11-18 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `59ef07a` (STEP_27 commit); changes uncommitted |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11 Pro 10.0.26200; Intel CPU, 16 logical cores; NVIDIA RTX 3050 Laptop 4 GB, driver 546.10 (WDDM); Python 3.11.9 venv `.local/venv311`; Node 24.22.3; Chrome; Docker 29.9.2 with `pgvector/pgvector:0.8.0-pg17` |

**Downloads authorised by the user for this step:**

| Item | Revision / version | Size | SHA-256 of `model.bin` |
|---|---|---|---|
| `Systran/faster-whisper-tiny` | `d90ca5fe260221311c53c58e660288d3deb8d356` | 75.5 MB | `dcb76c65…` |
| `Systran/faster-whisper-small` | `536b0662742c02347bc0e980a01041f333bce120` | 483.5 MB | `3e305921…` |
| CUDA wheels from `requirements.gpu.txt` | cuBLAS 12.9.2.10, cuDNN 9.27.0.42, NVRTC 12.9.86 | — | — |

The receipt is saved as `evidence/step28-20261118/model-receipt.json`.

No training, push, commit, public deployment or Ollama change took place.

Restarting Docker Desktop after the overnight reboot also restarted the user's unrelated
`maintidoc-*` containers, which are set to restart automatically. OneDrive was syncing the
project folder and was the top CPU consumer throughout. Both affect the CPU numbers.

## 1. Goal and plain-English explanation

**Goal:** quantify whether live features are real-time on this hardware, instead of
promising fixed response times.

**What was built:**

1. **Instrumentation.** `services/streaming/telemetry.py` provides a `LatencyRecorder` with
   11 named stages, from audio ingress through VAD, queue wait, provisional/final decode,
   window→event, retrieval, drafting and suggestion total, to WebSocket send. It keeps
   bounded windows of 2,048 samples and reports p50/p95/p99/max by nearest rank.
   * Each sample is mirrored as an **OpenTelemetry span** with explicit start and end
     timestamps (API only, so a no-op until an SDK is configured).
   * Every transcript and suggestion event carries `emitted_at_unix_ms`, so the browser
     measures UI delivery.
   * The browser also records the audio-upload round trip and WebRTC jitter.
2. **Resource profiling.** `GpuSampler` polls VRAM and utilisation through `nvidia-smi`
   every 250 ms and records process RAM via the Windows API (`/proc` on Linux). No new
   dependency is needed.
3. **Graceful degradation.** `services/streaming/degradation.py` defines a 5-level priority
   ladder and recognises CUDA OOM errors.
   * The broker now handles a CUDA OOM by moving ASR to CPU INT8 and retrying the *same*
     window. No failed revision is published and no session state is touched.
   * Without fallback, it pauses analysis while the call continues.
   * Assistance sheds LLM phrasing and then pauses.
4. **Native Windows CUDA.** `register_cuda_dlls()` exposes the pip-installed NVIDIA DLLs to
   CTranslate2. This fixes the `cublas64_12.dll` failure recorded on 2026-11-10.
5. **`LIVE_ASR_LANGUAGE`.** An optional fixed decoding language. It is unset by default,
   which keeps auto-detection. It was added because the measurements showed language
   flips were the main tail-latency cause.
6. **Developer endpoints.**
   * `GET /api/v1/live/latency` (supervisor/admin, no transcript text);
   * `POST /api/v1/live/degradation/restore` (supervisor/admin, exact origin).
7. **Developer UI.** `LatencyPanel.tsx` is collapsed by default, visible only to
   supervisors and admins, and polls only when opened.
8. **Reproducible scenarios.**
   * `tests/performance/scenarios.json` defines 16 scenarios;
   * `scripts/generate_speech_fixtures.ps1` produces the SAPI EN/FR audio;
   * `scripts/benchmark_live_latency.py` runs them, including a real OOM scenario;
   * `tests/frontend/live-latency.mjs` runs the browser test with real Whisper Small CUDA;
   * results are in `docs/benchmarks/LIVE_LATENCY.md`.

**Why:** STEP_27 measured suggestion overhead without ASR. Agents care about time from speech
to stable text and to a suggestion, and about what happens when the GPU fills up.

**Not done:**

* Qwen, BGE-M3 and emotion co-residency measurements;
* remote network or telephony jitter;
* calls longer than 32 s;
* 6 and 8 streams with the language pinned;
* RTX 4060 re-measurement;
* automatic LLM-pressure detection: levels 1–2 are entered manually or through future
  hooks; only OOM triggers degradation automatically.

## 2. Upstream vs implementation

| Feature / path | Upstream `fed4b61` | Before STEP_28 (`59ef07a`) | STEP_28 change | Compatible? |
|---|---|---|---|---|
| Latency measurement | None (batch Gradio; `src/services/observability.py` audit only) | `TranscriptRevision.ready_to_event_ms` / `inference_ms` per event; STEP_27 assist metrics | `LatencyRecorder` (11 stages, p50/p95/p99), OTel spans, `emitted_at_unix_ms`, `/live/latency` | Additive fields and routes |
| GPU profiling | None | One-off `nvidia-smi` in earlier reports | `read_gpu`, `GpuSampler`, `process_rss_mb`, `environment()` | New module |
| CUDA on native Windows | n/a | Failed: `cublas64_12.dll` not found | `register_cuda_dlls()` before CUDA model load | CPU path unchanged |
| GPU OOM | n/a | Generic decode failure → one retry → analysis paused | `is_gpu_oom` → `handle_gpu_oom`: CPU fallback, retry same window, notice `degraded_asr_cpu`; else `gpu_unavailable` pause | `LIVE_ASR_CPU_FALLBACK=true` default; set `false` for the old pause behaviour |
| Degradation | None | None | `DegradationController` ladder; assist sheds LLM, then pauses; operator restore | Default mode `full`, identical behaviour |
| ASR language | Batch auto | Live auto-detect per window | Optional `LIVE_ASR_LANGUAGE` / `LocalWhisper(language=…)` | Default `None` = unchanged |
| Notice codes | — | 6 codes | +`degraded_asr_cpu`, `gpu_unavailable` | Additive enum |
| HTTP API | Gradio | 45 paths | 47 paths | `test_api.py` path count 45 → 47 |
| Live UI | — | Transcript and assist panels | Collapsed operator-only latency panel; `MediaStats.jitterMs`; client timing samples | Agents see no change |
| Dependencies | — | `opentelemetry-api` only transitive (via FastAPI) | Declared `opentelemetry-api==1.45.1` (the lock's version) in `pyproject.toml` and `requirements.txt` | Same package, now explicit |

**Git evidence** (`evidence/step28-20261118/git-*.txt`):

* 20 tracked files, +1,204 / −19, before the two dependency-file lines;
* 10 untracked paths;
* `docs/api/openapi.json` +537 for 2 paths and 4 schemas (`LatencyReport`, `LatencyStage`,
  `GpuSnapshot`, `DegradationView`) plus the additive `LiveEvent` fields.

## 3. Files

| Path | Status | Purpose / interfaces | Tested by |
|---|---|---|---|
| `services/streaming/telemetry.py` | created | `STAGES`, `nearest_rank`, `LatencyRecorder.record/measure/values/stats/clear`, `StageStats`, `process_rss_mb`, `GpuReading`, `read_gpu`, `GpuSampler`, `environment` | `tests/performance/test_telemetry.py` (7) |
| `services/streaming/degradation.py` | created | `Mode`, `LADDER`, `is_gpu_oom`, `DegradationController` (`degrade_to`, `record_oom`, `restore`, `llm_allowed`, `assist_allowed`, `asr_gpu_allowed`) | `test_degradation.py` (13) |
| `services/streaming/broker.py` | modified | `telemetry`, `degradation`, `stamped()`, stage timings in `audio` / `process` / `publish`, `handle_gpu_oom`, `restore_full` | performance, streaming and assist suites |
| `services/streaming/asr.py` | modified | `register_cuda_dlls`, `LocalWhisper(language=)`, `fallback_to_cpu`, `restore_device` | OOM tests; real CUDA runs |
| `services/streaming/routes.py` | modified | `audio_ingress` and `event_delivery` timing; `GET /live/latency`; `POST /live/degradation/restore` | `test_latency_route.py` |
| `services/streaming/contracts.py` | modified | `LiveEvent.emitted_at_unix_ms`, 2 notice codes, `LatencyStage`, `GpuSnapshot`, `DegradationView`, `LatencyReport` | OpenAPI and TS contract |
| `services/streaming/settings.py` | modified | `asr_language`, `asr_cpu_fallback` (+ env) | — |
| `services/streaming/assistant.py` | modified | Pause when `assist_allowed` is false; extractive graph when `llm_allowed` is false; retrieval / generation / suggestion_total timings | `test_degradation.py` |
| `src/agents/live_assist.py` | modified | `LiveAssistGraph.extractive()` (cached, same policy scope) | `test_degradation.py` |
| `services/api/app.py` | modified | Passes `asr_language` | — |
| `pyproject.toml`, `requirements.txt` | modified | Explicit `opentelemetry-api==1.45.1` | `pip check`: no broken requirements |
| `tests/performance/{__init__,conftest,test_telemetry,test_degradation,test_latency_route}.py`, `scenarios.json` | created | 21 tests; 16 reproducible scenarios | `pytest tests/performance` |
| `tests/api/test_api.py` | modified | 45 → 47 paths | API suite |
| `scripts/benchmark_live_latency.py` | created | Paced multi-stream replay, end-to-end metrics, `GpuSampler`, real `fill_gpu` OOM, WER sanity, incremental JSON | Executed (§9) |
| `scripts/generate_speech_fixtures.ps1` | created | EN (Zira) and FR (Hortense) SAPI fixtures into `.local/` | Executed |
| `scripts/preview_workspace.py` | modified | Preview step 28 on port 8794: real `LocalWhisper` from env (path, device, language), warm-up, STEP_27 assistance | Browser test |
| `apps/web/src/features/live/LatencyPanel.tsx` | created | `LatencyPanel`, `percentile` | `latency.test.tsx` (3); browser test |
| `apps/web/src/features/live/latency.test.tsx` | created | Percentile parity, collapsed/no-poll, degraded restore, client timings | Vitest |
| `apps/web/src/features/live/transport.ts` | modified | `MediaStats.jitterMs`, `ClientTimings`, `sample()`, delivery and upload timing | Browser test |
| `LivePage.tsx`, `live.css`, `lib/api/client.ts`, `scripts/generate-api.mjs`, 4 generated files | modified | Role-gated panel; styles; allowlist `live/latency` (GET) and `live/degradation/restore` (POST); `LatencyReport` contract | typecheck, lint, `api:check` |
| `tests/frontend/live-latency.mjs` | created | Two-browser Chrome test with real Whisper Small CUDA | Executed |
| `docs/benchmarks/LIVE_LATENCY.md` | created | Configuration, definitions, full results, OOM, interpretation, degradation policy | — |
| `docs/implementation/evidence/step28-20261118/` | created | Benchmark JSON, browser results, 4 screenshots, logs, Git evidence, model receipt | — |

## 4. Code explanation

**`LatencyRecorder.record(stage, ms, **attrs)`**

1. Rejects unknown stage names, which keeps the stage vocabulary closed.
2. Silently drops negative or absurd values (≥ 1 h): a clock anomaly must not poison
   percentiles.
3. Appends to a per-stage `deque(maxlen=2048)` under a lock, because decode results are
   recorded from `asyncio.to_thread` workers.
4. Computes `end = time.time_ns()` and opens a span named `live.<stage>` with
   `start_time = end - ms*1e6`, then ends it at `end`. The duration itself comes from
   `perf_counter` (monotonic), while the span timestamps are wall-clock, which tracing
   back-ends expect.

`measure()` is a context manager around the same call.

**`nearest_rank(values, p)`** sorts the values and returns element
`ceil(p·n/100)` using integer arithmetic (`-(-p*n//100)`). Floating-point
`0.95*100 = 95.00000000000001` would otherwise pick the wrong rank. The TS `percentile` uses
the same rule, which is tested.

**Broker timing points:**

| Stage | Where it is recorded |
|---|---|
| `vad` | Wraps `track.push` per 1 s frame |
| `queue_wait` | `started - job.ready_at` when the worker takes a window |
| `partial_asr` / `stable_asr` | Decoder wall time, tagged with the device |
| `asr_ready_to_event` and `final_ready_to_event` | Computed once in `publish` and reused for the event's `ready_to_event_ms` |
| `audio_ingress` | From the start of the HTTP handler to frame acceptance (auth/member checks, body read, VAD, scheduling) |
| `event_delivery` | From `emitted_at_unix_ms` to just after `websocket.send_json` |

`stamped()` adds `emitted_at_unix_ms` when an event is queued, in both `broadcast` and
`deliver`.

**OOM path (`process` → `handle_gpu_oom`):**

1. `except Exception as error`: if `is_gpu_oom(error)` and the work is still valid, the
   OOM is counted.
2. If the CPU fallback is enabled and the adapter is a CUDA `LocalWhisper`,
   `fallback_to_cpu()` drops the model handle (freeing CTranslate2's CUDA allocation) and
   switches to CPU INT8.
3. The mode becomes `asr_cpu`, every room is notified, and **the same `Work` is
   rescheduled**.
4. Because `Reconciler.apply` was never called for the failed attempt, utterance ids,
   ownership intervals, revision counters and the consent epoch are exactly as before.
   The test asserts revisions `1..n` for a single utterance id, with no `failed` state.
5. Without fallback, the mode becomes `analysis_paused` and every room is paused through
   the existing `pause_analysis`: analysis flags are cleared and the call continues.

Host `MemoryError` is excluded on purpose, because moving work to the CPU would worsen RAM
pressure.

**`register_cuda_dlls()`.** Python 3.8+ on Windows no longer resolves extension-module DLLs
from `PATH`. For every `site-packages/nvidia/*/bin` directory, it calls
`os.add_dll_directory` (keeping the handle alive) and prepends the directory to `PATH` for
child loaders. It is limited to the active environment. Result: native CUDA loading works
(load 1.1–2.8 s; the first decode spends about 60 s once on kernel JIT, so the preview and
benchmark warm up three times).

**Benchmark end-to-end formula.**

* For final event *e* in room *r*: `end = e.end_seconds − anchor_r`, which converts back to
  the stream clock.
* `captured(end) = pushed_r[⌊end⌋] − (⌊end⌋+1 − end)`: frame *i* is uploaded when it
  completes, so a sample at fractional second *x* inside it was captured
  `(i+1−x)` seconds earlier.
* `speech_end_to_final = e.emitted_at − captured(end)`.
* The suggestion metric maps `trigger_utterance_id` to the same final and uses the
  suggestion's emission time.

**UI.**

* `<details>` with `onToggle` controls `open`; `useApiQuery(..., enabled=open, 3000)`
  therefore only polls while the panel is open.
* The headline cards show genuine model lag (`final_ready_to_event` p95 with *n*), the
  device-wide VRAM reading, and the degradation pill (green for `full`, amber otherwise)
  with a Restore button.
* The table lists every stage with *n*, p50, p95, p99 and max ("—" when n=0).
* The browser timings section shows delivery and upload percentiles with *n*, plus the
  latest WebRTC jitter.
* The table wraps its labels so it fits 390 px without a scroll container. axe had flagged
  the scroll region as not keyboard-focusable, and oxlint forbids `tabIndex` on a
  non-interactive element, so fitting the table resolves both.

## 5. Imports and dependencies

| Import | Origin | Why / where |
|---|---|---|
| `from opentelemetry import trace` | `opentelemetry-api` 1.45.1, now declared; previously transitive via FastAPI | `trace.get_tracer("project28.live")` gives a tracer. Without an SDK it returns a no-op tracer, so there is no exporter, network or retained data. `tracer.start_span(name, start_time=ns, attributes=…)` and `span.end(end_time=ns)` carry explicit timestamps. Used in `telemetry.py`. Alternative considered: adding `opentelemetry-sdk` plus an exporter, rejected as unnecessary for local measurement |
| `ctypes` | stdlib | `GetProcessMemoryInfo` working set on Windows, with explicit pointer-sized `argtypes`/`restype`. Without them, ctypes truncated the pseudo-handle to 32 bits and returned `None` (caught by a test). This replaces `psutil` |
| `subprocess`, `shutil` | stdlib | Bounded `nvidia-smi --query-gpu` call (3 s timeout, `CREATE_NO_WINDOW`); `which` makes a missing driver non-fatal. NVML/pynvml was not added |
| `threading`, `collections.deque`, `contextlib.contextmanager`, `dataclasses`, `typing.Literal` | stdlib | Thread-safe bounded windows; sampler thread; `measure()`; ladder states |
| `os`, `sys`, `re` in `asr.py` | stdlib | `add_dll_directory`, `sys.path` scan, language-code validation |
| `from services.streaming.degradation import DegradationController, is_gpu_oom`; `from services.streaming.telemetry import LatencyRecorder`; `process_rss_mb`, `read_gpu` | Local | Broker, route and benchmark wiring |
| `register_cuda_dlls`, `GpuSampler`, `environment` and others in the benchmark; stdlib `argparse`, `gc`, `unicodedata`, `wave`, `statistics` | Local / stdlib | Scenario runner, WER normalisation, model release between scenarios |
| Frontend: React `useState`; generated `LatencyReport`/`LatencyStage`; existing `useApiQuery`, `sendResource`, `QueryProblem` | Existing | No new npm package |

Runtime implications:

* The OTel no-op tracer adds microseconds per sample.
* `nvidia-smi` runs only on the operator endpoint and in benchmarks, never per audio frame.
* No training dependency changed.

## 6. Concepts for a beginner

* **Percentiles vs averages.** p95 is the time 95% of samples stay under. In this run,
  Small CUDA with auto-detection had a stable-ASR median of 549 ms but a p95 of 4.07 s.
  The average hides those slow windows, and an agent experiences them as a frozen
  transcript.
* **p99 with small samples.** With 6 finals, p95 and p99 both equal the maximum. The
  report always prints *n* so nobody reads more into it than the data supports.
* **Real-time factor (RTF).** Compute time divided by audio duration. Tiny on CPU here had
  RTF 1.22 (auto) and 0.85 (pinned). Above 1, work piles up without end. Even below 1, the
  bounded queue and 1 s framing add delay.
* **End-to-end vs model time.** Speech end → final event =
  1 s framing + 0.6 s silence hangover + queue + decode. Pinned Small CUDA: decode p95 is
  595 ms, end-to-end p95 1.41 s.
* **OpenTelemetry timestamps.** A span is a named interval with a start and an end. Here
  each stage measurement becomes a span, so a tracing back-end could later show where a
  call's time went. Without a configured SDK, nothing leaves the process.
* **VRAM profiling.** GPU memory is a shared device-wide budget. Whisper Small FP16 used
  about 700–1,000 MB. Under Windows WDDM, CUDA can spill into system memory before raising
  an OOM: the 5th–8th replicas loaded at a constant 3,940 MB, and only the 9th failed.
* **Graceful degradation.** Shed the least important work first. A delayed or missing
  suggestion is acceptable; losing the call or corrupting the transcript is not. Example:
  a real OOM moved ASR to CPU, and the 6 final rows kept their ids with zero failures.

## 7. Data, models and security

* **Data.** Synthetic SAPI speech (no person's voice) and synthetic policies and accounts.
  Model weights live in `.local/models` (ignored by Git).
* **Privacy.** `/live/latency` returns numbers and enums only (a test asserts transcript
  text is absent). Span attributes are stage, device, final flag and generator name. The
  benchmark JSON stores one transcript of the synthetic script per scenario, plus WER.
* **Access.** The latency report requires supervisor or admin (agent → 403). Restore also
  requires the exact origin (no origin → 403). The panel is hidden from agents (browser
  assertion).
* **Failure modes.**
  * No `nvidia-smi` → `gpu: null`.
  * RSS unavailable → `null`.
  * OOM without fallback → analysis paused, call continues.
  * CPU fallback that is too slow → integrity kept, latency unbounded within the queue
    bound (§9).
* **Training:** none. No model-quality claim beyond the WER sanity check.

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/performance` (with DB) | 0 | **21** | 0 | 0 | Included in focused run |
| `pytest tests/performance tests/live_assist tests/streaming tests/api tests/rag tests/security` | 0 | **215** | 0 | 0 | `focused-tests.txt` |
| `pytest tests -q -rs` (full) | 1 | 561 | 28 | 12 | `backend-tests.txt` |
| `ruff check` / `ruff format --check` (239 files) | 0 / 0 | — | — | — | `ruff.txt`, `format.txt` |
| `mypy` strict (103 files) | 0 | — | — | — | `mypy.txt` |
| `pip check` | 0 | — | — | — | "No broken requirements found" |
| `npm run lint` / `typecheck` / `api:check` | 0 | — | — | — | `frontend-*.txt` |
| `npm test` | 0 | **53** (8 files; 50 + 3 new) | 0 | 0 | `frontend-tests.txt` |
| `npm run build:review && build:workspace` | 0 | — | — | — | `frontend-build.txt`; `LivePage` 38.35 kB / 12.46 kB gzip (STEP_27: 32.47 / 10.64) |
| `node tests/frontend/live-latency.mjs` (preview 8794, Small CUDA, `en`) | 0 | **4 scenarios** | 0 | — | `browser-results.json`, 4 screenshots, 4 axe scans with 0 violations |
| `python -m scripts.benchmark_live_latency …` (16 scenarios) | 0 | 16 results | 0 errors | — | `latency-benchmark.json` |

**Full regression detail.** Of the 28 failures, one was this step's expected API path count
(45 → 47). It was fixed and passes in the focused run that followed. The remaining 27 are
**identical by name** to STEP_27's environmental set:

* 15 worker tests: Redis and MinIO are not running;
* 4 tests: `sklearn` is not installed;
* 7 LLM tests: the `jiter` DLL is blocked by Smart App Control and there is no Ollama;
* 1 runtime-provisioning test: this cluster.

The skips are 12 PowerShell-7 diagnostics.

**Problems found and fixed during execution:**

* The project's pinned CUDA wheels were used instead of the versions I first started.
* The OTel dependency was made explicit at the lock's version.
* A Windows RSS handle-width bug was fixed.
* A 390 px accessibility violation (scroll region) was fixed by fitting the table.
* A NUL byte from shell escaping in the preview script was removed.
* Three CUDA warm-ups were added after a first decode took 60 s.
* Auto-detected language was identified as the tail-latency cause; `LIVE_ASR_LANGUAGE`
  was added and measured.

## 9. Analytics

The full table, configuration and definitions are in
[LIVE_LATENCY.md](../benchmarks/LIVE_LATENCY.md). Headline metrics:

| Metric | Baseline | Actual (this step) | Sample / conditions / formula | Interpretation |
|---|---|---|---|---|
| **Stable ASR p95** | 2026-11-10: Small CUDA FP16 final-window inference p95 1.23 s (40 windows, RTX 4060, Docker) | **595 ms** pinned `en` (n=6); 4.07 s auto (n=6); 669 ms with 4 streams pinned (n=24); FR auto 941 ms (n=4); Tiny CPU pinned 7.18 s (n=6) | Decoder wall time of final windows, nearest rank; RTX 3050 native Windows | Pinning the language removes detection flips and temperature-fallback re-decodes. Different GPU and configuration from the baseline, so it is not a like-for-like comparison |
| **Live suggestion p95** | STEP_27: broker overhead only, p95 17.95 ms (n=100, no ASR) | **1.43 s** speech end → suggestion (1 stream pinned, n=5); 1.55 s (2 streams, n=11); 3.01 s (4 streams, n=22); 5.03 s (auto, n=5) | Last speech sample captured → private ready/abstained suggestion emitted; extractive drafting; network excluded | Dominated by stable ASR. Retrieval p95 1–5 ms; final → suggestion 6–21 ms. Qwen not measured |
| **GPU OOM** | Not measured before; an OOM would have been a generic failure → retry → pause | Real OOM on the 9th FP32 replica (VRAM at 3,940/4,096 MB after the 5th). Live path: **1 OOM event → `asr_cpu`**, 32/32 frames, 0 paused rooms, 6 finals, **0 failed rows**; final p95 147.9 s; 5 suggestions paused | One 32 s stream under GPU saturation; `fill_gpu` replicas resident | Integrity holds, latency does not. On this laptop the CPU fallback is a safety net, not a real-time mode |
| **Concurrent streams** | STEP_26: 4 sources, 48/48 frames, Tiny CPU, 12 s replay (other machine) | Small CUDA pinned: **4 streams sustained** (128/128, 0 paused, final p95 3.00 s). Auto: 2 sustained (8.23 s); 4/6/8 paused 3/5/7 rooms. Small CPU: 0 streams (paused at 1). Tiny CPU: 1 stream (4 streams paused 3) | Streams staggered across each second; 32 s; one decode worker; 4 pending windows | The capacity limit is the serial decode queue, not VRAM. 6–8 streams pinned were not run |
| UI delivery (server → browser) | Not measured | p50 8 ms, p95 140 ms, p99 211 ms (n=28) | Same host, loopback, `Date.now() − emitted_at` | Small next to ASR; remote networks are not measured |
| Audio upload round trip | Not measured | p50 125 ms, p95 477 ms (n=38) | Playwright `responseEnd` per 1 s frame POST | Includes per-frame auth/member DB checks and VAD |
| WebRTC jitter | Not measured | 1 ms (one reading) | `inbound-rtp.jitter` | Loopback only |
| Peak VRAM (ASR only) | — | 724–1,012 MB device-wide | `nvidia-smi` every 250 ms | Leaves about 3 GB for other models in theory; not tested |
| Process RAM | — | 336 MB (Tiny CPU) to 737 MB (Small CUDA); 3,101 MB with 8 FP32 replicas | Working set | — |
| Helpfulness, Qwen, BGE-M3, emotion co-residency | — | **Not measured** | No models on this machine | — |

**Uncertainty.** Each scenario ran once. Most p95/p99 values rest on 4–24 finals. The CPU
results include OneDrive contention. The audio is synthetic TTS. Nothing here is a
service-level objective.

## 10. Questions and answers

1. **Why percentiles over averages?** A few very slow windows can be hidden by the average.
   Here, auto-detected English had a 549 ms median stable decode but a 4.07 s p95.
2. **What is real-time factor?** Compute time divided by audio duration. Tiny CPU's RTF of
   1.22 means it falls behind permanently; Small CUDA pinned at 0.22 has headroom.
3. **Why degrade gracefully?** A delayed suggestion is preferable to dropping live audio. In
   the real OOM run, suggestions paused and ASR moved to CPU, but no transcript row failed
   and the call never stopped.
4. **Why did English decode slower than French on the same GPU?** Per-window language
   detection sometimes chose French for the synthetic English voice. Whisper then hit its
   quality thresholds and re-decoded at higher temperatures. Pinning `en` cut p95 from
   4.07 s to 595 ms and WER from 0.51 to 0.17. The trade-off: a pinned language is wrong
   for genuinely mixed-language calls, so it stays opt-in.
5. **Why is VRAM not the concurrency limit? (trade-off)** One decode worker processes
   windows serially to keep GPU use predictable alongside future models. Four pinned
   streams used only about 740 MB, but the queue wait p95 grew to 1.83 s. More workers
   would raise throughput at the cost of more VRAM and contention with Qwen.
6. **Why did the OOM scenario not fail immediately when VRAM was full?** The Windows WDDM
   driver lets CUDA spill into shared system memory. Replicas 5–8 loaded at a constant
   3,940 MB and only the 9th raised a real OOM. Before that point, the visible symptom is
   extreme slowness rather than an error, which is why the panel also shows latency and
   utilisation, not just OOM counts.
7. **How do you know the session was not corrupted?** No revision is published for the
   failed attempt and the *same* window object is retried. The unit test checks a single
   utterance id, monotonic revisions, no `failed` state, an unchanged consent revision and
   a still-allowed room. The real run produced 6 finals with 0 failed rows and 0 paused
   rooms.
8. **Are the OTel spans exported anywhere?** No. Only the API is installed, so the tracer is
   a no-op. Adding an SDK and an exporter later, after a privacy review, makes the same
   spans visible in a tracing back-end without code changes.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Stdlib `ctypes` + `nvidia-smi` | `psutil`, `pynvml` | No new dependency; device-wide view is honest |
| OTel API only | SDK + OTLP exporter | No data leaves the process; ready for later |
| CPU fallback on by default | Pause on OOM | Keeps transcripts flowing; switchable by environment variable |
| Language optional, default auto | Force a language | Multilingual calls (FR/AR/Darija) need auto-detection |
| Modes only degrade automatically | Auto-recover | Avoids device flapping; the operator restores explicitly |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| CPU fallback not real-time on this laptop | High for live quality | Keep LLM and emotion off the GPU during calls; consider a Tiny CPU fallback model (ML) |
| Small samples, single runs | Medium | Repeat scenarios on the RTX 4060 machine with longer audio (Both) |
| Levels 1–2 not auto-triggered | Medium | Hook Ollama/LLM errors and VRAM thresholds into `degrade_to` (Platform) |
| Telemetry is process-local | Low (single worker by design) | Export via the OTel SDK if scaled (Platform) |
| OneDrive and other Docker stacks contend for CPU | Medium for reproducibility | Move the project out of OneDrive or exclude `.local/`; user decision |

**Next eligible step: STEP_29 — Aggregate accurate agent/team operational analytics.** It was
not started. A later STEP_41 (Docker packaging) should carry the CUDA DLL registration and
`LIVE_ASR_LANGUAGE`.

**Next safe command:**

```powershell
.local/venv311/Scripts/python.exe -m scripts.benchmark_live_latency --output docs/implementation/evidence/step28-20261118/latency-benchmark.json --only seq-small-cuda-en-pinned
```

### Evidence checklist

- [x] The latency report includes sample counts (every p50/p95/p99 has *n*; `LIVE_LATENCY.md`).
- [x] Scenarios are reproducible (`scenarios.json`, fixture script, pinned model revisions and
  hashes, commands).
- [x] GPU OOM is handled without corrupting sessions (real OOM run plus unit tests).
- [x] Code, imports and concepts are explained; 8 answered Q&As.
- [x] No secrets or PII committed. Weights, audio and credentials stay in `.local/`.
- [ ] Qwen, BGE-M3 and emotion GPU co-residency: not measured.

## 12. Preparation for the next step

STEP_29 aggregates operational analytics. It can reuse `nearest_rank` and must keep the same
honesty rules: show *n*, avoid averages for latency, and label synthetic data. Live latency
remains process-local. A durable latency history would need persistence and a retention
policy decision first.

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / components | `/workspace/#/live` → `LatencyPanel.tsx` at the bottom of `LivePage`; styles in `live.css` (`.latency-*`) |
| Does not clutter the agent UI | Hidden for the `agent` role (browser assertion); `<details>` collapsed by default; polls only while open (unit test) |
| Real data only | All values come from `/live/latency` or browser measurements; "—" or "Not measured" when n=0; no mock metric copied from the reference |
| Palette | White card `#FFFFFF` on `#F6F6F3`; inner cards `#FAFBF8` with `#ECECE8` borders; text `#182820`; muted `#56645D`; pill `positive` (`#E7F4DC` / `#245333`) for `full`, `caution` amber only for degraded modes; table header `#F6F6F3`. No blue or pink |
| Responsive | 1440 / 1024 / 390 px captures, no horizontal overflow; cards stack at ≤1024 px; the table wraps and fits 390 px |
| Accessibility | 4 axe WCAG 2.0/2.1 A/AA scans, **0 violations** (after fixing the 390 px scroll-region finding); native `<summary>` keyboard toggle; table with `<caption>` and `scope` headers; restore errors use `role="alert"` |
| Screenshots | [1440](evidence/step28-20261118/latency-panel-1440.png), [1024](evidence/step28-20261118/latency-panel-1024.png), [390](evidence/step28-20261118/latency-panel-390.png), [panel detail](evidence/step28-20261118/latency-panel-detail.png) |
| Original Gradio | Unchanged |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:**
  * the same shell (rounded light sidebar, top search and profile bar);
  * large rounded white cards with KPI-style headline figures (lag, VRAM, mode) and small
    explanatory text;
  * a clean table with a soft-gray header;
  * rounded pills and buttons.
- **Intentional differences:**
  * a collapsible developer section instead of always-visible KPI cards (the step
    contract asks not to clutter the agent UI);
  * a table instead of charts, because precise p95/p99 values with *n* matter more than
    trends here;
  * amber only for degraded states.
- **Tokens:** `#F6F6F3`, `#FFFFFF`, `#FAFBF8`, `#ECECE8`, `#182820`, `#56645D`, `#1D5B49`,
  `#E7F4DC` / `#245333`, `#FFF1D7` / `#805016`.
- **Remaining gaps:**
  * no trend chart over time;
  * the panel shows process-local data only;
  * no screen-reader user study.
