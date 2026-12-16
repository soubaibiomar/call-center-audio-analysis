# STEP_32 — Implement active-learning sample prioritization

**DONE — PASS WITH LIMITATIONS.** All three gates pass, in real PostgreSQL, over HTTP and in
Chrome:

* the queue populates deterministically on fixtures;
* restricted samples are excluded;
* metrics are compared with a random baseline.

Limitations:

* **WER gain per labelled hour is Not measured.** No model is fine-tuned in this step. The
  benchmark uses a proxy instead (true ASR errors a reviewer would correct per reviewer
  hour), on a synthetic pool with known errors.
* **ASR disagreement is implemented but unavailable in production.** Only one ASR
  hypothesis is stored per call, so the signal is `None`; the API and the UI say so, and its
  weight is redistributed.
* **Reviewer time is an assumption** (4 review minutes per audio minute). Human review time
  is Not measured.

| Field | Value |
|---|---|
| Step / owner | STEP_32, lead ML (signals, selection, benchmark), with Platform (permissions, API, UI). Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-14 to 2026-12-16 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `04fe8cf` (STEP_31) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11 + Node 24 + Chrome for the frontend; Python 3.11 venv for unit tests, ruff, mypy and the benchmark. Integration tests, OpenAPI export and preview in the Linux runner `project28-test-runner:py311`, because Smart App Control blocks unsigned Python DLLs on this host. PostgreSQL `pgvector/pgvector:0.8.0-pg17`, isolated database `project28_step32_test_20261214_105709` at revision `0009_training_permissions` |

No training, push, public deployment or model download took place. Migration `0009` was
applied only to the isolated test database. The benchmark is CPU-only (pure Python, 124 s
for both scenarios with 200 random runs each); no GPU was used.

**Environment incidents during the step:**

* Drive C: fell to about 0.2 GB free during the full backend run. A reboot later shrank the
  page file and left about 13 GB free. No files were deleted to free space.
* After the reboot, Smart App Control also blocked the `_xxhash` DLL, so pytest no longer
  starts in the Windows venv. Tests now run only in the Linux runner.
* Docker Desktop failed to start from the coding agent's app (a stale
  `docker-secrets-engine` socket). Started from the user's terminal, it came up normally;
  nothing was reset.

## 1. Goal and plain-English explanation

**Goal.** Reviewers have limited hours. Decide which calls they should correct next, so
each hour teaches the speech recogniser as much as possible, without reviewing copies of
the same conversation, without concentrating on one agent or language, and never touching a
call that may not be used for training.

**Problem solved.** Before this step there was no way to choose calls for annotation:
* reviewers opened calls from the Calls list, newest first;
* there was no notion of training permission separate from the per-review consent flag;
* evaluation-partition and legal-hold calls could be opened for review like any other.

**What was done:**

1. `ml/active_learning/selection.py`, a pure, deterministic selector:
   * four signals: uncertainty (least confidence or entropy), ASR disagreement, language
     coverage and novelty;
   * exact-duplicate collapsing and a near-duplicate guard;
   * per-agent and per-language caps;
   * a reviewer-hour budget;
   * a plain-language reason and chips for every ranked call;
   * a seeded random baseline.
2. An append-only `training_permissions` table (migration `0009`, RLS), recorded by admins.
   The latest row wins, so a revocation takes effect at once. Restricted calls (no
   permission, revoked, legal hold, evaluation partition, expired) are removed **before
   scoring** and only counted.
3. API: `POST /api/v1/active-learning/permissions` and
   `GET /api/v1/active-learning/queue?budget_hours=&limit=`, for supervisors and admins.
4. UI: `/workspace/#/models/active-learning` ("Annotation priorities"), linked from Model
   lab. It has a budget form, summary cards, a ranked table with signal chips, an
   "Uncertain" label and reasons, and links to the existing review page, whose playback is
   local and checksum-verified.
5. `ml/active_learning/simulation.py` and `scripts/benchmark_active_learning.py`: a
   400-call synthetic pool with known errors. The proposed ranking is compared with random
   sampling (200 runs), with top-uncertainty-only and with an ablation without the
   language signal. There are two scenarios: confidence informative and uninformative.
6. `docs/benchmarks/ACTIVE_LEARNING.md`: the method, the results and their limits.

