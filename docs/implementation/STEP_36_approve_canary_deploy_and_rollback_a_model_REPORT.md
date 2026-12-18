# STEP_36 — Approve, canary, deploy and roll back a model

**DONE — PASS WITH LIMITATIONS.** A model version can now be used for calls only after eight
measured criteria pass, an administrator other than the training requester approves it, and a
shadow or canary trial runs. Every decision is recorded and cannot be edited, and a rollback
restores the exact previous version. The real STEP_34 candidate fails three criteria and was
rejected.

Limitations:

* **The production worker is not connected yet.** The faster-whisper worker does not read the
  serving plan, and the STEP_34 candidate is in Transformers format, which it cannot load. The
  loading, health check, canary, shadow and rollback rules were run on the GPU with a
  Transformers engine (`ml/evaluation/check_serving.py`).
* **No real candidate passes.** The full path was shown with a **synthetic** candidate whose
  numbers are invented and labelled as such ("synthetic-demo"). Its results are not quality
  claims.
* **The rollback proof relies on the hash.** On the 19 clips, the candidate and the current model
  wrote the same text, so a changed answer cannot show which model is active.

| Field | Value |
|---|---|
| Step / owner | STEP_36, lead MLOps. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-17 to 2026-12-18 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `38d35d9` (STEP_35) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11, RTX 3050 Laptop 4 GB; PyTorch 2.14.1+cu126 and Transformers 5.27.1 in Docker; PostgreSQL 17 migrated to `0011_model_decisions`; Chrome for the UI |

No push, deployment, purchase or download. No customer audio was used.

## 1. Goal and plain-English explanation

**Goal.** A model that answers every call must not change because someone, or some script,
decided alone. And if a new model behaves badly, the old one must come back quickly and exactly.

**Problem solved.** After STEP_35 a candidate was registered with verified weights, but nothing
said whether it could be used, who allowed it, or how to undo it.

**What was done.**

* **Criteria** (`ml/registry/gates.py`): eight checks computed from recorded numbers: weights
  hash, improvement on the locked test, no worse language, all languages measured, test size,
  errors while running, latency and GPU memory. A criterion without a measurement fails.
* **Serving rules** (`ml/registry/serving.py`): load only verified weights, check health before
  switching, shadow (compare only), canary (a share of calls, with the current model answering
  if the new one fails), automatic stop of the trial after 3 errors, and rollback.
* **Real measurement** on the GPU: both models on 19 clips, then a switch and a rollback.
* **Decisions** (`services/api/model_deploy/`, table `model_decisions`): a state machine with a
  human approval step, written reasons, the hash the person saw, and an append-only history.
* **Interface**: an "Approval and deployment" section in Model lab with each criterion, the
  allowed and blocked actions and why, a confirmation box with a reason, and the history.

**Not done.** The worker is not connected (see above). No automatic rollback on live error rate.
No model other than ASR.

## 2. Upstream vs implementation

| Area | Upstream `fed4b61` | Before this step (`38d35d9`) | Now | Compatibility |
|---|---|---|---|---|
| Model choice | Fixed in configuration | Registry facts, no decision | States, criteria and approval (`services/api/model_deploy/service.py:decide`) | Existing model rows stay `candidate` until a decision |
| Quality gates | None | STEP_34 recommendation only | `ml/registry/gates.py:evaluate`, policy file | New |
| Trial on calls | None | None | `ModelSlot.challenge` shadow / canary | New, not wired to the worker |
| Rollback | None | None | `decide(... "rollback")` and `ModelSlot.rollback` | New |
| Audit | Generic audit table | Training runs | `model_decisions`, append-only, RLS | New table, migration 0011 |
| UI | Gradio had no model view | Experiments and registry | Approval and deployment section | Previous sections unchanged |

`git diff --stat 38d35d9` (tracked files): 14 files, about 1,200 lines added (most of them the
generated OpenAPI and schema files). New files are listed in §3.

## 3. Files

