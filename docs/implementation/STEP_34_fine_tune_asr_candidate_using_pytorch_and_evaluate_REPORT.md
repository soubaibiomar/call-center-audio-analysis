# STEP_34 — Fine-tune ASR candidate using PyTorch and evaluate

**DONE — PASS WITH LIMITATIONS.** A real neural network was trained with gradients, its
checkpoint is recoverable, and it was compared with its baseline on the frozen test.

**The candidate is not better: do not promote it.** Word errors on the frozen test are the
same before and after (5 of 32 words).

Limitations:

* **Four training clips.** This proves the training cycle, not a quality gain.
* **The test is tiny** (3 clips, 32 words). No quality claim is possible in either direction.
* **Forgetting on Darija and Arabic is not measured.** The base model is a Darija model, but
  the Darija and Arabic evaluation clips passed their retention date. Only synthetic French
  and English were replayed.

| Field | Value |
|---|---|
| Step / owner | STEP_34, lead ML, with Platform (record and display). Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-16 and 17 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `989a91a` (STEP_33) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Training in a Linux container (`project28-training-runner:py311`, network disabled): Python 3.11, PyTorch 2.14.1+cu126, Transformers 5.27.1, Accelerate 1.16.0, RTX 3050 Laptop 4 GB. PostgreSQL 17 at `0010_dataset_versions`. Frontend on Windows 11 and Chrome |

**Approvals.** The owner chose the GPU version of PyTorch (about 3 GB of downloads, Docker
image only) and the deletion of 20.3 GB of duplicate model chunks. On training data, the owner
answered "the best option"; the implementer chose to renew the nine Common Voice clips until
2027-01-31 and recorded it as delegated. No push, deployment or purchase took place.

**Incident.** On 17 December the C: drive filled up during the resume test (259 MB free). The
promised 6 GB floor was enforced for the image build only, not for training. A checkpoint was
written incomplete and the resume failed. No project file was lost. Training now refuses to
start without enough space and skips incomplete checkpoints (§4.4).

## 1. Goal and plain-English explanation

**Goal.** Take an existing speech recognition model, teach it with approved recordings, and
find out honestly whether it became better.

**Problem solved.** Before this step, corrections could be collected and versioned, but nothing
could learn from them. No weight had ever been updated in this project.

**What was done:**

1. Measured GPU memory for three options before training anything.
2. Trained the last 4 decoder layers of a small Whisper model for 6 passes over 4 clips.
3. Interrupted a second run and resumed it: the final weights are identical, bit for bit.
4. Compared baseline and candidate once on the frozen test and on older-language clips.
5. Added a record of training runs (API and Model lab) that shows the negative result.

**Not done:** no promotion (STEP_36), no tuning after seeing the test, no Darija training.

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_34 | STEP_34 | Compatible? |
|---|---|---|---|---|
| Training | None | None | `ml/training/train_asr.py` | Additive |
| ASR comparison | None | Benchmarks of released models | `ml/evaluation/evaluate_asr.py`, baseline vs candidate | Additive; reuses `normalize` and `edit_distance` |
| Rights gate | None | `assert_usable` existed, unused | Called before any model is loaded | Yes |
| Run records | None | Empty tables `training_runs`, `model_versions` | Filled by an operator command | No migration |
| API | Gradio | 62 paths | 63: `GET /training-runs` | Additive |
| Model lab | None | Models, datasets, receipts | Training run card | Additive |
| ASR in production | faster-whisper | faster-whisper | Unchanged | Yes |

**Git:** `evidence/step34-20261216/git-*.txt`.

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `infrastructure/training-runner/Dockerfile` | created | Pinned PyTorch image, offline at run time | `pip check`, GPU probe |
| `configs/training/whisper-small-fr-pilot.json` | created | All settings of the run | `test_training.py` |
| `configs/training/replay-sentences.json`, `scripts/make_replay_speech.ps1` | created | Synthetic older-language clips | Executed |
| `ml/training/clips.py` | created | `permitted_snapshot`, `snapshot_clips`, `replay_clips`: checksummed clips | `test_training.py` |
| `ml/training/train_asr.py` | created | `train`, `measure_memory`, `set_trainable`, `require_disk`, `latest_checkpoint`; commands `memory`, `train` | `test_training.py` (10) |
| `ml/evaluation/evaluate_asr.py` | created | `transcribe`, `score`, `compare`; command | `test_evaluation.py` (8 cases) |
| `ml/training/summary.py` | created | `TrainingSummary`, `summarize`: text-free record | `test_training_runs.py` |
| `services/api/training/`, `scripts/record_training_run.py` | created | Read API; owner-only recording | `test_training_runs.py` (PostgreSQL) |
| `services/api/app.py`, `docs/api/openapi.json`, `apps/web/src/lib/api/*`, `generate-api.mjs` | modified | Route and generated types | `api:check` |
| `TrainingRuns.tsx`, `learning.css`, `ModelsPage.tsx` | created / modified | Training run card | `training.test.tsx`, browser |
| `pyproject.toml` | modified | `training` extra; mypy overrides | mypy |
| `scripts/preview_workspace.py`, `tests/frontend/training_runs.mjs` | modified / created | Preview 34 and browser test | Executed |
| `docs/benchmarks/ASR_FINE_TUNE.md`, `docs/data/*` | created / modified | Results, renewal | — |