**Not done:**
* no fine-tuning, so no measured WER gain;
* no second ASR hypothesis is produced (the disagreement signal waits for one);
* no human timing of reviews;
* the queue is computed on request and not stored.

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_32 | STEP_32 | Compatible? |
|---|---|---|---|---|
| Choosing calls to annotate | None (Gradio processes one upload) | Manual: Calls list, newest first | Ranked queue: uncertainty, disagreement, coverage, novelty; duplicate guard; caps; budget; reasons | Additive; the review workflow (STEP_24) is unchanged |
| Training permission | None | Per-review `consent_to_train` flag at approval time | Call-level append-only `training_permissions` (grant / revoke, evidence, checksum, optional conversation key); queue requires a current grant | Additive. Existing reviews keep their own consent flag |
| Restricted data | — | Evaluation partition enforced at dataset export (STEP_24); legal hold on calls | Both also exclude calls from the queue before scoring; counts reported | Stricter, read-only use of existing tables |
| Persistence | — | Schema `0008` | `0009_training_permissions` (FK to calls with cascade, digest check, index, RLS FORCE + tenant policy, `SELECT, INSERT` grants, append-only trigger, guarded downgrade); `SCHEMA_REVISION` bumped | Additive |
| API | Gradio | 58 paths | 60 paths. New schemas `PermissionRequest`, `PermissionView`, `PriorityItem`, `QueueSettingsView`, `ActiveLearningQueue` | OpenAPI diff is additive: 705 lines added, 0 removed, no existing key changed (JSON walk) |
| UI | Gradio tabs | Model lab lists model versions | Model lab links to Annotation priorities | Additive |

The first OpenAPI export showed one change to an existing key. The new `QueueItem` schema
collided by name with STEP_31's `QueueItem`, so FastAPI renamed the old one. The new
schema was renamed `PriorityItem` and the export re-run: the diff became purely additive.

**Git:** `evidence/step32-20261214/git-*.txt`. 16 tracked files modified (+1,307 / −11
lines, mostly generated API files), plus the new modules, tests, migration, script and
docs (2,623 new lines of code and tests).

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `ml/active_learning/__init__.py` | created | Package docstring | — |
| `ml/active_learning/selection.py` | created | `Signal`, `Restriction`, `Method`, `DEFAULT_WEIGHTS`, `SegmentSignal`, `Candidate`, `LabelledContext`, `SelectionConfig` (validated weights, `digest()`), `Ranked`, `Selection`; `uncertainty`, `binary_entropy`, `low_confidence_share`, `disagreement`, `language_gain`, `features`, `cosine`, `max_similarity`, `review_minutes`, `select`, `random_selection` | `tests/active_learning/test_selection.py` (12) |
| `ml/active_learning/simulation.py` | created | `synthetic_pool`, `Truth`, `starting_context`, `evaluate`, `compare` | `test_simulation_beats_random_when_confidence_is_informative`; benchmark |
| `scripts/benchmark_active_learning.py` | created | CLI writing the JSON benchmark | Executed |
| `migrations/versions/0009_training_permissions.py` | created | Table, checks, FKs, index, RLS, grants, append-only trigger, guarded downgrade | Applied; integration test hits the trigger |
| `services/api/db/models.py`, `admin.py`, `settings.py` | modified | `TrainingPermission`; runtime grants; `SCHEMA_REVISION` | Persistence and API suites |
| `services/api/review_queue/contracts.py` | created | `PermissionRequest`, `PermissionView`, `PriorityItem`, `QueueSettingsView`, `ActiveLearningQueue` | API tests, generated validators |
| `services/api/review_queue/service.py` | created | `record_permission`, `_latest_permissions`, `_labelled_context`, `queue`, `CAVEATS` | `tests/active_learning/test_queue.py` (2) |
| `services/api/review_queue/router.py` | created | `review_queue_router(engine)`: 2 routes | Same |
| `services/api/app.py` | modified | Mounts the router behind `principal` | API suite (60 paths) |
| `tests/active_learning/*` | created | Unit, simulation and PostgreSQL integration tests; `conftest.py` reuses the API fixtures | Executed |
| `tests/api/test_api.py` | modified | Path count 58 → 60 | Executed |
| `docs/api/openapi.json`, `apps/web/scripts/generate-api.mjs`, `apps/web/src/lib/api/*` | modified | Contracts, generated types and validators; `client.ts` allowlists `active-learning/queue` (GET) and `active-learning/permissions` (POST) | `api:check`, typecheck |
| `apps/web/src/features/learning/learning.ts` | created | Labels, `queuePath` (budget 0.5–40 h), `hours`, `duration`, `excludedTotal`, `signalValue` | `learning.test.tsx` |
| `apps/web/src/features/learning/ActiveLearningPage.tsx`, `learning.css` | created | Page and styles | `learning.test.tsx` (4), browser |
| `apps/web/src/app/App.tsx`, `features/models/ModelsPage.tsx`, `apps/web/package.json` | modified | Lazy route, title, post-login deep-link allowlist; Model lab link; lint scope | Browser, lint |
| `scripts/preview_workspace.py` | modified | Preview step 32 (port 8802): 12 synthetic calls with permissions, restrictions and one duplicate recording | Browser |
| `tests/frontend/active_learning.mjs` | created | 6 scenarios, 5 screenshots, 5 axe scans | Executed |
| `docs/benchmarks/ACTIVE_LEARNING.md` | created | Method, benchmark, analytics | — |
| Report, `PROGRESS.md`, `CURRENT_LIMITATIONS.md`, `evidence/step32-20261214/` | created / updated | Records | — |