| File | Purpose |
|---|---|
| `configs/registry/asr-gates.json` | Thresholds of the eight criteria |
| `ml/registry/gates.py` | `GatePolicy`, `ServingMeasurement`, `ServingCheck`, `Gate`, `GateReport`, `evaluate` |
| `ml/registry/serving.py` | `ModelRef`, `ModelSlot`, `verify`, `in_canary`, `ModelLoadError` |
| `ml/evaluation/check_serving.py` | GPU measurement and switch/rollback rehearsal on real weights |
| `migrations/versions/0011_model_decisions.py` | Table, checks, RLS, append-only trigger |
| `services/api/db/models.py` (`ModelDecision`), `admin.py`, `settings.py` | Model, grants, schema revision |
| `services/api/model_deploy/contracts.py` | `DecisionRequest`, `DeploymentView`, `DeploymentPage`, `ServingPlan` |
| `services/api/model_deploy/service.py` | `decide`, `deployments`, `serving_plan`, `record_serving`, `install_champion` |
| `services/api/model_deploy/router.py`, `services/api/app.py` | Two routes, mounted with authentication |
| `apps/web/src/features/learning/ModelDeployments.tsx`, `learning.css` | UI section |
| `apps/web/src/features/models/ModelsPage.tsx` | Notice updated; section added |
| `apps/web/src/lib/api/client.ts`, `scripts/generate-api.mjs`, generated files | Path allowlists and types |
| `scripts/preview_workspace.py` | `step36_seed` for the preview |
| `tests/mlops/test_gates.py`, `test_serving.py`, `test_deployment.py`, `conftest.py` | Tests |
| `apps/web/src/features/learning/deployment.test.tsx`, `tests/frontend/model_deployment.mjs` | UI tests |
| `docs/mlops/MODEL_DEPLOYMENT.md` | Operator guide |
| `docs/implementation/evidence/step36-20261217/` | Measurements, test logs, screenshots |

The step prompt suggested `services/api/routes/model_deploy.py` and `services/workers/`. The API
code follows the existing layout (`services/api/<feature>/`). Nothing was changed in the workers.

## 4. Code explanation

### 4.1 Criteria (`ml/registry/gates.py:evaluate`)

`evaluate(summary, entry, serving, policy)` returns one `Gate` per criterion with `passed`,
`failed` or `not_measured`, plus the measured and required values in words. A missing registry
entry or serving check gives `not_measured`, and `GateReport.passed` is true only when all eight
passed. The thresholds come from a file, so changing them is a reviewed change.

### 4.2 Decisions (`services/api/model_deploy/service.py`)

1. `decide` refuses anyone but an administrator (403) and unknown models (404).
2. `_lock` takes a PostgreSQL transaction lock per tenant and family, so two decisions never
   interleave and there is never a second current model.
3. The hash in the request must equal the stored one (409), so the person approves what they saw.
4. `_blocked` returns a reason in plain words or nothing. The same function fills the "blocked"
   list in the UI, so the screen and the server cannot disagree.
5. `deploy` writes two rows: the current model becomes `retired` with a link to its replacement.
   `rollback` also writes two rows: the bad model becomes `rejected` and the model it replaced
   becomes `deployed` again.
6. The state is not stored on `model_versions`. It is the last row of `model_decisions`, so the
   history and the state cannot diverge.

### 4.3 Serving (`ml/registry/serving.py:ModelSlot`)

`activate` checks the hash of every weight file, loads the model, runs a health check, and only
then replaces the current model. In canary mode, `in_canary` puts a call in the trial from a hash
of its identifier, so the same call always goes to the same model. A failing canary call is
answered by the current model; after 3 failures the trial stops.

### 4.4 Example

```text
POST /api/v1/model-versions/<pilot>/decisions {"action":"approve", ...}   -> 409
GET  /api/v1/model-deployments  -> blocked: "Some criteria failed or were not measured."
```

## 5. Imports and dependencies

No new third-party package. New imports:

| Import | Origin | Why |
|---|---|---|
| `from sqlalchemy import func` (`pg_advisory_xact_lock`, `hashtextextended`) | SQLAlchemy 2.0, already used | One decision at a time per family |
| `from ml.registry.gates import ...` | Local | Same criteria in API, tests and measurement |
| `from ml.registry.entry import RegistryEntry`, `ml.training.summary` | Local (STEP_34/35) | Inputs of the criteria |
| `hashlib`, `time`, `dataclasses`, `typing.Protocol` | Standard library | Hash checks, timings, slot state, engine interface |
| `torch`, `transformers` (`check_serving.py` only) | Training image, already pinned | Real GPU measurement |

