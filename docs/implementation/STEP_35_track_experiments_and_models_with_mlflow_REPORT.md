# STEP_35 — Track experiments and models with MLflow

**DONE — PASS WITH LIMITATIONS.** The real STEP_34 run can be queried in a private MLflow
server, its candidate points to verified weights, and nothing is reachable without a login.

Limitations:

* **One run only.** The comparison table works, but there is one real experiment to compare.
* **Local server.** It listens on this computer only, over HTTP, with one shared account and
  SQLite. That is enough for local work, not for a team.
* **No automatic backup** of the MLflow volume.

| Field | Value |
|---|---|
| Step / owner | STEP_35, lead Platform. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-17 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `dae24fe` (STEP_34) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | MLflow 3.17.2 in Docker (`project28-mlflow:3.17.2`), Python 3.11; PostgreSQL 17 at `0010_dataset_versions`; frontend on Windows 11 and Chrome |

No push, deployment or public exposure. Two small Python packages (Flask-WTF, WTForms) were
downloaded from PyPI and pinned by hash. The MLflow base image was already on this computer and
belongs to another project too; that project's container was not touched.

## 1. Goal and plain-English explanation

**Goal.** For any model, be able to answer: which data, which settings, which code, which
scores, and are these really the files that were tested?

**Problem solved.** After STEP_34, the proof was in a few JSON files. Nothing linked them to the
967 MB model file, and a second experiment could not easily be compared with the first.

**What was done:**

1. A private MLflow server with logins (`infrastructure/compose/mlflow.local.yml`).
2. `ml/registry/tracking.py`: logs a run, stores the model, downloads it again, checks its
   hash, then registers it as `candidate`.
3. The real STEP_34 run was logged: 17 settings, 32 measurements, 13 lineage facts, the model.
4. The platform stores the verified link, and Model lab shows an experiment table and a registry
   card.

**Not done:** no deployment and no `champion` alias (STEP_36). The browser never talks to MLflow.

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_35 | STEP_35 | Compatible? |
|---|---|---|---|---|
| Experiment tracking | None | JSON receipts | MLflow runs | Additive |
| Model registry | None | Table rows with a hash | MLflow version + verified link in the row | Uses the existing `artifact_uri` and `metrics` columns; no migration |
| API | Gradio | `GET /training-runs` | Same path, plus `registry` and `provenance` | Additive fields |
| Model lab | None | Run cards | + experiment table, + registry card | Additive |

**Git:** `evidence/step35-20261217/git-*.txt`.

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `infrastructure/mlflow/Dockerfile` | created | Official image + login dependency, hash-pinned, non-root user | Built, run |
| `infrastructure/compose/mlflow.local.yml` | created | Loopback port, login, read-only container, health check | `mlflow-checks.txt` |
| `ml/registry/entry.py` | created | `RegistryEntry`, `Provenance`, `provenance` | `test_tracking.py` |
| `ml/registry/tracking.py` | created | `register`, `verify_registered`, `metrics`; command | `test_tracking.py` (5) |
| `services/api/training/service.py` | modified | `record_entry` (owner only), `registry` and `provenance` in the page | `test_training_runs.py` |
| `scripts/record_training_run.py` | modified | `--registry-entry` | Same functions |
| `docs/mlops/EXPERIMENT_TRACKING.md` | created | Start, use, limits | Commands executed |
| `docs/api/openapi.json`, `apps/web/src/lib/api/*` | modified | Contracts | `api:check` |
| `TrainingRuns.tsx`, `learning.css`, `training.test.tsx` | modified | Table and card | Vitest, browser |
| `tests/mlops/{receipts,test_tracking}.py`, `tests/frontend/experiments.mjs` | created | Tests | Executed |
| `scripts/preview_workspace.py` | modified | Preview 35 | Executed |

The prompt proposed `services/api/routes/models.py`. The route stayed in `services/api/training/`,
because it returns the same runs.

## 4. Code explanation

### 4.1 Register, then prove (`register`)

```python
summary = summarize(run_path, evaluation_path)          # 1
unsafe = [... for p in model_dir.rglob("*") if p.suffix.lower() in UNSAFE]   # 2
if file_sha256(model_dir / WEIGHTS) != summary.model_sha256: raise ...       # 3
...
size = verify_registered(client, summary.name, version.version, summary.model_sha256)  # 4
client.set_registered_model_alias(summary.name, "candidate", version.version)          # 5
```