## 4. Code explanation

### 4.1 Uncertainty (`selection.py`)

```python
total = sum(s.seconds for s in segments)
if method == "entropy":
    value = sum(binary_entropy(s.confidence) * s.seconds for s in segments)
else:
    value = sum((1.0 - s.confidence) * s.seconds for s in segments)
return value / total
```

* Each ASR segment contributes in proportion to its duration. A 2-second low-confidence
  word does not outweigh a 2-minute confident stretch.
* `least_confidence` (the default) is monotone: confidence 0.2 is more uncertain than 0.5.
* `entropy` peaks at 0.5. A segment the model is *confidently wrong* about (0.05) scores
  low, which is why it is not the default for ASR confidence.
* `Candidate` refuses a call with no positive-length segment, so `total` is never 0.

### 4.2 Duplicates (`_duplicate_groups`)

Union-find over `group_keys`: a call's recording checksum digest and its optional
conversation digest. Two calls sharing any key fall into one group, and transitively so
(A shares audio with B, B shares a conversation with C, so A, B and C form one group).
`select` keeps one representative per group (the most uncertain, then the most
disagreeing, then the seeded order) and counts the rest in `duplicates_skipped`.

### 4.3 Greedy selection (`select`)

For each round:

1. **Score every remaining call.**
   * Uncertainty and disagreement are fixed per call.
   * Language coverage uses the labelled minutes **plus** minutes already queued in this
     round.
   * Novelty uses the most similar labelled or queued transcript. It is kept up to date
     incrementally: after each pick, only the similarity to the new pick is computed.
   * A missing signal (`None`) has its weight redistributed over the others.
2. **Sort** by (score, seeded SHA-256 of `seed:sample_id`), descending.
3. **Apply the caps.** Agent and language limits are `max(1, floor(share × (n + 1)))`.
   Floor, not ceil, so a share never exceeds its cap once the queue has a few items.
4. **Skip** near-duplicates (cosine ≥ 0.75) and calls that no longer fit the budget; these
   are counted.
5. **Fallback.** When no call passes the caps, take the best one anyway and set
   `caps_relaxed`.
6. **Record** the score, signals, reasons, chips and the `uncertain` flag at the moment of
   the pick.

A later call can therefore show a higher priority than one above it. The UI explains this
above the table.

Cost: O(k · n) similarity updates for k picks over n candidates, each on sparse hashed
vectors of a few hundred entries. The API caps n at 2,000 calls and k at 100.

### 4.4 Permissions and restrictions (`service.py`)

* `record_permission`:
  * admin only (403 otherwise);
  * the call must exist and be unexpired (404);
  * the evidence text goes through the existing prompt-injection detector (422) and PII
    redactor before storage;
  * the conversation key is stored only as `sha256("conversation:" + key)`;
  * the response says `revoked` when a refusal follows an earlier grant.
* `queue` (supervisors and admins only), in order:
  1. Load up to 2,000 unexpired calls, newest first.
  2. Drop calls already labelled: an approved, consented, train-partition review exists.
  3. Read the latest permission per call.
  4. Derive the restrictions: no permission, revoked, legal hold, and evaluation partition
     (the recording or conversation digest is bound to `evaluation` in
     `emotion_partition_keys`).
  5. Build `Candidate` objects from the stored segments. Calls with no timed segment are
     skipped, since there is nothing to score.
  6. Run `select`.

  The agent id is hashed before it reaches the selector.

