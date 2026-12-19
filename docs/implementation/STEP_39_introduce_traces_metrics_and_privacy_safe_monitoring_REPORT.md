# STEP_39 — Introduce traces, metrics and privacy-safe monitoring

**DONE — PASS WITH LIMITATIONS.** All three done gates are met:

* **Trace from upload to result.** One correlation ID runs from upload to result, through the
  API request, the audio, ASR, graph and RAG stages, and (for durable jobs) the queue and the
  worker. Training runs also write their spans.
* **No customer text in telemetry.** Transcript text was searched for in spans, the Prometheus
  scrape, the summary and the logs, and found 0 times. This was checked in a test and in a real
  GPU run (12 segments, 0 found).
* **The dashboard shows real measurements.** It shows stage timings from the real analysis
  graph on the GPU, plus live API requests.

Limitations:

* **Job p95 and failed-job % are "Not measured".** No durable job ran, because Redis and MinIO
  are not running here.
* **The 9 measured pipeline runs all ended "failed".** No local language model is running, so
  summary and QA could not finish. Their timings are therefore not measured.
* **Measured WER and drift indicators have no data yet**: no approved transcript correction
  exists in the preview workspace, and fewer than 20 calls are available.
* **No OpenTelemetry SDK or exporter is installed**, so spans stay in the process. Grafana is
  not shipped.

| Field | Value |
|---|---|
| Step / owner | STEP_39, lead Platform. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-18/19 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `b04c09e` (STEP_38) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Docker Python 3.11 (test runner; GPU training runner with RTX 3050 Laptop 4 GB); `opentelemetry-api` 1.45.1; Chrome |

## 1. Goal and plain-English explanation

**Goal.** Make batch, live and training behaviour visible without ever recording a recording
or a transcript.

**What existed.** The live path had stage timers and OpenTelemetry API spans (STEP_28). Each
error response already carried a request ID. Durable jobs stored their queue wait and
execution time (STEP_09). Nothing connected these into one journey, and nothing covered the
batch graph, RAG or training.

**What was done.**

1. `services/observability/tracing.py`: correlation IDs, content-free spans, an attribute
   allow-list, a bounded store with retention, and JSONL export.
2. Instrumentation:
   * The API boundary records every `/api/v1` request (route template, method, HTTP status).
   * `POST /jobs` hands its trace to the job ID.
   * The worker continues the trace (queue wait, audio fetch, execution).
   * Every LangGraph node gets a span (audio, ASR, RAG, graph).
   * ASR training records its evaluate-before and fit phases.
3. `services/observability/metrics.py`: Prometheus text exposition with no client library,
   plus GPU, memory and job gauges read at scrape time.
4. `services/observability/drift.py`:
   * **measured WER** from approved transcript corrections, per model version;
   * **indicators** (confidence drop, language-mix PSI, review share), labelled as not proof of
     error;
   * alarms with minimum sample counts.
5. `GET /api/v1/observability/summary` (supervisors and administrators, own workspace only) and
   `GET /api/v1/observability/metrics` (administrators, Prometheus format).
6. Configuration: `infrastructure/monitoring/thresholds.json` (one source),
   `prometheus.yml` and `alerts.yml` (optional, not started).
7. Operations monitoring panel on **System health**.
8. `docs/operations/SLO.md`.
9. `scripts/observability_measure.py`: real pipeline timings on GPU.

## 2. Upstream vs implementation

| Area | Upstream `fed4b61` | Before (`b04c09e`) | Now | Compatibility |
|---|---|---|---|---|
| Request tracing | None | Request ID in headers | Request span with route template and status; tenant-tagged | Same responses |
| Batch graph | LangSmith tracing (disabled by `PrivateWorkflow`) | Same | One span per node via `node_span` in `src/graph/workflow.py:build_workflow` | Node functions and order unchanged (14 nodes) |
| Queue / worker | — | Metrics in `analysis_jobs.metrics` | + spans `queue.wait`, `queue.execute`, `audio.fetch`; correlation = job ID | Same job behaviour |
| Training | — | MLflow run (STEP_35) | + `training.run/evaluate_before/fit` spans, `trace.jsonl` next to outputs | Same outputs plus one file |
| Metrics | — | — | `/api/v1/observability/metrics` | New, admin only |
| Drift | — | — | Measured WER and indicators kept apart | New |

## 3. Files