1. The run and evaluation must name the same dataset, base weights and candidate weights.
2. Formats such as `.pkl` or `.bin` can run code when loaded, so they are refused.
3. The local file must be the one that was scored.
4. The file is downloaded from the store and hashed again. An upload that "worked" is not proof.
5. Only then does the version get its alias. On any error, the run is marked `FAILED`.

### 4.2 Code identity

Two facts are kept: the Git commit, and a hash of the training source files taken during the
run. The hash is the stronger one, because it is correct even if the code was not committed.

### 4.3 The server

`--app-name basic-auth` asks for a login on every route except `/health`. New users have no
permission by default. `--allowed-hosts` rejects requests for other host names, which blocks
DNS rebinding (a website making the browser talk to a local server). The container has a
read-only file system, no Linux capability and 1.5 GB of memory at most.

### 4.4 Example

Command in `docs/mlops/EXPERIMENT_TRACKING.md`. Real result: `registry-entry.json`, run
`d17be0a3…`, version 1, 966,995,080 bytes verified in 66 seconds in total.

## 5. Imports and dependencies

| Import | Origin / version | Use | Alternative |
|---|---|---|---|
| `mlflow.MlflowClient` | Third-party 3.17.2 | Create runs, upload, register, search | Own tables: no file store or search |
| `mlflow.entities.{Metric, Param, RunTag}` | Same | One batch call per run | Many small calls |
| `Flask-WTF`, `WTForms` | 1.2.2, 3.2.1 | Form protection required by MLflow logins | Reverse proxy with a password |
| `tempfile`, `hashlib`, `json`, `argparse`, `datetime` | stdlib | Verified download, hashes, command | — |
| `pydantic.computed_field` | Already pinned | Percentage computed, never supplied | — |

MLflow is only in its own image. The API image does not import it.

## 6. Concepts

**MLflow tracking.** A notebook for experiments: one page per run, with settings, scores and
files. Example: "show runs on dataset `cv22-fr` with a test WER below 20%" returns our run.

**Registry alias.** A movable label on a model version, like `candidate` or `champion`. Code can
ask for "the champion" without knowing its number.

**Artifact integrity.** Making sure the stored file is the tested file. A hash is a fingerprint:
one changed byte gives another one.

**Experiment lineage.** The chain data → settings → code → model → scores. If a recording must be
withdrawn, the chain finds the models trained on it.

**Why this fits a 2-person, 8-week build.** One container and one command. Weights & Biases would
send data outside; a home-made registry would need months.

## 7. Data, privacy and security

* **Sent to MLflow:** counts, scores, hashes, settings and weights. No audio, text or sample name.
* **Secrets:** login and signing key are in git-ignored files, passed as Docker secrets. Evidence
  files contain neither.
* **Access:** anonymous and wrong-password requests get 401, an unknown host name gets 403.
* **The web application cannot write** registry links; only the database owner can. Tested.
* **Model lab shows** no server address and no artifact location. Asserted in the browser.
* **Weights are sensitive** if trained on customer calls: the MLflow volume must then be protected
  and erased like the recordings.