### 4.5 Migration `0009`

`training_permissions` has:
* a composite FK `(tenant_id, call_id)` to `calls` with `ON DELETE CASCADE`, so retention
  deletion still works;
* a check on the digest formats;
* RLS `FORCE` with the tenant policy;
* `SELECT, INSERT` grants only;
* a trigger refusing `UPDATE` and `DELETE` when `pg_trigger_depth() = 0`, which still lets
  the cascade through.

The downgrade refuses to run while the table has rows.

### 4.6 UI (`ActiveLearningPage.tsx`)

* Budget form, validated 0.5–40 h before any request.
* Four summary cards (`<dl>`): queue size, estimated review time with its assumption,
  restricted counts by reason, duplicates skipped.
* Caveat note.
* Ranked table:
  * columns: rank; call link with date; language; audio and review time; priority with
    every signal value written out (`Not available` for disagreement); chips; reasons;
  * "Uncertain" is the only amber chip;
  * below 760 px each row becomes a labelled card.
* Collapsible "How priorities are computed" section: weights, method, caps, thresholds,
  labelled minutes and the config digest.
* Agents see "Supervisors only" and no request is made.

## 5. Imports and dependencies

No new third-party dependency was added.

| Import | Origin | Use | Why / alternative |
|---|---|---|---|
| `hashlib` (`blake2b`, `sha256`) | stdlib | Feature hashing for novelty; seeded tie-break; owner, conversation and audio digests | Deterministic across processes, unlike `hash()`, which is salted per process. A learned embedding model would add a download and a GPU dependency |
| `math` | stdlib | `log2` for entropy, `floor` for caps, `sqrt` for cosine | — |
| `collections.defaultdict`, `Counter` | stdlib | Union-find groups, per-owner and per-language counts | — |
| `random` | stdlib | Seeded synthetic pool and seeded random baseline | Seeds recorded; never used in production ranking |
| `statistics` | stdlib | Mean and percentiles of the random runs | numpy would be equivalent; not needed |
| `dataclasses.dataclass` | stdlib | `Truth` in the simulation | Lightweight; not exposed over the API |
| `pydantic.BaseModel`, `ConfigDict`, `Field`, `model_validator`, `StringConstraints` | third-party (already pinned) | Frozen, `extra="forbid"` selector types; validated config; API contracts | Same as the other services |
| `src.datasets.asr_benchmark.edit_distance`, `normalize` | local (STEP_19) | Disagreement = word edit distance between hypotheses | The exact WER normalisation used by the ASR benchmark |
| `src.security.injection_detector.detect_injection`, `pii_redactor.redact_pii` | local (upstream) | Permission evidence text | Same guards as review comments |
| `fastapi`, `sqlalchemy` (`select`, `func`, `Session`) | third-party (already pinned) | Router and queries | — |
| `sqlalchemy as sa`, `alembic.op` | third-party (already pinned) | Migration | — |

The four prompt concepts are not libraries. They are explained in §6, and the code
implementing them is: `uncertainty` / `binary_entropy` (entropy/uncertainty); `features`,
`cosine`, the near-duplicate guard and the caps (diversity sampling); the evaluation-partition
exclusion and the non-English share report (dataset shift and sampling bias).

## 6. Concepts

**Entropy and uncertainty.** A recogniser gives each word or segment a confidence p.
* *Least confidence* is 1 − p: how far from sure it is.
* *Binary entropy* is −p·log₂p − (1−p)·log₂(1−p): it is 1 bit at p = 0.5 and 0 at p = 0 or 1.

Example: three segments of 10 s each with confidences 0.9, 0.4 and 0.1.
* Least confidence = (0.1 + 0.6 + 0.9)/3 = 0.53.
* Entropy = (0.47 + 0.97 + 0.47)/3 = 0.64.

The 0.1 segment is almost certainly wrong, but entropy calls it "not uncertain". The
default is therefore least confidence: for review we want *likely errors*, not only coin
flips.

**Diversity sampling.** If you pick only the most uncertain calls, you may pick ten calls
about the same noisy line or the same product, and reviewers correct the same mistakes ten
times. Diversity sampling makes each new pick unlike what is already labelled or queued.
* Here: novelty = 1 − the highest cosine similarity of word and word-pair counts.
* Calls at 0.75 or more are skipped as near-identical.
* Exact copies (same recording or conversation) are merged before ranking.
* Caps stop one agent (34%) or one language (50%) from filling the queue.

