# Model families: what each one learns from, and whether it has learned

Source of truth: `ml/families.py` (`CONTRACTS`). The Model lab page shows the same facts,
computed live by `GET /api/v1/model-families` (supervisors and administrators).

| Family | Task | Verified labels come from | Metric | Evaluation code | Trainer | Minimum labels (train / evaluation) |
|---|---|---|---|---|---|---|
| `asr` | Call audio to text | Approved call reviews, corrected text | Word error rate (lower is better) | `ml/evaluation/evaluate_asr.py` | `ml/training/train_asr.py` | 50 / 20 reviewed calls, and 1,000 test words (release criteria) |
| `diarization` | Who speaks when (agent or customer) | Approved call reviews, speaker role per segment | Speaker-time error rate | `ml/evaluation/diarization.py:role_error_rate` | None | 500 / 200 speaker turns |
| `emotion` | Neutral, happy, angry or sad per customer segment | Adjudicated `emotion_items` with consent | Macro-F1 (higher is better) | `ml/evaluation/emotion.py:metrics` | None | 400 / 200 segments |
| `qa` | QA score from 1 to 5 | Reviewer QA overrides in approved reviews | Mean absolute difference from the reviewer | `ml/evaluation/qa_agreement.py:agreement` | None | 200 / 100 overrides |

The minimums are project policy chosen in STEP_37, not results from the literature. They can be
changed in one reviewed file.

## Status rules (`ml/families.py:assess`)

* **Trained**: at least one completed training run is recorded for the family. Only real,
  gradient-based runs are recorded (`services/api/training/service.py:record_run`).
* **Not trained: no trainer**: the project has no code that changes this family's weights.
* **Not trained: collecting labels**: a trainer exists but there are too few labels.
* **Not trained: enough labels to start**: a trainer exists and the minimum is reached.
* **Validated** only when the evaluation minimum is reached. Otherwise **Not validated**.

Reviews, votes and feedback forms never change a status by themselves.

## Labels are kept, not thrown away (`ml/training/labels.py`)

* `turns(payload, times)`: speaker turns with their times; uncertain or unknown roles are kept
  with `usable=False`.
* `qa_override(payload, model_score)`: the reviewer's score next to the model's score.
* `emotion(call_id, segment, label)`: adjudicated emotion labels.

The records themselves were already append-only (call annotation events, emotion votes). An
evaluation-partition label is never counted as training data.

## Separate registries

Each family has its own `model_versions.family`, its own decisions (STEP_36) and its own
serving plan, so an ASR update cannot replace an emotion model, and a better ASR model does not
hide a worse emotion model.

## What actually retrained (2026-12-18)

| Family | Retrained? | Evidence |
|---|---|---|
| ASR | Yes, once: STEP_34 pilot, 4 clips, rejected in STEP_36 | `docs/benchmarks/ASR_FINE_TUNE.md` |
| Speaker separation | No | No trainer; no verified turn boundaries |
| Emotion | No | No trainer; licensed datasets expired on 2026-11-28 |
| QA scoring | No | Prompted language model; no weights to train here |

## Non-ASR experiment: not run

The step allowed a small non-ASR adaptation only if data and GPU permitted. Neither emotion nor
speaker separation has permitted labelled audio on this computer: the emotion datasets expired
and there are no verified speaker-turn boundaries. Training on unpermitted or unverified data
was not an option, so no experiment was run.
