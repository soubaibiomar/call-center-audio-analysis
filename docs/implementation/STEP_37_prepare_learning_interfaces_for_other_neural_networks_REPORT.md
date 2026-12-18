# STEP_37 — Prepare learning interfaces for other neural networks

**DONE — PASS WITH LIMITATIONS.** The four model families (speech recognition, speaker
separation, emotion and QA scoring) now share one contract: where their verified labels come
from, how they are scored, which code trains them, and how many labels they need. The platform
computes each family's real learning status and shows it in Model lab. Only ASR has ever been
trained. No other family was trained, because none has a trainer or permitted labelled data;
this is shown as such.

Limitations:

* **No non-ASR experiment.** Emotion data expired on 2026-11-28, and speaker-turn boundaries
  were never verified by a person. Running an experiment anyway would have broken the data rules.
* **Two new evaluation functions are tested on small synthetic fixtures only**: speaker-time
  error and QA agreement. No real model output has been scored with them yet.
* **The label minimums are project policy**, chosen here. They are not derived from a study.

| Field | Value |
|---|---|
| Step / owner | STEP_37, lead ML. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-18 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `c98080d` (STEP_36) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Python 3.11 in Docker; PostgreSQL 17 at `0011_model_decisions` (no new migration); Chrome for the UI |

No training, download, push or deployment.

## 1. Goal and plain-English explanation

**Goal.** Make it impossible to confuse "people are giving feedback" with "the model learned".
Each model family needs its own data rules, metric and status.

**Problem solved.** Before this step, only ASR had a training path. Reviews also held speaker
roles and QA scores, and the emotion review held adjudicated labels. But nothing said whether
those labels were enough, which metric applied, or whether any of those models had learned.

**What was done.**

* `ml/families.py`: one `FamilyContract` per family and `assess()`, which turns facts into a
  status: trained, no trainer, collecting labels, or ready to train; validated or not.
* `ml/training/labels.py`: typed extraction of speaker turns, QA overrides and emotion labels.
  Uncertain labels are kept and marked unusable, never dropped.
* `ml/evaluation/diarization.py` and `ml/evaluation/qa_agreement.py`: evaluation functions for
  the two families that had none.
* `GET /api/v1/model-families`: counts verified labels per family and partition, completed
  training runs and the model in use, for the caller's tenant only.
* Model lab: a "Learning status by model family" table.
* `docs/mlops/MODEL_FAMILIES.md`: what really retrained.

**Not done.** No trainer for speaker separation, emotion or QA. No non-ASR experiment.

## 2. Upstream vs implementation

| Area | Upstream `fed4b61` | Before (`c98080d`) | Now | Compatibility |
|---|---|---|---|---|
| Family definitions | None | `model_versions.family` free text | `ml/families.py:CONTRACTS` | Existing rows unchanged |
| Speaker roles, QA overrides | Not stored | Stored in approved reviews (STEP_28) | Extracted as typed labels (`ml/training/labels.py`) | Read-only |
| Emotion labels | None | Adjudicated items (STEP_26) | Counted per partition and consent | Read-only |
| Diarization metric | None | None | `role_error_rate` | New |
| QA metric | None | Coaching agreement only | `agreement` (model vs reviewer) | New |
| ASR path | — | `train_asr`, `evaluate_asr` | Unchanged (asserted in tests) | Unchanged |
| UI | Gradio, no model view | Experiments, deployment | Family status table | Added below the deployment section |

## 3. Files

| File | Purpose |
|---|---|
| `ml/families.py` | `FamilyContract`, `CONTRACTS`, `LabelCounts`, `FamilyStatus`, `assess` |
| `ml/training/labels.py` | `TurnLabel`, `QALabel`, `EmotionLabelRecord`, `turns`, `qa_override`, `emotion`, `usable` |
| `ml/evaluation/diarization.py` | `role_error_rate(reference, hypothesis)` |
| `ml/evaluation/qa_agreement.py` | `Agreement`, `agreement(labels)` |
| `services/api/model_families/service.py`, `router.py`; `services/api/app.py` | Status endpoint |
| `apps/web/src/features/learning/ModelFamilies.tsx`, `learning.css`, `ModelsPage.tsx` | UI |
| `apps/web/src/lib/api/client.ts`, `scripts/generate-api.mjs`, generated files | Path allowlist and types |
| `scripts/preview_workspace.py` | Preview 37 (real run only, no synthetic candidate) |
| `tests/ml/test_families.py`, `families.test.tsx`, `tests/frontend/model_families.mjs` | Tests |
| `docs/mlops/MODEL_FAMILIES.md` | Guide |