**Dataset shift.** A model is trained on one distribution and used on another. Active
learning *creates* shift on purpose: it picks hard calls. In the benchmark the queue is
91–96% non-English, while the pool is 30% non-English. That is fine for finding errors, but
evaluating a model on the queue would mislead. That is why the evaluation partition is
excluded from the queue and evaluation keeps the production mix.

**Sampling bias.** Any selection rule over-represents what it prefers.
* Uncertainty prefers difficult audio, which may come from certain lines, regions or
  accents.
* Mitigations here:
  * no caller, department, speaker, accent, emotion or demographic field exists in the
    selector's input;
  * the agent id enters only as a hashed key for the cap;
  * language is used openly, for coverage, and its share is reported.
* Language can still correlate with region or origin. That residual risk is in §11.

**Why this fits an 8-week, 2-person build.** It is deterministic, pure Python, has no model
download, runs on CPU in milliseconds per request, and every number is explainable in one
sentence. The alternatives (BADGE, core-set on neural embeddings, Bayesian disagreement)
need gradients or embeddings that this project does not train yet.

## 7. Data, privacy and security

* **Training permission is separate from processing.** A call may be analysed without being
  usable for training. Only an admin records permission, with evidence (3–300 characters,
  injection-checked, PII-redacted) and the recording checksum. Rows are append-only;
  revocation is a new row and applies to the next queue request.
* **Restricted calls never leave the server as items.** Only counts per reason are returned.
  The integration and browser tests assert that no restricted call id appears.
* **Evaluation leakage.** Calls whose recording or conversation is bound to the evaluation
  partition are excluded. This reuses the STEP_24 group-key digests, so a copy of an
  evaluation conversation cannot enter training through the queue.
* **Tenant isolation.** RLS `FORCE` on the new table. The service also filters by tenant.
  The runtime role has `SELECT, INSERT` only.
* **What the queue exposes.** Ranks, call ids, dates, language, durations, scores, signals
  and reasons. No transcript text, caller data, agent identity or tenant id is returned
  (asserted in the browser test).
* **Playback.** The queue links to `/reviews/:id`, where audio plays only from the
  reviewer's local file after a checksum match (STEP_24); the server never streams audio.
* **Roles.** Queue: supervisor and admin. Permissions: admin. Agents get 403, and the page
  shows "Supervisors only" without making a request.
