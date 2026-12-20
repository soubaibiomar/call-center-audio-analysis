# STEP_44 — Demonstrate both live intelligence and neural improvement

**DONE — PASS WITH LIMITATIONS.** The three done gates are met:

* **No manual database edit during a scenario.** Scenario A uses two browsers; scenario B uses 26
  HTTP requests.
* **The demo's source citation works.** The agent's suggestion names
  `synthetic-facturation-policy.md` and opens the quoted passage.
* **Results match the benchmark log.** The model screen, scenario B and
  [FINAL_BENCHMARKS.md](../reports/FINAL_BENCHMARKS.md) all give +0 errors on 32 words (15.6 % WER
  before and after training).

"Neural improvement" was **not** demonstrated, because none exists: the fine-tuned candidate is no
better than the current model. The demo shows the system refusing it.

Limitations:

* **The assistant only answered with slowed-down speech.** At a natural pace it gave no
  suggestion in 90 s.
* **Scenario B is not one continuous chain.** Without a language model the uploaded call is not
  stored, so the corrections use seeded synthetic calls. The new dataset was not used for
  training; the model shown comes from STEP_34.
* **No person took part.** Scripts played both participants and sent the reviewer's "I listened"
  attestation.
* **No Darija**, although the step asks for it: no local Darija voice, and the recorded clips have
  expired.

| Field | Value |
|---|---|
| Step / owner | STEP_44, lead Both. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-19 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `5784c0d` (STEP_43) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11, Chrome, Docker `project28-training-runner:py311`, RTX 3050 Laptop 4 GB, 16 GB RAM |

## 1. Goal and plain-English explanation

**Goal.** Show the platform working, as a user would see it, and show how it decides whether a
newly trained model may be used.

**Done:**
1. A scripted two-browser call with real speech recognition on the GPU and a cited suggestion.
2. A scripted correction → dataset → model decision path through the API.
3. Screenshots of the six product areas, checked for accessibility and colours.
4. A written scenario and a results page that includes the failed run.

**Not done:** a run with real people, with Darija, or with a language model.

## 2. Upstream vs implementation

| Area | Upstream `fed4b61` | Now |
|---|---|---|
| Live call | None (batch upload only) | Two-browser consented call with live transcript and cited suggestion, demonstrated by script |
| Model improvement | None | Trained candidate evaluated, refused and rejected on screen |
| Demo | Text mock-up in the README | Repeatable scripts with evidence files |

Product code is unchanged in this step, so there is no compatibility impact.

## 3. Files

| File | Purpose |
|---|---|
| `tests/demo/scenario_a.mjs` | Created. Drives agent and customer browsers; writes `scenario-a.json` |
| `tests/demo/demo_screens.mjs` | Created. Six screenshots with accessibility, colour and overflow checks |
| `scripts/demo_scenario_b.py` | Created. Scenario B through the API; writes `scenario-b.json` |
| `scripts/generate_demo_speech.ps1` | Created. Makes the paced French recording with the Windows voice |
| `scripts/preview_workspace.py` | Modified. Accepts step 44 on port 8814 with real recognition and the real STEP_34 run |
| `docs/demo/SCENARIOS.md`, `docs/demo/RESULTS.md`, `docs/demo/evidence/` | Created. Walkthrough, results, raw evidence |
| `ml/evaluation/final_benchmarks.py`, `docs/reports/FINAL_BENCHMARKS.md` | Corrected: several source commands named the wrong script (see section 8) |
| `scripts/measure_decoder_startup.py` | Created. The STEP_43 start-up timing script, until now kept outside Git |

## 4. Code explanation

* **`scenario_a.mjs`**
  * Two separate browser contexts, so the two people share no login or storage.
  * Chrome plays a WAV file instead of the microphone. The file is set per browser process, so
    **both** participants speak the same audio.
  * The transcript check polls until three expected French words appear. Analysis starts in the
    middle of the looping file, so a fixed number of rows would be unreliable.
  * The audio file's SHA-256 is stored with the result.
* **`demo_scenario_b.py`**
  * `Client` records role, route, status and time for every request, never the token.
  * Success requires the refusals as well: registration refused for an agent (403), approval
    refused by the gates (409), final state `rejected`.