## 4. Code explanation

### 4.1 Status from facts (`ml/families.py:assess`)

1. Fixed blockers of the family come first (for example "no trainer").
2. A blocker is added for each minimum that is not reached, with both numbers.
3. `trained` only if `completed_runs > 0`. These are rows that `record_run` wrote after a real
   run; planned or failed runs do not count.
4. Without a trainer, the status is `no_trainer` whatever the number of labels (tested with
   10,000 labels).
5. `validated` only if the evaluation minimum is reached.

### 4.2 Counting labels (`services/api/model_families/service.py`)

Only **approved** reviews count. For each review, the evaluation partition counts as evaluation
labels. In the training partition, a label counts for training only with training consent
(ASR also uses the existing `eligible()` rule: no uncertain segment, no personal data detected).
Everything else counts as "kept but not usable". Speaker roles count per segment, QA overrides
per review, and emotion labels per adjudicated item. All queries run inside the tenant's
row-level security.

### 4.3 Speaker-time error (`ml/evaluation/diarization.py`)

For every usable reference turn, it adds the time where a predicted turn with the same role
overlaps it. Error = 1 − correct time ÷ reference time. Example: 4 s agent and 4 s customer,
with the agent turn predicted as customer, gives 0.5.

### 4.4 Example output (preview database)

```text
asr          trained       not_validated  labels 0/0/0  runs 1  in use darija-small-current
diarization  no_trainer    not_validated  labels 0/0/0  runs 0
emotion      no_trainer    not_validated  labels 0/0/0  runs 0
qa           no_trainer    not_validated  labels 0/0/0  runs 0
```

## 5. Imports and dependencies

No new third-party package.

| Import | Origin | Why |
|---|---|---|
| `pydantic.BaseModel, ConfigDict, Field` | Pydantic 2, already used | Typed, frozen contracts that are also the API schema |
| `typing.Literal`, `collections.Counter`, `collections.abc` | Standard library | Closed sets of families and statuses; counting |
| `ml.families`, `ml.training.labels` | Local | Shared by API, evaluation and tests |
| `services.reviews.call_service.eligible` | Local (STEP_28) | Same training rule as the ASR dataset export |
| `services.api.model_deploy.service.serving_plan` | Local (STEP_36) | The model in use per family |
| `ast`, `importlib.util` (tests only) | Standard library | Check that the declared trainer and evaluation exist without importing PyTorch |

## 6. Concepts

* **Model-family interface**: the same questions answered for every family (labels, metric,
  trainer, minimums), so the answers can be compared and shown side by side.
* **Fine-tuning adapter**: code that changes a pretrained model's weights with new labels. Only
  ASR has one (`train_asr`, which trains the last decoder layers).
* **Evaluation contract**: a fixed function and metric used before and after any change, so
  "better" means the same thing each time.
* **Registry metadata**: the family, version, weights hash and decisions stored for each model,
  separately per family.

## 7. Data, privacy and security

* Read-only: no label is changed or exported by this step.
* The status endpoint returns counts only, no text, for supervisors and administrators. Agents
  get 403 (tested).
* Expired datasets were not read. They remain on disk, unused, awaiting the user's decision.
* No training happened in this step.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Family tests | `pytest tests/ml/test_families.py tests/api/test_api.py` (PostgreSQL) | 42 passed |
| Full backend | `sh .local/backend.sh ...` | 674 passed (669 at STEP_36), same 21 failed + 10 errors (environment: no Redis, MinIO, git or scikit-learn in the image), 15 skipped; `SAME_FAILURES`. [Log](evidence/step37-20261218/backend-tests.txt) |
| Frontend unit | `npx vitest run` | 84 passed (82 at STEP_36; 2 new) |
| Lint, types, builds | `npm run lint`, `.local/typecheck-js.mjs`, `build:review`, `build:workspace`, ruff, mypy | clean |
| Browser | `node tests/frontend/model_families.mjs` (preview 37) | 3 widths, 0 axe violations, 0 HTTP errors; ASR "Trained: 1 real run", the three others "Not trained: no trainer" |

