# Service objectives, telemetry and alarms (STEP_39)

These are **local pilot objectives**, not contractual SLAs. They are measured by the code
named in each row and checked against `infrastructure/monitoring/thresholds.json`, the single
source used by the API (`services/observability/drift.py`) and by the optional Prometheus
rules (`infrastructure/monitoring/alerts.yml`; a test keeps them equal).

## Objectives

| Objective | Target | Measured by | Alarm |
|---|---|---|---|
| Batch job duration | p95 ≤ 300 s over the latest 200 finished jobs, at least 20 jobs | `analysis_jobs.metrics.execution_ms` (worker) | `job_p95_seconds` |
| Failed jobs | ≤ 5 % of the latest 200 finished or failed jobs | job status | `job_error_rate` |
| API server errors | ≤ 5 % of traced requests (HTTP ≥ 500), at least 20 requests | request spans | `request_error_rate` |
| GPU memory headroom | used / total ≤ 0.95 | `nvidia-smi` at read time | `gpu_memory_ratio` |
| Transcription accuracy | measured WER ≤ 0.35 per model version, at least 200 reviewed words | approved transcript corrections vs model text | `measured_wer` |
| Live suggestion latency | see STEP_28 (`services/streaming/telemetry.py`) | live stage timers | — |

An alarm with fewer samples than its minimum reports **Not enough data**, never "normal".

## Drift indicators (not alarms)

Computed on the latest 50 calls against the 50 before them, only when both windows have at
least 20 calls:

* confidence drop (mean segment confidence, reference − recent) > 0.10
* language mix change, population stability index > 0.25
* share of calls sent to human review increased by > 0.15

An indicator is a reason to collect labels. It does not prove that accuracy fell; only the
measured WER (from approved corrections) does.

## Traces

* One correlation ID per journey: the request ID, or the job ID once `POST /jobs` creates a
  durable job (the worker opens the same ID). Training runs get their own ID and write
  `trace.jsonl` next to their outputs.
* Stages: `request`, `queue`, `audio`, `asr`, `graph`, `rag`, `training`, `live`.
* Each span holds a stage, a name, timings, ok/error and allow-listed attributes (route
  template, HTTP status, node, error class, IDs). Free text, e-mail addresses and digit runs
  of 7 or more are refused and counted (`project28_telemetry_dropped_attributes_total`).
* OpenTelemetry: spans are mirrored to the OpenTelemetry **API**. No SDK or exporter is
  installed, so nothing leaves the process unless an operator adds one (`OTEL_TRACES_EXPORTER`
  is reported on the dashboard).

## Retention

| Telemetry | Kept | Control |
|---|---|---|
| In-process traces | 1 hour, at most 500 traces | `TraceStore(max_traces, retention_seconds)` |
| Prometheus samples (if enabled) | Prometheus default 15 days; set `--storage.tsdb.retention.time` | operator |
| Application logs | redacted at creation (STEP_38); rotation is the host's job | `install_log_redaction` |
| Training `trace.jsonl` | with the run's outputs | run folder lifecycle |

## Where to look

* Dashboard: **System health → Operations monitoring** (supervisors and administrators).
* Prometheus scrape: `GET /api/v1/observability/metrics` (administrators; bearer token in a
  secret file, see `infrastructure/monitoring/prometheus.yml`).
* Grafana is **not** shipped: the in-app panel covers the pilot, and a Grafana container
  would add a service, a login and a data store without new measurements.