* **`demo_screens.mjs`** converts every text and background colour to a hue and counts blues
  (190–255°) and pinks (300–345°). It fails if the rejected model is not visible.

Launcher used for the preview (git-ignored as `.local/preview_gpu.sh`), main settings:

```text
image: project28-training-runner:py311, --gpus all, 127.0.0.1:8814, module scripts.preview_workspace
PROJECT28_PREVIEW_STEP=44   PROJECT28_PREVIEW_PORT=8814   PROJECT28_PREVIEW_HOST=0.0.0.0
PROJECT28_PREVIEW_ASR_PATH=/work/.local/models/faster-whisper-small
PROJECT28_PREVIEW_ASR_DEVICE=cuda   PROJECT28_PREVIEW_ASR_LANGUAGE=fr
WHISPER_MODEL_SIZE=/work/.local/models/faster-whisper-small
LLM_PROVIDER=ollama   OLLAMA_BASE_URL=http://127.0.0.1:9/v1 (unreachable on purpose)
PROJECT28_TEST_ADMIN_URL_FILE / PROJECT28_TEST_APP_URL_FILE = files with the test database URLs
```

## 5. Imports and dependencies

No new package.

| Import | Origin | Why |
|---|---|---|
| `playwright` (`chromium`) | Already in `apps/web` | Drives real Chrome |
| `@axe-core/playwright` | Already in `apps/web` | Accessibility rules on the rendered page |
| `node:crypto` `createHash` | Node | Fingerprint of the audio |
| `requests` | Already in the image | HTTP calls of scenario B |
| `pydantic.TypeAdapter` | Already in the image | Strict check of the exported training records |
| `ml.datasets.snapshot` | Local | Build and describe the frozen dataset, same code as STEP_33 |
| `System.Speech` | Windows | Offline synthetic voice |

## 6. Concepts

* **Demo script.** A fixed sequence anyone can replay, so the result does not depend on who
  presents it.
* **Evidence capture.** Screenshots show what was visible; JSON files show what was measured.
* **Validation gate.** A rule that must pass before a model is used. Example: 32 test words cannot
  show an improvement, so the rule asks for 1,000.
* **Abstention.** The assistant says "no approved policy" instead of guessing. That is correct
  when nothing matches, and a weakness when a match is missed, as in the natural-pace run.

## 7. Data, privacy and security

* Only synthetic speech and synthetic calls. The nine Common Voice clips were not used: their
  renewal covers STEP_34 only.
* Both participants consent before joining and again before analysis. The customer never sees the
  suggestion.
* **The `demo-calls` dataset must not be used for training.** Its labels, listening attestations
  and audio hashes are placeholders sent by a script.
* No training ran in this step. The existing Ollama on this computer was not used.

## 8. Verification

| Check | Result |
|---|---|
| `node tests/demo/scenario_a.mjs` | Passed, 6 checks, 66.0 s; 4 screenshots, 0 axe violations |
| Same, natural-pace recording | Failed: no suggestion within 90 s ([evidence](../demo/evidence/scenario-a-run1-natural-pacing.json)) |
| `python -m scripts.demo_scenario_b …` | `success: true`, 34.9 s, 26 requests |
| `node tests/demo/demo_screens.mjs` | 6 views, 0 failures |
| ruff, format, mypy | Clean ([ruff](evidence/step44-20261219/ruff.txt), [format](evidence/step44-20261219/ruff-format.txt), [mypy](evidence/step44-20261219/mypy.txt)) |
| Backend test suite | Run in STEP_45; no product code changed here |

Problems found:

1. **First scenario A run:** only one expected word found, because analysis starts mid-file. The
   check now waits for the next loop.
2. **Second run:** text recognised but no suggestion. A direct test of the assistant showed the
   cause: a two-sentence query falls below the threshold. I changed the **recording**, not the
   product, and kept the failed evidence.
3. **Wrong commands in the STEP_43 benchmarks.** `benchmark_asr` should have been
   `benchmark_unidata`, the emotion command named a module that cannot be run, and a section
   number was wrong. Corrected; no measured value changed.

## 9. Analytics