| File | Purpose |
|---|---|
| `services/observability/{__init__,tracing,metrics,drift,router}.py` | The feature |
| `services/api/app.py` | Request span in `Boundary`; router mounted |
| `services/api/routes/jobs.py` | `adopt(job_id)` and the upload-store span |
| `services/workers/runner.py` | Worker spans in the job's trace |
| `src/graph/workflow.py` | `NODE_STAGES`, `node_span`, nodes registered through it |
| `ml/training/train_asr.py` | Training spans and `trace.jsonl` |
| `infrastructure/monitoring/{thresholds.json,prometheus.yml,alerts.yml}` | Limits and optional Prometheus |
| `scripts/observability_measure.py` | Real pipeline measurement |
| `scripts/preview_workspace.py` | Preview 39 loads the measured spans into its workspace |
| `apps/web/src/features/observability/*`, `App.tsx` | Panel and tests |
| `tests/observability/*`, `tests/frontend/observability_page.mjs` | Tests |
| `docs/operations/SLO.md` | Objectives, retention, alarms |

The changes also touched `tests/security/test_access.py` (now 72 operations),
`tests/api/test_api.py` (69 paths) and a timing fix in
`apps/web/src/features/workspace/workspace.test.tsx` (see §9).

## 4. Code explanation

### 4.1 Correlation that survives threads and changes owner (`tracing.py`)

* `correlation()` stores a small mutable `_Scope(id, tenant)` in a `ContextVar`.
* FastAPI runs sync handlers through `run_in_threadpool`, and LangGraph runs nodes in its
  executor. Both copy the context, so they hold the same object: a span recorded there gets the
  same ID.
* `adopt(job_id)` changes `scope.id` in place. Everything recorded later, including the request
  span written when the response ends, goes to the job's trace, and the request ID is kept as
  an attribute.
* `bind_tenant` tags later spans with the workspace, so the summary shows each workspace only
  its own spans.
* A plain `threading.Thread` does not copy context. The test documents that such a span gets a
  new ID.

### 4.2 The content policy (`clean_attributes`)

* Only 16 keys are allowed.
* A string value must match `^[A-Za-z0-9_.:/{}\-]{1,80}$`. This refuses spaces, accents and
  `@`, so no sentence or e-mail can pass.
* A string must not contain 7 or more digits in a row (phone numbers), unless it is a UUID.
* Refused values are counted, never stored.
* Span names follow the same token rule. An exception adds only its class name, never its
  message.

### 4.3 The request span (`Boundary.__call__`)

* Only `/api/v1` paths are traced. Static files are not.
* The status code is captured from `http.response.start`, including error responses that
  bypass the app.
* The route template (`scope["route"].path`) is used, not the raw path, so call IDs do not
  multiply metric series.

### 4.4 Graph nodes (`node_span`)

* The wrapper keeps a single `state` parameter, so LangGraph injects nothing new.
* The 14 node registrations became one dictionary with the same names, functions and order.

### 4.5 Measured error vs indicator (`drift.py`)

* `measured_wer` joins approved `call_annotations` with their call's `model_version_id`. It
  compares each corrected segment's text with the model's original text: word-level Levenshtein
  after case, punctuation and diacritic folding (same rule as `ml/evaluation/evaluate_asr.plain`).
* `indicators` compares the latest 50 calls with the previous 50. Below 20 calls per window,
  the state is `insufficient_data`.

### 4.6 Example (real, `docs/implementation/evidence/step39-20261218/pipeline-measure.json`)

```text
trace 165e4e: request.measure 15548 ms
  audio.intake_step 1436 ms
  asr.transcribe_step 13851 ms   (first call: model load + CUDA start)
  graph.summarize_and_qa_step 232 ms   outcome=failed (no language model reachable)
```

## 5. Imports and dependencies

No new package.

| Import | Origin | Why |
|---|---|---|
| `from opentelemetry import trace` | `opentelemetry-api` 1.45.1 (already a dependency) | `trace.get_tracer` gives spans that are no-ops until an SDK is configured, so an operator can add an exporter without code changes |
| `contextvars.ContextVar` | Standard library | Carries the correlation scope across async tasks and thread pools |
| `collections.OrderedDict`, `threading.Lock` | Standard library | Bounded, thread-safe trace store with oldest-first eviction |
| `uuid.uuid4` | Standard library | Correlation IDs |
| `services.streaming.telemetry.read_gpu`, `nearest_rank`, `process_rss_mb`, `GpuSampler` | Local (STEP_28) | Reuse of the existing nvidia-smi probe and percentile rule |

Alternatives considered:

* `prometheus_client`: not installed, and its default process collectors are Linux-specific.
  The text format is short and is tested line by line here.
* `opentelemetry-sdk`: not installed; adding an exporter means choosing a collector, which this
  local pilot does not run.
* Grafana: not justified, see `docs/operations/SLO.md`.

## 6. Concepts

* **Trace / span**: a trace is one journey; a span is one timed step in it. They share a
  correlation ID.
* **Structured logging vs tracing**: logs are text lines (redacted since STEP_38); spans are
  structured records with a fixed schema, which is what makes a content policy enforceable.
* **Model drift**: the inputs or the model's behaviour change over time. Drift can be
  *indicated* without labels, but accuracy loss can only be *measured* with labels.
* **PSI** (population stability index): Σ (recent − reference) · ln(recent / reference) over
  categories. Below 0.1 means little change; above 0.25 is usually treated as a large shift.
* Example: if 90 % of last week's calls were French and this week 60 % are Darija, PSI rises.
  That is a reason to review Darija transcripts. It does not prove the model got worse.

## 7. Data, privacy and security

* Telemetry carries no audio, transcript, prompt, caller ID or department. A test runs a call
  through the API, then searches spans, the scrape, the summary and the logs for every
  transcript segment: 0 found. The GPU run: 12 segments, 0 found.
* Workspace isolation: the summary filters spans by the caller's tenant. The test adds a span
  from another workspace and checks that it is not counted.
