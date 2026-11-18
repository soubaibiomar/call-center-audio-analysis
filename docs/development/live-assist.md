# Grounded live agent assistance (STEP_27)

Optional, private suggestions for an agent during a consented browser call. A suggestion is
built only from an approved, ACL-permitted policy passage and is never sent anywhere: the
agent reads, copies, edits or ignores it.

## Data flow

```
final transcript row (other participant, redacted)
  -> LiveAssistant.observe          services/streaming/assistant.py   (stable rows only)
  -> rate limit / single flight     per subscriber + one global generation slot
  -> LiveAssistGraph (LangGraph)    src/agents/live_assist.py
       screen   bounded context (6 turns / 1,200 chars), injection screen, query
       retrieve RankedPolicyService: ACL-filtered top-3 + relevance/margin gate,
                then exact extractive validation (effective date, excerpt, injection)
       draft    ExtractiveDrafter (default) or QwenDrafter (local Ollama, opt-in)
       guard    completion claims, overrides, PII, unsupported high-risk actions
       abstain  any failed gate -> "No approved policy" card, escalate
  -> LiveEvent{type:"assist"} queued to the subscriber's socket only
```

## Enabling it

Assistance is off unless `LIVE_ENABLED=true` and `LIVE_ASSIST_ENABLED=true`, and a policy
scope is configured:

| Variable | Meaning |
|---|---|
| `LIVE_ASSIST_KNOWLEDGE_URL_FILE` | File holding the pgvector knowledge database URL |
| `LIVE_ASSIST_EMBEDDING_PATH`, `LIVE_ASSIST_EMBEDDING_REVISION` | Pinned local BGE-M3 directory and revision (STEP_17) |
| `LIVE_ASSIST_DEPARTMENT` | Department whose approved policies may be cited |
| `LIVE_ASSIST_DRAFTER` | `extractive` (default) or `qwen` (verified-local Ollama model) |
| `LIVE_ASSIST_MIN_INTERVAL_SECONDS` | Minimum seconds between suggestions per agent (2–120, default 8) |
| `LIVE_ASSIST_TIMEOUT_SECONDS` | Upper bound for one suggestion (1–60, default 20) |

Tests and the loopback preview inject a factory instead (`create_app(live_assist=...)`).

## HTTP surface

| Route | Purpose |
|---|---|
| `PUT /api/v1/live/sessions/{id}/assist` | Opt in/out; requires current two-party analysis consent and revision |
| `POST /api/v1/live/sessions/{id}/assist/cancel` | Cancel the caller's in-flight suggestion |
| `POST /api/v1/live/sessions/{id}/assist/feedback` | Record `copied`, `used`, `dismissed` or a helpful rating |
| `GET /api/v1/live/assist/metrics` | Supervisor/admin, tenant-scoped in-memory counters and latency percentiles |

No route accepts text to deliver to a participant, customer or tool.

## Commands

```powershell
$env:PROJECT28_TEST_ADMIN_URL_FILE='.local/step27_test_admin_url'
$env:PROJECT28_TEST_APP_URL_FILE='.local/step27_test_app_url'
$env:PROJECT28_KNOWLEDGE_TEST_URL_FILE='.local/step27_knowledge_url'
python -m pytest tests/live_assist -q
python -m scripts.benchmark_live_assist --knowledge-url-file .local/step27_knowledge_url --output docs/implementation/evidence/step27-20261117/assist-benchmark.json
$env:PROJECT28_PREVIEW_STEP='27'; $env:PROJECT28_PREVIEW_PORT='8792'; python -m scripts.preview_workspace
node tests/frontend/live-assist.mjs
```

The STEP_27 preview replaces speech recognition with a scripted sentence and uses synthetic
policies with a lexical test-double embedder. It demonstrates the assistance UI and its
safety boundaries, not recognition or retrieval quality.

## Known limits

* Relevance thresholds (0.35 similarity, 0.05 margin) are prototype values; they must be
  recalibrated for BGE-M3 on an approved, labeled query set before use.
* High-risk detection is a bilingual keyword list, not a classifier.
* Helpfulness requires human reviewers; the feedback endpoint collects ratings but no
  reviewer study has been run.
* Metrics are in memory and reset on restart. No suggestion or transcript text is persisted.