## 4. Code explanation

### 4.1 Order of the safety checks (`train`)

```python
snapshot = permitted_snapshot(snapshot_dir, source, today)  # before anything is loaded
set_seed(config.seed)
model, processor = load_checkpoint(checkpoint, config.weights_sha256)
names = set_trainable(model, config.trainable)
require_disk(out, model)
```

Rights come first, with today's date. The base weights must match the hash in the configuration.
The test split is never read in this file.

### 4.2 What learns (`set_trainable`)

Every weight is frozen, then the last decoder layers are unfrozen. The encoder, which turns
sound into features, never changes: 4 clips cannot improve it and could damage it. A hash of
the frozen weights before and after proves they did not move (`frozen_unchanged: true`).

### 4.3 One training step

1. Audio becomes a log-Mel spectrogram; the corrected transcript becomes token numbers.
2. The model predicts each next token. The loss measures how surprised it was by the right one.
3. Back-propagation computes how each weight contributed (the gradient).
4. After 2 clips (gradient accumulation), AdamW moves the weights a little: one optimizer step.
5. 4 clips ÷ 2 × 6 epochs = **12 steps**.

`Trainer` logs a loss summed over accumulated batches, which is twice the real value here. Both
losses are therefore measured separately after each epoch, in the same way.

### 4.4 Recovery (`latest_checkpoint`, `require_disk`)

A checkpoint holds weights, optimizer state, schedule and random state. `latest_checkpoint`
opens each file and ignores a truncated one. `require_disk` needs room for three checkpoints,
the final model and 2 GB of margin.

### 4.5 The decision rule (`compare`)

Written before the result: the candidate is eligible only with fewer errors on the test, no
extra error on any slice and at least 1,000 test words. `TrainingSummary` applies the same
rule again, so a record cannot claim more than its scores. The evaluation refuses to
overwrite an existing result.

### 4.6 Example

```sh
python -m ml.training.train_asr train --config configs/training/whisper-small-fr-pilot.json \
  --checkpoint <base model> --snapshot data/datasets/versions/cv22-fr-v1 \
  --source data/datasets/sources/cv22-fr-renewed.json --audio <clips> --out <new folder>
```

Output: `model/` and `run.json` (settings, hashes, losses, timings; no text).

## 5. Imports and dependencies

| Import | Origin / version | Use | Alternative |
|---|---|---|---|
| `torch` | 2.14.1+cu126 | Tensors, gradients, GPU, `autocast` | JAX: little Whisper tooling |
| `torch.utils.data.Dataset` | Same | Gives clips to the trainer | — |
| `transformers.Trainer`, `TrainingArguments`, `TrainerCallback`, `set_seed` | 5.27.1 | Training loop, checkpoints, resume, seeds | A hand-written loop: more code to verify |
| `WhisperForConditionalGeneration`, `WhisperProcessor` | Same | Model, audio features and tokenizer | faster-whisper: inference only |
| `accelerate` (used by Trainer) | 1.16.0 | Device placement, mixed precision | — |
| `safetensors.safe_open` | 0.8.0, with Transformers | Reads weights without running code | `torch.load`: can run code |
| `pydantic.Field`, `model_validator`, `ConfigDict` | Already pinned | Strict configuration and record | — |
| `hashlib`, `shutil`, `zipfile`, `json`, `argparse`, `unicodedata`, `wave` | stdlib | Hashes, disk space, checkpoint check, files | — |
| `recharts` | Already pinned | One-line loss chart | — |

Transformers 5 tried to download precompiled GPU code ("hub kernels") by itself. The offline
setting blocked it, and the image disables the feature (`USE_HUB_KERNELS=NO`).

## 6. Concepts