* The Prometheus scrape is process-wide (all workspaces' stage counts, no tenant label) and
  therefore admin-only. In a multi-tenant deployment it should go to a platform operator only;
  this is recorded as a residual risk.
* Retention: 1 hour and 500 traces in memory (the preview raises it to 7 days so the evidence
  run stays visible).
* Data used: `.local/step28-speech-fr.wav` (synthetic Windows voice, evaluation only) and two
  synthetic test clips. No training happened.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Observability tests | `pytest tests/observability` (PostgreSQL) | 15 passed |
| Observability + security + API | `pytest tests/observability tests/security tests/api` | 139 passed |
| Full backend | `sh .local/backend.sh …` | 707 passed (692 at STEP_38); same 21 failed + 10 errors (environment: no Redis, MinIO, git or scikit-learn in the image), 15 skipped; `SAME_FAILURES` |
| Frontend | `npx vitest run` | 88 passed |
| Lint, types, builds | oxlint; TypeScript (58 + 40 files); `build:workspace`; ruff; mypy | clean |
| Real pipeline | `sh .local/tr.sh scripts/observability_measure.py --clips … --repeat 3` | [pipeline-measure.json](evidence/step39-20261218/pipeline-measure.json) |
| Browser | `node tests/frontend/observability_page.mjs` (preview 39) | admin 1440 and supervisor 1024 see 5 traces; agent 390 sees no panel; 0 axe violations |

Problems found and fixed:

* The measured runs first showed "OK" although they ended "failed". The trace now carries the
  outcome and shows **Failed**.
* The access sweep counted 72 operations after the two new routes; the pinned number was
  updated.
* A metrics test depended on test order. It now compares the counter value.
* An empty registry rendered a blank line. It now renders an empty, valid body.
* A frontend test waited only 1 s for a lazily loaded page. That wait is now 5 s; the page and
  its behaviour are unchanged.

## 9. Analytics

All values come from the real GPU run (9 runs: 3 clips × 3) unless stated.

| Metric | Baseline | Actual | Sample / conditions | Interpretation |
|---|---|---|---|---|
| Job p95 (durable queue) | Not measured | **Not measured** | 0 finished jobs; Redis and MinIO not running | Shown as "Not measured" on the dashboard and in the alarm |
| Pipeline run p95 (graph, in process) | Not measured | **15.55 s** (p50 1.59 s) | 9 runs; the cold first run includes model load | p95 is the cold start; warm speech runs take 2.4–2.6 s |
| ASR node | — | cold **13.85 s**; warm speech **0.87–0.98 s**; no-speech clips 62–70 ms | faster-whisper small, CUDA, float16 | Model load dominates the first call |
| Intake node | — | **1.20–1.61 s** per clip | Same | Slowest warm step; candidate for STEP_43 profiling |
| Error % | Not measured | **100 % of runs failed** at summary/QA; 0 span exceptions | No language model reachable (container without network) | Expected; summary/QA timing not measured |
| API server errors (preview) | — | **0 %** of 16 traced requests | Browser session on preview 39 | Below the 20-sample minimum, so the alarm says "Not enough data" |
| GPU utilization | Not measured | peak **100 %**; peak memory **748 MB of 4096 MB** | 88 nvidia-smi samples every 0.25 s | Device-wide numbers, not per process |
| Drift flags | — | **0 flagged; all 3 "insufficient data"** | Preview workspace has fewer than 20 calls per window | Expected; needs a real call history |
| Measured WER | — | **Not measured** | 0 approved transcript corrections in the preview | Needs reviewer corrections |

## 10. Questions and answers

1. **Why trace IDs?** They link the request, the queue, the worker and each graph node into one
   timeline without carrying any content. The job ID becomes the trace ID so the worker, which
   only knows the job, continues the same trace.
2. **Is data drift proof of an accuracy drop?** No. Only labels can measure error, so measured
   WER and indicators are separate fields with separate labels in the UI.
3. **Why retention on telemetry?** Timings and IDs are metadata about real customers' calls.
   They are kept for 1 hour in memory by default and never written to disk unless an operator
   exports them.
4. **Why not record the transcript length or language in spans?** A length plus a timestamp can
   identify a call. Language is already stored with the call under row-level security, so it is
   not duplicated in telemetry.
5. **Trade-off: why write the Prometheus format by hand?** It avoids a dependency and its
   default collectors. The cost is owning about 100 lines of formatting, covered by a
   format-checking test.
6. **What happens if a developer passes a transcript as an attribute?** It is refused, the
   refusal counter rises, and the `Project28TelemetryContentRefused` rule fires.
7. **Why is the first pipeline run so slow?** Whisper is loaded and CUDA initialised on the
   first call (13.9 s). A worker should load the model at start, which the STEP_09 worker does
   with its factory; the measurement script does not.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Job ID adopted as the trace ID | Store the request ID in the job row | No migration; the worker already has the job ID |
| Per-process in-memory store | Collector + database | Matches the local pilot; an SDK exporter can be added later |
| Thresholds in one JSON file | Separate values in code and Prometheus | A test keeps them equal |

| Risk | Rating | Mitigation |
|---|---|---|
| Scrape is process-wide across workspaces | Medium | Admin only; give it to a platform operator in multi-tenant use |
| Spans from plain threads lose the correlation | Low | Use `contextvars.copy_context` or the existing pools |
| Several API processes each hold their own traces | Medium | Add an OpenTelemetry SDK exporter when more than one process runs |

**Next step: STEP_40 — failure modes and recovery.** Use the traces to measure recovery time
and the alarms for retry storms.

### Evidence checklist

- [x] Trace from upload to result (`test_upload_to_result_is_one_trace_with_every_stage`,
  `test_durable_job_trace_continues_in_the_worker`, real GPU traces).
- [x] No customer text in default telemetry (test and GPU run: 0 of 12).
- [x] Dashboard shows actual measurements (screenshots below).
- [x] Imports explained; no new package; no secrets committed.

## 12. Next-step commands

```sh
sh .local/tr.sh scripts/observability_measure.py --clips <permitted clips> --output <file>
curl -H "Authorization: Bearer $ADMIN_TOKEN" http://127.0.0.1:8000/api/v1/observability/metrics
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/health`: `OperationsMonitor.tsx`, `observability.css`, `App.tsx` (`HealthPage`) |
| Before | System health showed liveness, readiness and the identity check only |
| After | Supervisors and administrators also see four figure tiles, time per stage with p95 bars, alarms, trace waterfalls, measured WER and indicators; agents see no panel |
| Truthfulness | "Not measured" and "Not available" where there is no value; "Not enough data" below the sample minimum; failed runs shown as Failed |
| Colours | One green for bars, muted red-brown for errors and firing, neutral for not enough data; no blue or pink |
| Accessibility | Tables with captions and row headers; bars are `aria-hidden` and each has its value in text; 0 axe violations in 3 views |
| Screenshots | [admin 1440](evidence/step39-20261218/monitor-admin-1440.png), [supervisor 1024](evidence/step39-20261218/monitor-supervisor-1024.png), [agent 390](evidence/step39-20261218/health-agent-390.png) |
| Original Gradio | No monitoring view |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:** rounded white cards, small uppercase eyebrow, quiet tables, a single green.
- **Intentional differences:** trace waterfalls are a new pattern, kept monochrome. The stage
  name is written in text, never shown by colour alone.
- **Remaining gaps:** at 1024 px the four tiles wrap to three plus one.
