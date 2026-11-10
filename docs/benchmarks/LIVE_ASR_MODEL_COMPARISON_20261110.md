# Local live Whisper comparison

The RTX 4060 laptop ran cached Whisper Small in a network-disabled CUDA container.
Small is a candidate for a local French pilot. Darija results still rule out a
multilingual deployment decision from this experiment.

The comparison used the first four records by sample ID for each language from
the frozen evaluation-only manifest. French and standard Arabic are read speech.
Darija is broadcast speech. Each clip ran clean and with speech scaled to 0.009
RMS plus seeded white noise at 0.005 RMS. Both models used the live RMS detector,
greedy decoding, automatic language detection and the same final-window
reconciliation. WER counts substitutions, insertions and deletions against the
reference words, so it can exceed 100%.

| Language and condition | Tiny CPU INT8 | Small CPU INT8 | Small CUDA FP16 |
|---|---:|---:|---:|
| French, clean | 20.0% | 6.7% | 6.7% |
| French, quiet + noise | 116.7% | 20.0% | 20.0% |
| Standard Arabic, clean | 84.6% | 55.4% | 56.9% |
| Standard Arabic, quiet + noise | 98.5% | 80.0% | 78.5% |
| Darija, clean | 107.1% | 96.4% | 101.8% |
| Darija, quiet + noise | 100.0% | 100.0% | 100.0% |
| Final-window inference p95, 40 windows per model | 2.59 s | 5.23 s | 1.23 s |

The CPU runs used native Windows and the GPU run used Docker. These numbers
compare complete local configurations. A separate 12-second synthetic replay
through the real broker accepted 12/12, 24/24 and 48/48 frames at one, two and
four sources. Four-source p95 from final-window readiness to event publication
was 805 ms across 16 finals. This excludes browser and network timing. The
native Windows CUDA smoke test could see the GPU but failed to load
`cublas64_12.dll`. Docker decoded with the GPU successfully.

The `live-whisper` backend in `scripts.benchmark_asr` now reuses the one-second
capture clock, speech windows and final revision logic on the validation split.
It expects one mono participant channel and a current, reviewed manifest with a
verified split lock. It emits aggregate results and hashes to a private file
inside the dataset directory. The CLI completed both French validation clips
with cached Tiny on CPU. The separate corpus comparison above used its existing
multilingual normalization, which differs from the validation CLI normalization.

```powershell
python -m scripts.benchmark_asr --backend live-whisper --device cpu `
  --dataset $approvedDataset --lock-sha256 $trustedLockDigest `
  --model-dir $cachedWhisperPath --output $newPrivateReceipt
```

Verification covered 147 dataset, API and streaming tests against an isolated
local database. The [aggregate receipt](evidence/live-model-comparison-20261110.json)
contains counts, runtime settings and latency evidence without audio, predictions
or reference text.

To close the accuracy limit, evaluate authorized, human-reviewed customer calls
in French, Arabic and Darija, with an independent split and agreed accuracy and
latency targets. Code-switched calls need separate evaluation with span labels.
The SpeechDataAI card advertises reviewed Darija conversations with samples on
request. It does not publish the audio or establish that the samples are customer
calls. [Provider dataset card](https://huggingface.co/datasets/SpeechDataAI/moroccan-darija-conversational-speech)
