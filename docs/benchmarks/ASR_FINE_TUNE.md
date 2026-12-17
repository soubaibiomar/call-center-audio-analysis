# ASR fine-tuning pilot (STEP_34) — 2026-12-17

**Result: no improvement. Recommendation: do not promote.** The run proves that the training
cycle works on this computer. It says nothing about what a larger dataset would give.

| Item | Value |
|---|---|
| Base model | `Anass-Srk/fine-tuned-whisper-small-darija` @ `d3c4fd50` (Apache-2.0), weights `1e015c7f…` |
| Candidate | weights `29eed65b…` |
| Data | `cv22-fr` `64b23817…`: Common Voice 22 French (CC0), 4 train / 2 validation / 3 test clips |
| Trained | last 4 decoder layers, 37.8 M of 241.7 M weights, 12 optimizer steps, 6 epochs, seed 34 |
| Hardware | RTX 3050 Laptop, 4 GB; bf16; peak 1,628 MiB |

| Evaluation | Clips | Words | Baseline errors (WER / CER) | Candidate errors (WER / CER) |
|---|---:|---:|---|---|
| French, frozen test | 3 | 32 | 5 (15.6% / 10.4%) | 5 (15.6% / 10.4%) |
| French, synthetic voice (old-data replay) | 8 | 79 | 1 (1.3% / 0.2%) | 1 (1.3% / 0.2%) |
| English, synthetic voice (old-data replay) | 8 | 82 | 0 (0.0% / 0.0%) | 0 (0.0% / 0.0%) |
| Darija, Arabic | — | — | Not measured | Not measured |

WER = word errors ÷ reference words, after the normalization in `src/datasets/asr_benchmark.py`.
Decoding: greedy, language given. With 32 words, one error moves WER by 3.1 points, so no
interval or quality claim is given.

| Loss | Before | After 6 epochs |
|---|---:|---:|
| Training (4 clips) | 3.014 | 0.796 |
| Validation (2 clips) | 1.609 | 1.192 |

**Reading.** Losses fell but the transcripts did not change on any clip outside training. On
the 4 training clips, word errors went from 10 to 8 of 22, mostly with new capital letters.
That is the start of memorisation, not better recognition.

**Not comparable** with `ASR_BASELINE.md` or the multilingual comparisons: other models, other
clips and another inference engine.

**To get a real answer:** several hours of consented, human-corrected calls from many speakers,
a test set of at least 1,000 words per language, and permitted Darija and Arabic replay clips.

Evidence: `docs/implementation/evidence/step34-20261216/`.
