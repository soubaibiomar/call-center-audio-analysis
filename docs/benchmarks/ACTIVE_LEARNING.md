# Active-learning sample prioritisation (STEP_32)

This document describes how the annotation queue chooses which permitted calls reviewers
should transcribe-correct next, and compares it with random sampling at the same reviewer
budget. It measures **which calls get reviewed**, not model improvement: no model is
fine-tuned here, so **WER gain per labelled hour is not measured**.

Code: `ml/active_learning/selection.py` (signals, greedy selection, caps, random baseline),
`ml/active_learning/simulation.py` (synthetic pool with known errors),
`services/api/review_queue/` (training permissions, queue API), migration
`0009_training_permissions`, UI `/workspace/#/models/active-learning`, benchmark
`scripts/benchmark_active_learning.py`.

## 1. Eligibility before any scoring

A call is never scored, ranked or shown when any of these holds; the queue reports only
counts per reason:

| Restriction | Source |
|---|---|
| `no_training_permission` | No administrator-recorded training permission for the call |
| `permission_revoked` | The latest permission record withdraws an earlier grant |
| `legal_hold` | `calls.legal_hold` is set |
| `evaluation_partition` | The recording or conversation is bound to the evaluation partition (STEP_24 group keys); labelling it would leak test data into training |
| `retention_expired` | Retention has expired (expired calls are also not loaded) |

Training permissions are append-only rows (`training_permissions`, tenant RLS, update and
delete refused by trigger). A revocation is a new row; the latest row wins. Calls that
already have an approved, consented, train-partition review are counted as
`already_labelled` and skipped.

## 2. Signals

Every signal is in [0, 1]. The priority is their weighted sum; a missing signal's weight is
redistributed over the others.

| Signal | Definition | Default weight |
|---|---|---|
| Uncertainty | Duration-weighted least confidence, sum(seconds x (1 - confidence)) / sum(seconds) over ASR segments. Entropy (mean binary entropy of segment confidence) is available as `method="entropy"` | 0.35 |
| Disagreement | Word edit distance between two ASR hypotheses / max length. **Not available in production**: only one hypothesis is stored, so it is `None` and the API says so | 0.25 |
| Language coverage | 1 / (1 + m / 60) where m = minutes of that language already labelled **or queued** in this round | 0.20 |
| Novelty | 1 - max cosine similarity between the call's hashed unigram+bigram transcript features (blake2b, 65,536 buckets) and every labelled or already-queued transcript | 0.20 |

A call is labelled **Uncertain** when at least 25% of its audio is below confidence 0.60 or
its uncertainty is at least 0.35. Each ranked call carries plain-language reasons, for
example `Low ASR confidence: 64% of the audio below 0.60` or
`Under-covered language: ar (0 min labelled or queued)`.

## 3. Selection

1. Collapse exact duplicates: calls sharing the same recording checksum or conversation key
   are merged (union-find); only the most uncertain/disagreeing representative stays.
2. Greedy rounds under a reviewer-hour budget. Each round re-scores the remaining calls
   (coverage and novelty change as calls are queued) and takes the best call that:
   * is not a near-duplicate (cosine >= 0.75) of a labelled or queued transcript;
   * keeps any one agent at or below 34% and any one language at or below 50% of the
     queue (floor of share x queue size, minimum 1);
   * fits the remaining budget. Review cost = audio minutes x 4 review minutes, an
     **assumption**, not a measurement.
3. When no remaining call satisfies the caps, the round takes the best call anyway and
   the queue reports `caps_relaxed`: the permitted pool itself lacks diversity.
4. Ties break on a seeded SHA-256 order, never on database order, so the same inputs give
   the same queue for every user (tested across roles).

**Protected and demographic proxies.** `Candidate` has no field for caller, customer,
department, speaker attributes, accent, emotion or any demographic data, so none can
influence ranking. The agent identity enters only as a hashed key for the concentration cap.
A test scores each call alone and checks that changing its owner changes neither score nor
reasons. Language is used on purpose, for coverage. It can act as a proxy for region or
origin, so the cap and the benchmark report its share.

## 4. Benchmark: active learning vs random sampling

`python -m scripts.benchmark_active_learning --output <json>`. Raw results:
`docs/implementation/evidence/step32-20261214/active-learning-benchmark.json`.

**Pool.** 400 synthetic calls (seed 32):
* languages en 70% / fr 20% / ar 10%, with base WER 0.12 / 0.22 / 0.35;
* 8 topics of graded difficulty; 2-8 minute calls;
* 12 agents, one with about a third of the calls;
* 15% copies of earlier conversations, 10% of them the same recording;
* 20% restricted: 15% no permission, 3% evaluation, 2% legal hold.

**Labelled context.** 120 English minutes and 10 French minutes on two easy topics.

**Budget.** 8 reviewer hours. Random sampling: 200 seeded runs over permitted calls; the
table shows the mean and the 2.5-97.5 percentile range.