| Metric | Baseline | Actual | Sample / conditions | Interpretation |
|---|---|---|---|---|
| Demo duration | Not available | A: 66.0 s; B: 34.9 s | 1 final run each | B is mostly the upload (31.6 s, model load included) |
| End-to-end success | Not available | A: 1 of 2 recordings; B: passed | One run per recording after fixing the test | Not a reliability rate |
| Live lag, final audio → event | STEP_28: p95 1.41 s (1 stream) | p50 0.39 s, p95 4.30 s | n = 10, two simultaneous streams | p95 is the slowest of 10; use STEP_28 for planning |
| Approval decision | Current model: 5 errors in 32 words | Candidate: 5 errors in 32 words → rejected | 3 clips | No improvement |

## 10. Questions and answers

* **Why show a rejected candidate?** It proves the evaluation gates work, instead of claiming that
  all training improves a model.
* **Is a demo production proof?** No. It validates a bounded environment and one scenario.
* **Why ask participants for consent?** Live voice is personal data. Each person decides
  separately for the call and for the analysis.
* **Why not lower the relevance threshold so the natural-pace run passes?** It would have been
  tuned to one recording, and a lower threshold also lets wrong policies through. It needs a
  labelled set of live sentences.
* **Why does the upload fail in a successful demo?** There is no language model on this computer.
  Showing a clean, retryable error is more honest than storing a report without a summary.
* **Trade-off: scripts or real people?** Scripts are repeatable and need nobody's voice. They
  cannot judge whether a suggestion is useful or a correction is right.

## 11. Decisions, risks and handoff

| Item | Owner | Risk | Next action |
|---|---|---|---|
| Suggestion missed at natural pace | ML | The main live feature looks silent | Score each recent sentence separately, then measure on a labelled set with the production embedding model |
| Text invented on near-silence | ML | Wrong transcript rows | Measure on silent clips, then add a no-speech filter |
| No language model | Project owner | No summary, QA or stored call | Choose a model that fits the GPU, or a hosted one |
| Darija recognition | Project owner, ML | Main target language unusable: 94.3 % word errors on broadcast speech (row corrected in STEP_45, it said "no evidence") | Obtain consented recordings, then test a stronger model |

STEP_45 writes the final delivery and repeats the installation from a fresh clone.

### Evidence checklist

- [x] No manual database edit during a scenario.
- [x] Demo source citation works.
- [x] Results match the benchmark log.
- [x] Timings, model identifiers, data origin, screenshots and failures recorded.
- [ ] Darija utterances: not possible, reason given.
- [ ] One unbroken upload → training chain: not possible without a language model.

## 12. Next-step commands

```powershell
node tests/demo/scenario_a.mjs
```

```powershell
node tests/demo/demo_screens.mjs
```

## 13. Approved ERP UI design / visual contract verification

Screens compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`. No interface code
changed; this is a check of the existing screens with demo data.

| Area | Screenshot | Finding |
|---|---|---|
| Dashboard | [overview](../demo/evidence/demo-overview-1440.png) | KPI cards, green chart, clean table |
| Call details | [call](../demo/evidence/demo-call-detail-1440.png) | Playback, transcript, "Not human verified" label |
| Live monitoring | [agent](../demo/evidence/scenario-a-agent-suggestion-1440.png), [customer](../demo/evidence/scenario-a-customer-sees-no-suggestion.png) | Suggestion private to the agent |
| Coaching | [coaching](../demo/evidence/demo-coaching-1440.png) | Empty state: the demo creates no plan |
| Knowledge | [knowledge](../demo/evidence/demo-knowledge-1440.png) | Saved policy evidence |
| Model lab | [1440](../demo/evidence/demo-model-lab-1440.png), [390](../demo/evidence/demo-model-lab-390.png) | Criteria table and "Rejected" state |

## UI Reference Compliance

- **UI-related:** Yes (verification only).
- **Matching:** light sidebar, white rounded cards, green actions, neutral canvas; 0 blue or pink
  elements; 0 axe violations; no horizontal overflow, 390 px included.
- **Intentional differences:** amber band marking the data as synthetic.
- **Remaining gaps:** the live page is very long at 1440 px, because transcript and suggestions
  stack without their own scroll area.