* **Training.** None happened. The queue chooses calls for human review; labels still come
  only from approved reviews (STEP_24).

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/active_learning tests/api/test_api.py` (Linux, PostgreSQL 0009, 48 s; rerun on the final code) | 0 | **51** | 0 | 0 | `active-learning-api-tests.txt`. 12 selection and simulation tests, 2 PostgreSQL integration tests, API suite (60 paths) |
| `pytest tests -rfEs` (full, Linux, 984 s) | 1 | **617** | 21 (+10 errors) | 12 | `backend-tests.txt`. **Identical failing set to STEP_31** (compared with `diff`): workers 15 (no Redis/MinIO in the runner), emotion evaluation 4 (scikit-learn absent), runtime provisioning 1, dataset CLI git-ignore 1, repository fingerprint 10 errors (no `git` in the image). +14 passes = the new active-learning tests; no regression. Run before the last edit, which only changed a benchmark output field (`config_digest` → `config`); the affected tests were rerun |
| `ruff check` / `ruff format --check` (`src services ml tests scripts migrations`, 282 files) | 0 / 0 | — | — | — | `ruff.txt`, `ruff-format.txt` |
| `mypy src services ml` (strict, 129 files) | 0 | — | — | — | `mypy.txt` |
| `npm run lint` / `typecheck` / `api:check` | 0 / 0 / 0 | — | — | — | `frontend-lint.txt`, `frontend-typecheck.txt`, `frontend-api-check.txt` |
| `npm run test` (Vitest) | 0 | **71** (12 files) | 0 | 0 | `frontend-tests.txt` (+4 for the learning page) |
| `npm run build` | 0 | — | — | — | `ActiveLearningPage` 8.29 kB JS / 2.92 kB gzip + 2.93 kB CSS, lazy-loaded |
| `python -m scripts.benchmark_active_learning` (CPU, 124 s) | 0 | — | — | — | `active-learning-benchmark.json` |
| `node tests/frontend/active_learning.mjs` | 0 | **6 scenarios** | 0 | — | `browser-results.json`, 5 screenshots, 5 axe WCAG A/AA scans, **0 violations**, no page errors |

**Done gate:**

- [x] **Queue populates deterministically on fixtures:**
  * unit test: identical output for the pool in reversed order; the seeded tie-break is
    independent of input order;
  * integration test: the same queue for supervisor and admin;
  * browser: a second API call returns a deep-equal queue, and the UI order equals the
    API order.
- [x] **Restricted samples excluded:**
  * unit test over four reasons (`retention_expired` is counted as 0, because expired calls
    are never loaded);
  * integration test: no permission, revoked, legal hold and evaluation partition are
    excluded; revoking another call raises `permission_revoked` to 2 and removes it;
    lifting the hold re-includes the call;
  * browser: the four restricted preview calls never appear; a revocation removes the
    top call from the next queue.
- [x] **Metrics compared with a random baseline:**
  * `compare()` with 200 seeded random runs per scenario (§9);
  * a unit test (160-call pool, 20 random runs) asserts the proposed ranking beats the
    random 97.5th percentile and has no more duplicates than top-uncertainty-only.

**Problems found and fixed:**

* **OpenAPI.** A schema-name collision (`QueueItem`) renamed STEP_31's schema; the new
  schema became `PriorityItem`.
* **Secret scan.** detect-secrets flagged the 16-character `config_digest` in the benchmark
  JSON. It was a false positive. The benchmark now records the full configuration instead,
  so no allowlist entry was needed; the rerun gave identical metrics.
* **Simulation realism**, revised before any result was recorded:
  * durations too short (the budget covered the whole pool);
  * a queue 100% non-English (language cap added);
  * duplicates that did not reuse the same ASR output;
  * an "uninformative" scenario that was still informative through disagreement (the
    second hypothesis is now derived from the first);
  * ceil-based caps that exceeded their share (now floor).
* **Misleading reason.** "Under-covered language: fr (4 labelled min)" also counted calls
  queued in the same round. It now reads "min labelled or queued".
* **Preview fixture.** Templated transcripts were flagged as near-duplicates (4 of 7), so
  the transcripts were made varied.
* **Accessibility and layout:**
  * axe `definition-list` (`<p>` inside `<dl>`), fixed by making the hints `<dd>`;
  * the two-element `role=note` locator;
  * a race while the table re-fetched.
* **Browser test assumption.** A smaller budget does **not** give a prefix of the larger
  queue, because greedy selection back-fills with shorter calls. The test now checks the
  same top call and that calls were skipped for budget.
* **Clarity.** The page did not explain why rank 3 can show a higher priority than rank 2,
  and "caps relaxed" was hidden in a collapsed section. Both are now stated above the table.

## 9. Analytics

Conditions: 400 synthetic calls (seed 32); 8 reviewer hours; 4 review minutes per audio
minute (assumption); random = 200 seeded runs over permitted calls, mean and [2.5, 97.5]
percentile. Windows 11, CPU only, Python 3.11. Details and full tables:
`docs/benchmarks/ACTIVE_LEARNING.md` §4.

| Metric | Baseline | Actual (proposed) | Sample / formula / interpretation |
|---|---|---|---|
| **WER gain per labelled hour** | — | **Not measured** | Needs fine-tuning on queued labels and re-evaluation on the evaluation partition. No training runs in this step |
| Proxy: errors exposed per reviewer hour, **informative** confidence | Random 162.6 [122.1, 204.2]; top-uncertainty 333.4 | **355.4** (2.2× random) | Σ true word errors in selected calls, once per conversation ÷ estimated reviewer hours. Favourable case: confidence tracks errors |
| Same, **uninformative** confidence | Random 168.1 [112.9, 220.8]; top-uncertainty 126.8 | **252.9**; without the language signal 192.7 (inside the random range) | Uncertainty alone is *worse than random* here. The remaining gain comes from choosing under-covered languages, which the generator makes harder (base WER fr 0.22, ar 0.35 vs en 0.12): an assumption, not a finding |
| **Duplicate fraction** | Random 0.012 [0, 0.074] / 0.008; top-uncertainty 0.083 / 0.000 | **0.000** in both scenarios (25 and 21 exact copies collapsed before ranking) | Selected calls whose conversation is already in the selection ÷ selected calls |
| **Reviewer time** | Same assumption for every method | 7.99 h / 7.94 h of 8 h used (25 / 22 calls) | Σ audio minutes × 4 ÷ 60. **Human review time: Not measured** |
| Concentration | Random largest agent share 0.33 [0.19, 0.50] | 0.28 / 0.32 (cap 0.34); top-uncertainty 0.375 / 0.39 | Max share of one agent in the selection |
| Sampling bias (language) | Pool 30% non-English; random 0.30 / 0.27 | 0.96 / 0.91 non-English | Intended for coverage, but a strong shift: evaluation must stay on the separate partition |
| Preview queue (synthetic tenant) | — | 7 calls, 104 estimated min; 7 restricted excluded; 1 duplicate skipped; caps relaxed (only 2 agents) | `browser-results.json` |

Uncertainty: one pool seed. The random range comes from 200 runs, but the proposed
selection is deterministic for that pool, so there is no interval for it. Results on real
calls are Not measured.

## 10. Questions and answers

1. **Why active learning?**
   Labelling the most informative data can reduce labelling cost. Here it means more real
   ASR errors corrected per reviewer hour: 2.2× random in the favourable scenario. That is
   a statement about what reviewers see, not about the trained model.
2. **Is low confidence always wrong?**
   No. Low confidence prioritises review; it never becomes ground truth. In the
   uninformative scenario, ranking by confidence alone was worse than random (126.8 vs
   168.1 errors per hour). The UI caveat says that low confidence "is not a label and not a
   verdict on the call".
3. **Why include diversity?**
   Without it the queue may over-focus on one accent, line or complaint type. Top
   uncertainty alone spent 8.3% of picks on copies of the same conversation and let one
   agent reach 37.5% of the queue. The proposed queue had no duplicates and kept every
   agent at or below 34%.
4. **What did the execution prove?**
   * On real PostgreSQL, the queue is the same for every operator.
   * Restricted calls (no permission, revoked, legal hold, evaluation-bound) never appear.
   * A revocation removes a call on the next request.
   * Duplicates are collapsed.
   * On a synthetic pool with known errors, the ranking beats random sampling when
     confidence is informative.
5. **What failed or remains uncertain (trade-off)?**
   * The uninformative scenario shows the method's gain depends on confidence being
     informative, or on the language prior holding. Neither was measured on real calls.
   * Disagreement cannot run until a second hypothesis is stored.
   * The 4 min/min review cost is a guess.
   * The language signal deliberately skews the queue towards non-English calls. That is
     the trade-off between coverage and representativeness.
6. **Why least confidence and not entropy?**
   Entropy treats a confidently-low segment (p = 0.05) as certain, but for ASR that is
   usually an error worth correcting. Entropy is kept as an option (`method="entropy"`) and
   tested.
7. **Why hashed word features and not a sentence-embedding model?**
   * No download, no GPU, and identical results on every machine.
   * The goal is to avoid reviewing near-copies, which surface overlap catches.
   * Semantic novelty would need an embedding model, which is a later option.
8. **Why can a lower-ranked call show a higher priority?**
   Selection is greedy and re-scores after each pick, and caps can skip the best call for
   a round. The score shown is the score at the moment of the pick. The page explains this.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Greedy re-scoring with caps | Score once and sort | Coverage and novelty depend on what is already queued; caps need sequential choice |
| Least confidence by default | Entropy, margin | Targets likely errors (§10 Q6) |
| Exclude before scoring | Score everything, then filter | Restricted data never influences anyone's rank or novelty |
| Call-level append-only permission | Reuse the per-review consent flag | Permission must exist *before* review and must be revocable |
| Synthetic benchmark with known errors | Wait for real labelled data | Real errors are unknown until reviewed; the synthetic pool bounds the method in favourable and unfavourable cases |
| Queue computed on request | Stored queue table | Always reflects the latest permissions; at most 2,000 calls, fast enough |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| Proxy mistaken for WER gain | High | "Not measured" in this report, ACTIVE_LEARNING.md and CURRENT_LIMITATIONS (ML) |
| Language as a proxy for region or origin | Medium | 50% per-language cap; share reported; review with the privacy owner before production (ML + Platform) |
| Confidence uninformative on real calls | Medium | Measure the correlation between confidence and corrected errors once reviews accumulate (ML) |
| Pool limited to 2,000 newest calls | Low | Raise the limit or page if tenants exceed it (Platform) |
| Calls with no stored segments are silently skipped | Low | Count them in a later version (Platform) |
| `retention_expired` is always 0, because expired calls are not loaded | Low | Documented; the restriction exists for the pure selector (ML) |
| Disk space on the development host | Medium (environment) | Check free space before long runs (user) |

**Next step: STEP_33 — Version permission-checked audio datasets with DVC**
(`prompts/STEP_33_version_permission_checked_audio_datasets_with_dvc_PROMPT.md`). It starts
automatically after this commit, at the user's request. `training_permissions` is its input:
only calls with a current grant should enter a versioned training dataset.

### Evidence checklist

- [x] Changes executed and documented, grounded in `git diff`.
- [x] Code and every new import explained.
- [x] Actual tests, numbers and failures logged (§8, §9).
- [x] At least 5 answered Q&As (8).
- [x] No secrets, PII or training audio committed. Synthetic fixtures only; detect-secrets
  run on staged files.
- [x] Handoff names the next step.

## 12. Preparation for the next step

* The queue is the entry point for the ASR train → evaluate → approve cycle:
  `GET /active-learning/queue` chooses permitted calls, reviewers correct them through
  STEP_24, and approved train-partition reviews feed the dataset export.
* To measure **WER gain per labelled hour**, fine-tune on queued labels and on a random
  sample of the same reviewer hours. Then compare WER on the evaluation partition.
* To enable **disagreement**, store a second hypothesis (another checkpoint or a beam
  alternative) per segment and pass it as `secondary_text`.

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/models/active-learning`: `ActiveLearningPage.tsx`, `learning.ts`, `learning.css`. Link from Model lab (`ModelsPage.tsx`) |
| Contract: "consistent table/chips" | One ranked table in the standard card; neutral pill chips per signal (Low ASR confidence, ASR disagreement, Language coverage, Novel content) |
| Contract: "uncertain samples labeled" | Amber **Uncertain** chip (≥ 25% of audio below 0.60, or uncertainty ≥ 0.35), plus a reason such as "Low ASR confidence: 100% of the audio below 0.60" |
| Contract: "privacy-scoped playback" | Each call links to its human review, where audio plays only from the reviewer's local copy after a checksum match. The table note says so; this page never streams audio. Restricted calls are counted, never listed |
| Original Gradio vs upgraded | Gradio had no annotation queue; this is new |
| Palette | `#F6F6F3` canvas, white cards, `#1D5B49` primary button and link, neutral chips `#F1F3EE` / `#34463C`, `#C8D1CA` input border, amber `#FFF4E0` / `#6F4513` only for Uncertain, caveats and "caps relaxed". No blue or pink |
| States | Loading, error with retry, "No calls to prioritise", "Supervisors only", invalid budget (disabled button with reason), caps-relaxed notice |
| Responsive | 1440 / 1024 / 390 px with no horizontal overflow (asserted); summary 4 → 2 → 1 columns; table rows become labelled cards below 760 px |
| Accessibility | 5 axe WCAG A/AA scans, **0 violations**. Table caption, `scope` headers, labelled input with `aria-describedby`, descriptive link names ("Review call … with local, checksum-verified playback"), `role="note"` caveats, `details/summary`, reduced motion |
| Screenshots | [queue 1440](evidence/step32-20261214/queue-1440.png), [queue 1024](evidence/step32-20261214/queue-1024.png), [queue 390](evidence/step32-20261214/queue-390.png), [after revocation](evidence/step32-20261214/queue-after-revocation.png), [agent 390](evidence/step32-20261214/queue-agent-390.png) |
| Automated checks | `active_learning.mjs`: 6 scenarios passed; Vitest 71 passed |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:**
  * same workspace shell, with Model lab active;
  * rounded white cards on a neutral canvas;
  * large, quiet metric figures;
  * a forest-green primary action;
  * neutral table header band and pill chips.
- **Intentional differences:**
  * No chart: the queue is a ranked list, and a score chart would suggest precision the
    weights do not have.
  * Signal values are written out under each score instead of in a tooltip, so they are
    visible on touch and to screen readers.
  * Amber is reserved for Uncertain and caveats so that it reads as a warning.
- **Tokens:** `#F6F6F3`, `#FFFFFF`, `#1D5B49`, `#C8D1CA`, `#F1F3EE`, `#34463C`, `#56645D`,
  `#182820`, `#FFF4E0` / `#6F4513`.
- **Remaining gaps:**
  * the rows are long on mobile because every reason is shown;
  * no screen-reader user study.