**Metric.** *Errors exposed per reviewer hour*: the true ASR word errors in the selected
calls, counted once per conversation (a copy adds nothing new), divided by reviewer hours.
This is a **proxy** for WER gain per labelled hour. It assumes that correcting more real
errors gives more training signal, which was not tested here.

### 4.1 Informative scenario (confidence tracks true errors)

| Selection | Calls | Errors / reviewer h | Duplicate fraction | Languages | Non-English share | Largest agent share | Restricted selected |
|---|---|---|---|---|---|---|---|
| **Proposed** | 25 | **355.4** | **0.000** | 3 | 0.96 | 0.28 | 0 |
| Proposed without language signal | 25 | 355.4 | 0.000 | 3 | 0.96 | 0.28 | 0 |
| Top uncertainty only | 24 | 333.4 | 0.083 | 3 | 0.96 | 0.375 | 0 |
| Random (mean [2.5, 97.5]) | 24.3 | 162.6 [122.1, 204.2] | 0.012 [0, 0.074] | 2.83 | 0.30 | 0.33 [0.19, 0.50] | 0 |

The proposed queue exposes 2.2x the errors per reviewer hour of random sampling, far
outside the random range, and 6.6% more than top-uncertainty-only. Its 25 exact duplicates
were collapsed before ranking. Top-uncertainty-only spends 8.3% of its picks on copies and
lets one agent reach 37.5%.

### 4.2 Uninformative scenario (confidence unrelated to errors)

| Selection | Calls | Errors / reviewer h | Duplicate fraction | Languages | Non-English share | Largest agent share |
|---|---|---|---|---|---|---|
| **Proposed** | 22 | **252.9** | 0.000 | 3 | 0.91 | 0.32 |
| Proposed without language signal | 24 | 192.7 | 0.000 | 3 | 0.50 | 0.33 |
| Top uncertainty only | 23 | 126.8 | 0.000 | 3 | 0.17 | 0.39 |
| Random (mean [2.5, 97.5]) | 24.1 | 168.1 [112.9, 220.8] | 0.008 [0, 0.043] | 2.89 | 0.27 | 0.38 [0.19, 0.60] |

When confidence carries no information:
* top-uncertainty-only is **worse than random** (126.8 vs 168.1);
* the proposed queue still beats random, but **because of the language signal**: without
  it, the result (192.7) is inside the random range. The generator makes French and Arabic
  harder (base WER 0.22 and 0.35 vs 0.12), so choosing under-covered languages finds
  errors by construction.

Treat this gain as conditional on that assumption: whether the under-covered languages are
also the higher-error ones in production was not measured in this step.

### 4.3 What this shows and does not show

* Shows: on a pool with known errors, the queue is deterministic, excludes every restricted
  call, removes duplicates, respects the agent cap, and beats random sampling when
  confidence is informative.
* Does not show:
  * that fine-tuning on these calls lowers WER;
  * that real Whisper confidence is as informative as the favourable scenario;
  * how long human review really takes.
* **Sampling bias.** The proposed queue is 91-96% non-English against 30% in the pool. A
  model fine-tuned only on it would see a training distribution unlike production traffic
  (dataset shift). Evaluation must stay on the separate evaluation partition, which keeps
  the production mix; the 50% per-language cap limits any single language, not the
  English share.

## 5. Production queue (preview fixture)

Synthetic preview tenant (`scripts/preview_workspace.py`, step 32): 15 unlabelled calls.
* 4 have no permission, 1 is revoked, 1 is on legal hold and 1 is bound to the evaluation
  partition; all 7 are excluded and counted.
* 1 duplicate recording is skipped.
* 7 calls are queued for 104 estimated reviewer minutes.
* Uncertain Arabic, French and English calls rank first.

There are only two synthetic agents, so the 34% agent cap cannot hold: the page reports
"Caps relaxed". After a revocation, the call left the next queue and the revoked count
went from 1 to 2. The browser evidence is in
`docs/implementation/evidence/step32-20261214/browser-results.json`.

## 6. Analytics required by STEP_32

| Metric | Value | Baseline | Sample | Conditions / formula |
|---|---|---|---|---|
| WER gain per labelled hour | **Not measured** | — | — | Needs fine-tuning on queued labels and re-evaluation on the evaluation partition; no training is run in this step |
| Proxy: errors exposed per reviewer hour | 355.4 (informative), 252.9 (uninformative) | Random 162.6 [122.1, 204.2] / 168.1 [112.9, 220.8] | 400 synthetic calls, 200 random runs, 8 h budget | sum of true word errors in selected calls, once per conversation / estimated reviewer hours |
| Duplicate fraction | 0.000 (both scenarios) | Random 0.012 / 0.008; top-uncertainty 0.083 / 0.000 | Same | selected calls whose conversation is already in the selection / selected calls |
| Reviewer time | Estimated only: 4 review min per audio min; 7.99 h / 7.94 h used of 8 h | Same assumption for random | Same | sum(audio minutes x 4) / 60. **Human review time: Not measured** |
