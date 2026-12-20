# Model cards

Status: STEP_45, 2026-12-19. All figures come from
[FINAL_BENCHMARKS.md](../reports/FINAL_BENCHMARKS.md). WER is the share of words wrong (lower is
better). **No model here has been tested on real customer telephone calls.**

## Speech recognition: Whisper Small (live calls and uploads)

| | |
|---|---|
| Source | `Systran/faster-whisper-small`, revision `536b0662742c…`, weights `3e305921506d…` |
| Used for | Live transcript and uploaded calls in the demo (the Compose default is the smaller `tiny`) |
| French | 9.8 % WER, 40 read-speech clips |
| Standard Arabic | 30.7 % WER, 40 read-speech clips |
| Darija | **99.5 % WER, 100 broadcast clips: not usable** |
| Known faults | Invents short texts on silence or noise; mishears some words |

## Speech recognition: Whisper Small Darija (recorded as current model)

| | |
|---|---|
| Source | `Anass-Srk/fine-tuned-whisper-small-darija`, revision `d3c4fd5048c5…`, weights `1e015c7f6dba…`, Apache-2.0 |
| Registry name | `darija-small-current` |
| Darija | **94.3 % WER, 100 broadcast clips: not usable** despite its name |
| French | 15.6 % WER, 3 clips (32 words): too few to conclude |
| Note | It is the reference for comparing candidates. The worker does not load it yet |

## Speech recognition: fine-tuned candidate (rejected)

| | |
|---|---|
| Registry name | `whisper-small-fr-pilot-29eed65baeae` |
| Training | Real gradient training on 4 French clips, 12 steps, RTX 3050 ([details](../benchmarks/ASR_FINE_TUNE.md)) |
| Result | 15.6 % WER, identical to its base on 32 words |
| Decision | **Rejected.** Do not use |

## Emotion: Wav2Vec2 (pilot, off by default)

| | |
|---|---|
| Source | `superb/wav2vec2-base-superb-er`, revision `441a7599c3b2…`, Apache-2.0 |
| Result | Macro-F1 0.26 on acted speech, 0.45 on media speech, 32 clips each |
| Decision | **Not for production**, and never for judging or sanctioning a person |
| Display | Always shown as uncertain; it does not change QA scores |

## Speaker separation: Community-1 (optional)

| | |
|---|---|
| Source | `pyannote/speaker-diarization-community-1`, CC BY 4.0, conditions to accept before download |
| Result | 4.4 % error on 2 clean media clips |
| Limit | Never tested on a real agent/customer call. The simple upstream method stays the default |

## Language model

None is installed on this computer. Earlier checks with Qwen models covered the output format and
one label on 9 synthetic cases. The quality of summaries and QA scores has never been judged by a
person.

## Datasets

| Dataset | Card | Status |
|---|---|---|
| Common Voice 22 French, 9 clips | [card](../data/cards/cv22-fr-v1.json) | Renewed for STEP_34 only, valid until 2027-01-31 |
| Synthetic metadata v1, v2 | [v1](../data/cards/synthetic-v1.json), [v2](../data/cards/synthetic-v2.json) | Pipeline tests only |
| FLEURS, Casablanca, CREMA-D, MDER-MA | [catalogue](../data/DATASET_CATALOG.md) | **Expired 2026-11-28.** Use is refused; files still on this computer |
