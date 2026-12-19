# Demo results (STEP_44) — 2026-12-19

Both scenarios ran against the real API and workspace. What they show and do not show is in
[SCENARIOS.md](SCENARIOS.md). Raw evidence is in [`evidence/`](evidence/).

| Scenario | Result | Duration | Evidence |
|---|---|---|---|
| A: live call, speech with 5 s pauses | Passed, 6 of 6 checks | 66.0 s | [scenario-a.json](evidence/scenario-a.json) |
| A: same call, natural 1.4 s pauses | **Failed: no suggestion in 90 s** | 123.8 s | [scenario-a-run1-natural-pacing.json](evidence/scenario-a-run1-natural-pacing.json) |
| B: correction, dataset, model decision | Passed, 26 requests | 34.9 s | [scenario-b.json](evidence/scenario-b.json) |
| Workspace screens | 6 of 6 views, 0 axe violations, no blue or pink, no overflow | — | [demo-screens.json](evidence/demo-screens.json) |

Scenario A is one run per recording, not a success rate.

## Scenario A: live call

**What worked.** Both participants consented separately. Whisper wrote French rows for both. The
agent received one suggestion, "Facture en double", with its source file and the quoted passage.
The customer's screen showed no suggestion.

**What did not work well:**

1. **At a natural speaking pace the assistant stayed silent.** 14 requests, 14 abstentions, and 8
   more skipped by the rate limit. The search uses the customer's last **two** sentences. Paired
   with an unrelated one ("Merci, ce sera tout…"), the sentence about the duplicate invoice falls
   below the relevance threshold; alone, it passes. The passing run therefore used a recording
   with longer pauses. This is a product limit, not only a demo detail, and it is in the backlog.
   Retrieval here is a lexical test double, so the production embedding model may behave
   differently: not measured.
2. **Whisper invented text.** The first rows were "Sous-titres réalisés" and "de l'Ontario.",
   which nobody said.
3. **Recognition errors.** "j'ai reçu" was written "j'ai rehaue".

| Live lag (server, ms) | n | p50 | p95 |
|---|---|---|---|
| Speech recognition, final text | 10 | 230 | 2,245 |
| Final audio ready → event sent | 10 | 393 | 4,300 |
| Suggestion, total | 4 | 4.6 | 70 |
| Final event → browser | 20 | 45 | 142 |

With so few samples, p95 is simply the slowest value. The controlled latency measurement is
STEP_28 (p95 1.41 s for one stream), not this table.

## Scenario B: model decision

| Step | Observed |
|---|---|
| Upload without a language model | 502 `analysis_failed`, retryable, nothing stored, 31.6 s |
| Corrections on seeded calls | 3 of 3 approved and eligible |
| Dataset `demo-calls` | 3 items (train 1, validation 1, test 1); agent refused with 403, administrator accepted |
| Candidate `whisper-small-fr-pilot-29eed65baeae` | Approval refused with 409, then **rejected** |
| Model in use | `darija-small-current`, unchanged |

| Release criterion | Result | Measured | Required |
|---|---|---|---|
| Stored weights match | Passed | `29eed65baeae` | same |
| Better on the locked test | **Failed** | +0 word errors on 32 words | fewer errors |
| No language got worse | Passed | no slice worse | 0 extra errors |
| Every language measured | **Not measured** | no result for ar, ary | ar, ary, en, fr |
| Enough test words | **Failed** | 32 words | 1,000 words |
| Runs without errors | Passed | 0 errors on 19 clips | 0 on at least 16 |
| Fast enough | Passed | p95 0.81 s, ratio 1.08 | ratio at most 1.1 |
| Fits in GPU memory | Passed | 1,190 MiB | at most 3,600 MiB |

**Match with the benchmark log.** [FINAL_BENCHMARKS.md](../reports/FINAL_BENCHMARKS.md) reports
the same result for this candidate: 15.6 % WER before and after training, 3 clips, 32 words.

## Models and data

| Item | Identity | Origin |
|---|---|---|
| Live and upload speech recognition | faster-whisper small, local copy | Public model |
| Candidate | `29eed65baeaee6a8…` | STEP_34 training, real gradient steps |
| Model in use | `darija-small-current` | Recorded as champion by the preview start-up |
| Speech, scenario A | SHA-256 `0d5cbaee067c…` | Windows synthetic voice "Hortense" |
| Speech, scenario A (failed run) and B | SHA-256 `ed117bf56ab7…` | Windows synthetic voice |
| Three calls | Synthetic fixtures | Written by the preview start-up |

No real caller, no recorded public clip and no external service was used.