Fixed during the step: the first preview counted the STEP_36 synthetic candidate as a second
real run. Preview 37 now seeds only the real run. The test of declared code first imported
PyTorch, which is not in the test image; it now checks the source without importing it.

## 9. Analytics

| Metric | Value | Conditions | Interpretation |
|---|---|---|---|
| Families with real training runs | **1 of 4** (ASR, 1 run) | Recorded runs in the preview database, equal to the STEP_34 history | Only ASR has learned anything, once |
| Available verified labels | **0** in every family | Preview database (synthetic workspace); the real platform has no customer reviews yet | Not enough to train or validate anything |
| Blocker count | **13** (ASR 2, speaker separation 4, emotion 4, QA 3) | Same | 6 are structural (no trainer, unverified boundaries, expired data); 7 are missing labels |

## 10. Questions and answers

1. **Does a feedback form mean a model is self-learning?** No. Feedback becomes a label only
   after review and approval, and a model learns only when a training run changes its weights
   and passes evaluation. The status "trained" requires a recorded run.
2. **Can diarization weights be updated cheaply?** Only with a pretrained speaker model and
   labelled audio with verified turn boundaries. This project has neither, so it is "no trainer".
3. **Why independent registries?** One model can improve while another gets worse. Separate
   families, decisions and serving plans keep this visible.
4. **Why keep uncertain labels instead of deleting them?** They show where reviewers hesitate,
   and deleting them would hide how many labels are really usable.
5. **Why not run a small emotion experiment on the old datasets?** Their licence ended on
   2026-11-28. Using them, even for a test, would break the data rules.
6. **Trade-off: why fixed minimums rather than "train as soon as possible"?** Training on a few
   labels gives results that cannot be trusted (STEP_34 showed this with 4 clips). The cost is
   that families stay "not trained" longer.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Status computed on request | Stored status | Cannot get out of date |
| QA family named "language model" | "NLP model" | It is a prompted model; nothing is trained |
| No non-ASR experiment | Use expired or unverified data | Data rules |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| Counting reads every approved review | Low now, Medium at scale | Add counters or a materialised view when reviews exceed about 10,000 (Platform) |
| Minimums not validated | Medium | Revisit with real error rates (ML) |

**Next step: STEP_38 — Authentication, privacy and security threat model.**

### Evidence checklist

- [x] Each family has data and metric requirements (tested).
- [x] No fake trained checkpoint: no non-ASR training run or model version exists (tested).
- [x] ASR path unchanged (tested; ASR tests still pass).
- [x] New imports explained; no new package.
- [x] No secrets or customer data committed.

## 12. Next-step commands

```sh
curl -H "Authorization: Bearer <supervisor token>" http://127.0.0.1:8000/api/v1/model-families
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/models`: `ModelFamilies.tsx`, `learning.css` |
| Separate status per family | One row each for speech recognition, speaker separation, emotion and QA scoring |
| Untrained and unvalidated labelled correctly | "Not trained: no trainer" and "Not validated" in amber; "Trained: 1 real run" in green only for ASR |
| Original Gradio vs new | Gradio showed no model status |
| Palette | Existing green, amber and neutral tokens. No blue or pink |
| Responsive, accessibility | 1440, 1024 and 390 px, no overflow; 3 axe scans, 0 violations; rows become labelled cards on mobile |
| Screenshots | [1440](evidence/step37-20261218/families-1440.png), [1024](evidence/step37-20261218/families-1024.png), [390](evidence/step37-20261218/families-390.png) |

The first screenshots showed family names broken letter by letter, amber labels without a
background, and at 1024 px overlapping labels. All three were fixed with fixed column shares, and
the screenshots were taken again and viewed.

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:** white rounded card, quiet table header, small muted secondary text, pill labels.
- **Intentional differences:** no chart, because there is nothing measured to plot.
- **Remaining gaps:** no link from a family to its label queue.