* **Norton inspects HTTPS on this computer**, so the MLflow image refused PyPI's certificate. The
  check was not disabled: the two packages were fetched with the test image, which already
  trusts that root (STEP_29), and installed offline with hashes.

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/mlops/test_tracking.py` (MLflow image, real local store) | 0 | **5** | 0 | 0 | `mlflow-tests.txt` |
| `pytest tests -rfEs` (full, Linux) | 1 | **661** | 21 (+10 errors) | 15 | `backend-tests.txt`. **Identical failing set to STEP_34** |
| `ruff check` / `ruff format --check` | 0 / 0 | — | — | — | `ruff*.txt` |
| `mypy src services ml` | 0 | — | — | — | `mypy.txt` |
| `npx vitest run` | 0 | **79** | 0 | 0 | `frontend-tests.txt` |
| Lint, `api:check`, builds, types (TypeScript 6.0.3) | 0 | — | — | — | `frontend-*.txt` |
| `node tests/frontend/experiments.mjs` | 0 | **4 views** | 0 | — | `browser-results.json`; **0 axe violations** |
| Query after a server restart, access checks | 0 | — | — | — | `mlflow-checks.txt` |

**Done gate:**

- [x] **Runs queryable.** Found by dataset and score, with 7 loss points, after a restart.
- [x] **Candidate points to validated artifact.** 967 MB downloaded twice, same hash as evaluated.
- [x] **No exposed public MLflow without auth.** Port bound to 127.0.0.1; 6 routes tried without a
  login: all 401.

**Problems found and fixed:**

* The official image cannot start with logins: a package is missing.
* MLflow used 1 GB of memory at start because of background jobs not used here. Disabled: 392 MB.
* At 1024 px the run name was broken letter by letter in the table. Seen in the screenshot, fixed.

## 9. Analytics

| Metric | Baseline | Actual | Formula / conditions |
|---|---|---|---|
| **Logged run count** | 0 | **1** | Finished runs in the experiment |
| **Artifact provenance %** | Not recorded | **100%** (5 of 5) | Recorded ÷ required facts (dataset, settings, source, commit, weights) × runs |
| **Evaluation completeness** | — | **3 of 5 planned slices (60%)** | French test, French and English replay measured; Darija and Arabic missing. Both models scored on each measured slice |
| Logged measurements | 0 | 32 | Scores, losses, time, memory |
| Register time | — | 66 s | One run, 967 MB, upload + two reads |

## 10. Questions and answers

1. **Why log code SHA and data hash?** To reproduce a score, you need the exact code and the
   exact data. Without both, a number cannot be checked.
2. **Is registering a model the same as deploying?** No. Registered means stored and identified.
   Here, the real candidate is registered **and** marked "do not promote".
3. **What is a champion model?** The approved model in use, which challengers must beat. There is
   none yet in this registry.
4. **What did the execution prove?** The registered file is the evaluated file, and the record
   survives a restart.
5. **What failed or remains uncertain?** Nothing is measured with several users or many runs.
6. **Why does the platform copy facts from MLflow?** So that Model lab works when MLflow is off,
   and browsers never need access to it.
7. **What if someone replaces the file in the store?** The next check fails: a test changes the
   file and the hash no longer matches.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| SQLite in a private volume | The platform's PostgreSQL | One local writer; keeps platform data separate. The image has no PostgreSQL driver |
| Files in the volume | MinIO | No extra credentials; MinIO is simple to add later |
| Verified copy in the platform | Live calls to MLflow | Availability and a smaller attack surface |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| No backup of the volume | Medium | STEP_40 (Platform) |
| One shared account | Medium | One account per person before team use (Platform) |
| MLflow logins are marked experimental by MLflow | Medium | Loopback only; HTTPS proxy before any exposure |

**Next step: STEP_36 — Approval, canary and rollback.**

### Evidence checklist

- [x] Changes executed and grounded in `git diff`.
- [x] Code and every new import explained.
- [x] Tests, numbers and failures logged.
- [x] At least 5 answered questions (7).
- [x] No secrets, PII or unlicensed audio committed.
- [x] Handoff names the next dependency.

## 12. Next-step commands

```sh
docker compose -f infrastructure/compose/mlflow.local.yml up -d
python -m ml.registry.tracking --help
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/models`: `TrainingRuns.tsx`, `learning.css` |
| Contract: experiment table | Run, dataset, code, baseline WER, candidate WER, registry |
| Contract: real metric comparison | 15.6% and 15.6%, equal to the recorded evaluation (asserted) |
| Contract: registry cards | Version, role "registered, not deployed", hash, size, verification date |
| Contract: no mock progress | No progress bar; "Not registered" when there is no entry (tested) |
| Original Gradio vs upgraded | Gradio had no model view |
| Palette | Same neutral and green tokens as STEP_34. No blue or pink |
| Responsive, accessibility | 1440 / 1024 / 390 px without overflow; 3 axe scans, 0 violations |
| Screenshots | [1440](evidence/step35-20261217/experiments-1440.png), [1024](evidence/step35-20261217/experiments-1024.png), [390](evidence/step35-20261217/experiments-390.png) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Screenshots:** linked in §13.
- **Matching:** white rounded cards, quiet headers, small muted labels.
- **Intentional differences:** no ranking or "best" badge: equal scores have no winner.
- **Accessibility:** rows become labelled cards on mobile; no screen-reader user study.
- **Remaining gaps:** no sorting or filter; not useful with one run.