## 6. Concepts

* **Model registry**: a list of versions with their weights hash and facts. Here MLflow (STEP_35)
  plus `model_versions`.
* **Shadow evaluation**: the new model receives a copy of the audio; its text is kept for
  comparison only. Agents never see it.
* **Canary rollout**: a small share of real calls (here 1 to 50 %) uses the new model, with the
  old one as fallback. Example: at 10 %, about 1 call in 10, always the same calls.
* **Rollback**: putting back the previous version. Here it restores the exact version, checked
  by its hash, not "the latest one that looks fine".

## 7. Data, privacy and security

* No training happened in this step. The measurement used 19 permitted evaluation clips
  (synthetic voices and the renewed Common Voice clips). No expired dataset was read.
* Decisions are stored per tenant with row-level security; another tenant reads 0 rows (tested).
* The application role can only read and insert `model_decisions`; even the owner cannot update
  or delete without dropping the trigger (tested).
* Reasons are free text. The UI asks for no customer details; this is not enforced.
* Errors return status codes without details.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Criteria and serving rules | `sh .local/ds.sh -m pytest tests/mlops/test_gates.py tests/mlops/test_serving.py` | 17 passed |
| Decisions on PostgreSQL | `pytest tests/mlops tests/ml tests/api` (step36 database) | all passed after regenerating OpenAPI (first run: 1 failure, the stale OpenAPI file) |
| Full backend | `sh .local/backend.sh ...` | see [backend-tests.txt](evidence/step36-20261217/backend-tests.txt): 669 passed (661 at STEP_35), same 21 failed + 10 errors as STEP_33–35 (no Redis, MinIO, git or scikit-learn in the image), 15 skipped; `SAME_FAILURES` |
| Frontend unit | `npx vitest run` | 82 passed (79 at STEP_35; 3 new) |
| Lint, types | `npm run lint`; `.local/typecheck-js.mjs` | 0 warnings; 0 errors (51 + 36 files) |
| Python lint, types | `ruff check`, `mypy src services ml` | clean; 156 files, no issues |
| Real GPU | `ml/evaluation/check_serving.py` | [serving.json](evidence/step36-20261217/serving.json) |
| Browser | `node tests/frontend/model_deployment.mjs` | 4 assertion groups, 6 screenshots, 0 axe violations, 0 HTTP errors |

PostgreSQL tests (`tests/mlops/test_deployment.py`, 8): bad candidate refused then rejected;
full path and exact rollback; requester cannot approve; roles and wrong hash; challenger needs a
champion and is alone; 4 simultaneous deploys give one 201 and three 409; audit append-only and
tenant isolation; owner commands refuse wrong targets.

## 9. Analytics

| Metric | Value | Sample, conditions | Interpretation |
|---|---|---|---|
| Rollback seconds | **38.6 s** (activation 128.6 s) | 1 switch and 1 rollback on the RTX 3050, Transformers engine, machine under memory pressure | Includes loading 967 MB from disk and the health check. Not a production figure |
| Rollback (decision only) | 0.22 to 0.36 s in the UI | 1 browser run, local API | Time to record the decision, not to reload a model |
| WER regression delta | **0 word errors** (15.6 % to 15.6 %) | Frozen French test, 32 words; synthetic French 79 and English 82 words | No regression, no improvement; far below the 1,000 words required |
| Inference errors | **0 / 19** for each model | 19 clips | No failure seen; too few clips for a rate |
| Latency | p95 0.758 s vs 0.815 s (ratio 1.08); real-time factor 0.19 / 0.20 | 19 clips, GPU | Within the 1.1 limit |
| Peak GPU memory | 1,190 MiB each | Same | Within 3,600 MiB |
| Criteria of the real candidate | 5 passed, 2 failed, 1 not measured | — | Rejected |

## 10. Questions and answers

1. **Why no self-authorizing deployment?** Numbers can be wrong or incomplete, and someone must
   answer for the change. The server refuses approval by the person who requested the training,
   and refuses it when any criterion is missing.
