# Architecture of the delivered system (Project 28)

Status: STEP_45, 2026-12-19. [`docs/architecture.md`](../architecture.md) describes the original
upstream Gradio application, which still works. This page describes what was added around it.

```mermaid
flowchart LR
    B["Browser<br/>React workspace"] -->|HTTPS + signed token| API["FastAPI<br/>services/api"]
    B <-->|peer audio| B2["Second browser"]
    B -->|consented audio frames| LIVE["Live pipeline<br/>services/streaming"]
    LIVE --> ASR["faster-whisper"]
    LIVE --> AST["Cited suggestions<br/>src/agents/live_assist.py"]
    API --> PG[("PostgreSQL<br/>row-level security")]
    API --> S3[("Object store<br/>audio")]
    API --> RQ[("Redis queue")]
    RQ --> W["Worker<br/>services/workers"]
    W --> G["LangGraph analysis<br/>src/graph"]
    G --> ASR
    G --> LLM["Language model<br/>not installed here"]
    G --> KB["Company policies<br/>services/knowledge"]
    W --> PG
    PG --> TR["Datasets, training, decisions<br/>ml/"]
    TR --> MLF["MLflow"]
```

## Parts

| Part | Code | Responsibility | Detail |
|---|---|---|---|
| Web workspace | `apps/web` | Eleven pages for agents, supervisors and administrators | STEP_22–24, 42 |
| API | `services/api` | 74 operations, identity, roles, rate limits | [API guide](../api/README.md), [schema](../api/openapi.json) |
| Analysis | `src/graph`, `src/agents` | Audio checks → transcript → redaction → policy evidence → summary → QA → report | [upstream design](../architecture.md) |
| Durable jobs | `services/workers` | Queue, retries, one result per upload | [durable jobs](durable-jobs.md) |
| Live calls | `services/streaming` | Two-party consent, incremental transcript, private suggestions | STEP_25–28 |
| Knowledge | `services/knowledge` | Approved documents, permissions, citations | STEP_17–18 |
| Review and coaching | `services/reviews`, `services/coaching` | Human corrections, coaching plans with evidence | STEP_24, 30, 31 |
| Learning | `ml/`, `services/api/model_deploy` | Permitted datasets, training, criteria, approval, rollback | [model deployment](../mlops/MODEL_DEPLOYMENT.md) |
| Database | `migrations` | 11 migrations, tenant isolation | [schema](../database/schema.md) |
| Operation | `compose.yaml`, `services/observability` | Local stack, traces, alarms | [deployment](../deployment/LOCAL.md), [runbook](../operations/RUNBOOK.md) |

## Rules that hold everywhere

* **Tenant isolation is in the database**, not only in the API: row-level security is forced, and the
  application uses a restricted account.
* **Nothing leaves the computer by default.** Models are read from local folders and the language
  model address points nowhere until an operator sets it.
* **A suggestion is never sent.** It is shown privately to the agent.
* **No model changes by itself.** Criteria, an administrator's approval and a trial come first.

## Known gaps in the design

* Workers and live calls load the approved speech model, but only once the hash of its converted
  `model.bin` is recorded ([how](../mlops/MODEL_DEPLOYMENT.md)). `shadow` is recorded, not executed.
* The live session store is in one process, so live calls run on a single API instance.
* Direct browser connection only, with no relay server: calls may fail across restrictive networks.