**PyTorch.** A library that computes with tables of numbers and works out gradients. Example:
it found how to change 37.8 million weights so that the validation loss fell from 1.61 to 1.19.

**Transformers Trainer.** The loop around PyTorch: batches, steps, evaluation, checkpoints. It
makes a resume exact, because it also restores the random state.

**Gradient accumulation.** Adding the gradients of several small batches before one update.
Here, 2 batches of 1 clip act like a batch of 2 with the memory of 1.

**WER (word error rate).** (wrong + missing + extra words) ÷ reference words. Here
5 ÷ 32 = 15.6%. CER is the same with characters.

**Catastrophic forgetting.** A model learns new data and loses old skills. The defence is to
freeze most weights, use a small learning rate, and **replay** older data in the evaluation.

**Why this fits a 2-person, 8-week build.** It runs on one 4 GB laptop card in under 6 minutes
and needs no cloud.

## 7. Data, privacy and security

* **Permission:** 9 CC0 clips, renewed until 2027-01-31 for this pilot only. Expired sources
  were not used. Synthetic sentences contain no real person.
* **Private:** audio, transcripts, snapshot and trained weights stay in git-ignored folders. Git
  holds scores, hashes and timings.
* **No text in records:** tests check that receipts and the API contain no transcript or name.
* **Training ran with the container's network disabled.**
* **Write protection:** the web application's database role cannot write `training_runs`. Tested.
* **Roles:** supervisor and admin read runs; agents get 403.
* Weights may memorise speech. A model trained on customer calls must be handled as personal data.

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/ml/test_training.py tests/ml/test_evaluation.py` (GPU image) | 0 | **18** | 0 | 0 | `training-tests.txt` |
| `pytest tests -rfEs` (full, Linux, 353 s) | 1 | **661** | 21 (+10 errors) | 15 | `backend-tests.txt`. **Identical failing set to STEP_33** (compared with `diff`): no Redis, MinIO, git or scikit-learn in that image. Includes 17 tests of STEP_35/36 code in progress |
| `ruff check` / `ruff format --check` (322 files) | 0 / 0 | — | — | — | `ruff*.txt` |
| `mypy src services ml` (152 files) | 0 | — | — | — | `mypy.txt` |
| `npx vitest run` | 0 | **77** (14 files) | 0 | 0 | `frontend-tests.txt` |
| Lint / `api:check` / both builds / types with TypeScript 6.0.3 | 0 | — | — | — | `frontend-*.txt`. `npm run typecheck` still cannot run (missing `tsc.exe`, see STEP_33) |
| `node tests/frontend/training_runs.mjs` | 0 | **4 views** | 0 | — | `browser-results.json`; 3 screenshots, **0 axe violations** |
| Memory benchmark, training, interruption, resume | 0 | — | — | — | `memory.json`, `run.json`, `recovery.json` |
| Evaluation on the frozen test | 0 | — | — | — | `evaluation.json` |

**Done gate:**

- [x] **Actual optimizer step completes.** 12 steps; trained weights changed (L2 norm of the
  change 0.255), frozen weights did not.
- [x] **Checkpoint recoverable.** Stopped after epoch 3, resumed in a new process: same final
  weights `29eed65b…` and same loss history as the uninterrupted run.
- [x] **Model compared to baseline on frozen test.** Equal. The split equals the October lock.

**Problems found and fixed:**

* The first resume failed because the disk was full (see Incident).
* The logged training loss was doubled by accumulation, so a first chart would have shown a
  false gap with validation. Both are now measured the same way.
* The baseline and candidate gave identical scores everywhere. This could have been a bug, so
  outputs were compared on training clips: 4 of 4 differ. The comparison is sound.
* The interface refused the API answer after a field was added, because its generated types were
  old. Regenerated; `api:check` covers it.
* One full frontend run had 2 failures while the GPU job and the backend suite were running.
  Alone, all 77 pass.

## 9. Analytics

Conditions: one seed (34), RTX 3050 Laptop 4 GB, container, 2026-12-17.

| Metric | Baseline | Actual | Sample | Interpretation |
|---|---|---|---|---|
| **WER, French frozen test** | 15.6% | 15.6% | 3 clips, 32 words | No change. One word is 3.1 points |
| **CER, French frozen test** | 10.4% | 10.4% | 202 characters | No change |
| **WER, synthetic French** | 1.3% | 1.3% | 8 clips, 79 words | No forgetting seen |
| **WER, synthetic English** | 0.0% | 0.0% | 8 clips, 82 words | No forgetting seen |
| **WER, Darija and Arabic** | — | **Not measured** | — | Sources expired |
| Word errors on training clips | 10 of 22 | 8 of 22 | 4 clips | Start of memorisation; not a quality result |
| Validation loss | 1.609 | 1.192 | 2 clips | Lower, without any transcript change |
| **Peak GPU memory, training** | — | 1,628 MiB | 1 run | Benchmark: 1,470 (2 layers), 1,810 (4 layers), 3,022 MiB (whole decoder) |
| **Epochs / steps** | — | 6 / 12 | — | 4 clips ÷ (1 × 2) × 6 |
| **Train duration** | — | 333 s; other runs 197 to 258 s | 4 runs | Includes checkpoint writes; varies with disk load |

No confidence interval: with 3 clips it would cover almost everything.

## 10. Questions and answers

1. **What makes it genuine learning?** Weights moved along gradients computed from a loss, and
   the new weights have another hash. Collecting feedback alone changes nothing.
2. **Why prevent catastrophic forgetting?** Call centres mix languages. A model that gains in
   French and loses Darija is worse for real calls. That is why the missing Darija check
   blocks any promotion.
3. **Why lock test data?** If the test guides choices, its score becomes part of the training.
   Here it was used once, after all settings were fixed.
4. **The loss fell, so why is the model not better?** The loss measures confidence; WER measures
   the final words. The model became surer without choosing other words on unseen clips.
5. **What did the execution prove?** The complete cycle: permission check, training, recovery,
   fair comparison, and refusal of a candidate that did not improve.
6. **What failed or remains uncertain?** Quality potential is unknown: 4 clips cannot tell.
7. **Why not train longer until the score moves?** That would fit the test set by trial and
   error. The right answer is more permitted data.
8. **Why start from a Darija model for a French pilot?** It is the project's strongest local
   Darija checkpoint, and the future need is mixed French and Darija. French was the only
   language with permitted training data.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Train 4 decoder layers | Whole decoder (fits in 3,022 MiB) | Less forgetting with 4 clips |
| Full layers | LoRA adapters | No extra dependency; memory is sufficient |
| Docker image for PyTorch | Windows install | Smart App Control blocks unsigned libraries |
| Operator records runs | Button in the interface | Starting training from a browser needs approval and scheduling rules |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| Too little permitted data | High | Consented, corrected calls (owner) |
| Darija forgetting unknown | High | Renew or replace the Darija and Arabic clips (owner) |
| Candidate not tested in faster-whisper | Medium | Convert before any deployment (ML) |
| Disk full during training | Medium | Checked at start; nothing protects against other programs filling it later |

**Next step: STEP_35 — MLflow experiment tracking and registry.**

### Evidence checklist

- [x] Changes executed and grounded in `git diff`.
- [x] Code and every new import explained.
- [x] Tests, numbers and failures logged.
- [x] At least 5 answered questions (8).
- [x] No secrets, PII or unlicensed audio committed.
- [x] Handoff names the next dependency.

## 12. Next-step commands

```sh
python -m ml.evaluation.evaluate_asr --baseline <dir> --candidate <dir> --snapshot <dir> \
  --source <records.json> --audio <dir> --replay <manifest.json> --out <new file>