2. **What is shadow mode?** The new model hears the same audio but its text is only compared.
   Agents keep seeing the current model's text, so a bad model harms no call.
3. **Why test rollback?** A broken model affects every incoming call. An untested rollback may
   fail exactly when it is needed. Here it was run on real weights and in the database.
4. **Why is approval not deployment?** Approval says "this may be tried". The model still has to
   go through shadow or canary first, so a problem the test set missed shows up on a few calls.
5. **Why compare a hash rather than a version name?** Names can be reused; the hash identifies
   the exact files. A decision with a different hash is refused (409).
6. **Failure / trade-off: why did the real candidate fail?** Its test has 32 words instead of
   1,000, it is not better, and Darija and Arabic are not measured. Lowering the thresholds would
   let it through, but would also let through models that are worse on the languages that
   matter. The thresholds were kept.
7. **What happens if two administrators click "deploy" together?** A transaction lock per family
   lets one through; the other gets 409 (tested with 4 parallel requests).

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| State derived from the decision history | A state column | One source of truth |
| Canary maximum 50 % | Any percentage | Above half, it is a deployment |
| Synthetic passing candidate in the preview only | Lower thresholds | Shows the path without a false quality claim |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| Worker not connected to the serving plan | High | Convert the candidate to CTranslate2 and read `serving_plan` in the worker (MLOps) |
| No automatic rollback on live errors | Medium | STEP_39 monitoring thresholds |
| Rollback time measured once | Medium | Measure again in STEP_43 benchmarks |

**Next step: STEP_37 — Learning interfaces for other neural networks.**

### Evidence checklist

- [x] Bad candidate rejected (real pilot and test).
- [x] Approved checkpoint loads (real weights, hash checked, health check).
- [x] Rollback restores the exact previous version (hash in GPU rehearsal; identifier and hash in PostgreSQL).
- [x] Every new import explained.
- [x] Tests and numbers logged, including the failure fixed during the step.
- [x] No secrets or customer audio committed.

## 12. Next-step commands

```sh
sh .local/tr.sh -m ml.evaluation.check_serving --help
DS_ARGS="-e PROJECT28_TEST_ADMIN_URL_FILE=.local/step36_test_admin_url.docker -e PROJECT28_TEST_APP_URL_FILE=.local/step36_test_app_url.docker" sh .local/ds.sh -m pytest tests/mlops -q
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/models`: `ModelDeployments.tsx`, `learning.css` |
| Approval with confirmation | A box names the action, the version, the weights hash and the effect, and needs a reason of at least 10 characters |
| Access control | Administrators act; supervisors read only, with a note; agents get nothing (403, tested in the browser) |
| Audit trail | History per version with states, action, time, person and reason |
| Candidate vs current model | Criteria table with measured and required values; the current model's card beside it |
| Failure states | Failed (red-brown) and Not measured (amber) labels; blocked actions with reasons; error messages for 409 and 422 |
| Palette | Existing neutral, green and amber tokens, plus one muted red-brown for "Failed". No blue or pink |
| Responsive, accessibility | 1440, 1024 and 390 px without horizontal overflow; 6 axe scans, 0 violations; the confirmation is a `fieldset` with a `legend` |
| Screenshots | [real candidate refused](evidence/step36-20261217/deploy-real-refused-1440.png), [canary](evidence/step36-20261217/deploy-canary-1440.png), [after rollback](evidence/step36-20261217/deploy-after-rollback-1440.png), [supervisor 1024](evidence/step36-20261217/deploy-supervisor-1024.png), [supervisor 390](evidence/step36-20261217/deploy-supervisor-390.png), [admin 390](evidence/step36-20261217/deploy-admin-390.png) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Screenshots:** linked in §13 and viewed.
- **Matching:** white rounded cards, small muted labels, pill status labels, quiet tables.
- **Intentional differences:** a muted red-brown label for failed criteria, because "failed" and
  "not measured" must not look the same.
- **Accessibility:** tables become labelled rows on mobile; no screen-reader user study.
- **Remaining gaps:** on mobile the page is long (every criterion is a block); no filter by state.
