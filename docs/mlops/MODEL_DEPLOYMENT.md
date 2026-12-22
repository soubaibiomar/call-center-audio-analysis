# Model approval, trial and rollback

This guide explains how a trained model version is checked, approved, tried on calls, used for
every call, and removed again. It covers STEP_36. The commands run inside the Docker images of
this project.

## States

| State | Meaning | Used for calls? |
|---|---|---|
| `candidate` | Registered weights with a recorded hash | No |
| `evaluated` | The eight release criteria were computed and saved | No |
| `approved` | Every criterion passed and an administrator approved it | No |
| `shadow` | Also transcribes calls; agents keep the current model's text | No (compared only) |
| `canary` | Transcribes 1 to 50 % of calls; on error the current model answers | Yes, for that share |
| `deployed` | The current model for every call (one per family) | Yes |
| `retired` | Replaced, kept so it can be restored | No |
| `rejected` | Refused or rolled back; can never be used again | No |

A version reaches `deployed` only from `shadow` or `canary`. Approval is not deployment.

## The eight criteria (`configs/registry/asr-gates.json`)

1. Stored weights match the weights that were evaluated (SHA-256).
2. Fewer word errors than the current model on the locked test.
3. No language slice has more word errors than before.
4. Every language in the policy (ar, ary, en, fr) has a result.
5. At least 1,000 reference words in the locked test.
6. Zero errors when the model runs on at least 16 clips.
7. p95 latency at most 1.1 times the current model's, and real-time factor at most 0.5.
8. Peak GPU memory at most 3,600 MiB.

A criterion that was not measured does not pass.

## Who can do what

* Agents: nothing (403).
* Supervisors: read the states, criteria and history.
* Administrators: decide. They must write a reason (10 to 500 characters) and send the weights
  hash they saw; a different hash returns 409.
* The person who requested the training cannot approve it.

## Commands

Measure a candidate against the current model on the GPU (one heavy job at a time):

```sh
sh .local/tr.sh -m ml.evaluation.check_serving \
  --baseline <current model folder> --candidate <candidate folder> \
  --output docs/implementation/evidence/<run>/serving.json
```

Record that measurement and the current model, as the database owner, using the
`record_serving` and `install_champion` functions of `services/api/model_deploy/service.py`.
They refuse a hash that is not registered and a second current model.

Then decide in **Model lab, Approval and deployment**, or through the API:

```http
POST /api/v1/model-versions/{id}/decisions
{"action": "evaluate", "expected_sha256": "<64 hex>", "reason": "Release check of version 3."}
```

Actions: `evaluate`, `approve`, `reject`, `shadow`, `canary` (with `percent`), `deploy`,
`rollback`.

## Rollback

`rollback` on the current model marks it `rejected` and puts back, in one transaction, the exact
version it replaced (same identifier and hash). Both rows are written to `model_decisions`, which
cannot be updated or deleted. In the serving code, `ModelSlot.rollback` verifies the hash of the
previous weights before loading them, and runs a health check before switching.

## What the workers load

Since 2026-12-22 the batch worker, `POST /api/v1/calls/analyze` and live calls read `serving_plan`.

The ledger approves the hash of `model.safetensors`; faster-whisper loads a converted `model.bin`,
which has another hash. The database owner ties the two together once per version. **A version
without this record is never served.**

```python
record_runtime(session, tenant_id, "<approved model hash>", "<sha256 of model.bin>")
```

The function is in `services/api/model_deploy/service.py`. A second, different hash is refused:
register a new version instead. For a model registered directly from its `model.bin`, pass the same
hash twice. Put the converted folder beside the configured model (`.local/models/<any name>/`):
workers find it by content, not by name, and hash it again right before loading.

| Situation | Model used | Stored `stage` / `reason` |
|---|---|---|
| Deployed version | that version | `primary` / `approved` |
| Call falls in the canary share | the canary | `canary` / `canary` |
| Canary file missing, changed, or failing on the call | deployed version; the whole call is decoded again | `fallback` / the cause |
| Three canary errors in one process | deployed version until the next decision | `fallback` / `canary_stopped` |
| Deployed version cannot be loaded | the version it replaced | `fallback` / the cause |
| Nothing servable in the ledger | the configured default | `fallback` / for example `no_approved_model` |

* The canary share depends on the call ID (live: the room ID), so it is the same on every worker.
* Batch reads the plan for each job. Live calls read it at most every `ASR_PLAN_REFRESH_SECONDS`
  (default 15) and switch at the next utterance.
* Provenance of a job is in `calls.model_version_id` and `analysis_jobs.metrics["asr"]`. The
  synchronous route stores the version only. Live utterances leave a trace span that is kept in
  memory for one hour.
* Transcripts of governed models are cached per model, so a rollback never returns rejected text.

## Not done yet

* `shadow` is recorded but not executed: those calls use the deployed model, and nothing is compared.
* The STEP_34 candidate is in Transformers format; converting it to CTranslate2 is a manual step.
* Live provenance is not durable.