python -m scripts.record_training_run --help
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/models`: `TrainingRuns.tsx`, `learning.css` |
| Contract: run status, data version, WER/CER | Status pills, dataset name and hash, score table with sample sizes |
| Contract: modest neutral charts, truthful labels | One green line, axis from 0, epoch 0 labelled as "before training", values in a table. The card says "Do not promote" and that the test is too small |
| Original Gradio vs upgraded | Gradio had no training view |
| Palette | White cards, `#F6F6F3` canvas, green `#1D5B49`, amber only for "Do not promote". No blue or pink |
| States | Loading, error with retry, empty, hidden for agents |
| Responsive | 1440 / 1024 / 390 px, no horizontal overflow (asserted) |
| Accessibility | 3 axe scans, 0 violations; chart values also in a table |
| Screenshots | [1440](evidence/step34-20261216/training-1440.png), [1024](evidence/step34-20261216/training-1024.png), [390](evidence/step34-20261216/training-390.png) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Screenshots:** linked in §13. The data shown is the real run, in a synthetic preview tenant.
- **Matching:** same shell, rounded white cards, neutral canvas, pills, quiet tables.
- **Intentional differences:** no trend arrow or percentage gain, because nothing improved.
- **Tokens:** as listed in §13.
- **Accessibility:** keyboard-scrollable tables; no screen-reader user study.
- **Remaining gaps:** the card is long on mobile when loss values are open.
