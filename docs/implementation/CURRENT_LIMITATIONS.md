# Current Project 28 limitations

Recorded at the user's request on 2026-10-28. Recheck against source and execution evidence before marking any item resolved. This list supplements the STEP_15 report; it is not proof of production readiness.

1. **Deployment isolation:** The restricted Docker decoder preflight is a host-only option and is not integrated end-to-end into the deployed application. Parent metadata parsing and later inference can still process untrusted media.
2. **Recognition evaluation:** Reviewed validation currently covers three English support role-plays. Representative real customer calls, other languages and broader noise/accent coverage remain unvalidated.
3. **Chunk reconciliation:** Overlapping context and word-timestamp ownership reduce boundary issues, but timestamp errors and differing recognition hypotheses may still lose or repeat words.
4. **Stereo:** Channel bleed, duplicate speech and some partial cancellation cases may still escape detection.
5. **Integrity provenance:** Detecting all damaged compressed files requires trustworthy original metadata or a source checksum. An upload's self-computed digest does not establish source completeness or authenticity.
6. **Speaker roles:** Agent/customer mapping requires independently verified metadata. Channel position alone is insufficient.
7. **Denoising:** Disabled by default because broad transcription-quality benefit has not been established.

The STEP_15 service-configured regression recorded 384 passing tests at that historical checkpoint. A subsequent focused decoder run passed seven tests. Later step-specific reports record newer results, including STEP_19 with 417 passing tests. These results validate tested behavior and do not close the limitations above.

Detailed implementation and evidence: [STEP_15 report](STEP_15_harden_audio_preprocessing_vad_and_segmentation_REPORT.md).

Update this file whenever a limitation changes, with the implementation and execution evidence supporting its new status. Do not infer resolution from a green test suite alone.

STEP_18 knowledge limitations (2026-10-29): Extractive references only; no semantic agent-policy entailment or multi-source synthesis. Multiple hits and undated/future policies abstain. Trusted scoped service must be injected; default workflows abstain. Known malicious patterns are screened but unknown malicious quotations may still be displayed as untrusted text. Source content has no tool/LLM dispatch path. Representative retrieval relevance, production auth/RLS, erasure/history and post-retrieval revocation races remain open. See STEP_18 report and synthetic benchmark evidence.

STEP_19 acoustic emotion limitations (2026-10-29): English/IEMOCAP-derived checkpoint, no representative call-center/French/Darija validation, no macro F1 or calibration. Pilot probability thresholds do not establish true feelings; the real synthetic-tone smoke produced a confident classification on non-speech. No automatic QA/HR score changes. Default graph is disabled unless a local service is injected. Mono-only inference; stereo, overlapping/uncertain identities and turns outside 0.5–10 seconds remain Unknown. Maximum 120 turns and ten-minute decoded input; no full-call streaming or hard total inference deadline. CPU per-instance serialized inference has only single-sample resource evidence, not sustained capacity. Weights are pinned/hash-verified; config/runtime and production packaging remain trusted experimental setup. Audio/result caching is disabled for this stage, but report retention and inherited native decoder isolation remain unresolved. See STEP_19 report, local runbook and model-smoke.json.

STEP_20 update (2026-10-29): Small real-checkpoint labeled evaluation now exists: 16 CREMA-D acted-English and 16 MDER-MA Darija media clips, plus correlated seeded-noise variants. This replaces STEP_19's statement that all emotion macro-F1/calibration were unmeasured only for those narrow subsets. Clean raw macro F1 0.267857 / 0.335852 and ECE 0.592812 / 0.434244 do not establish operational accuracy; Darija remains unsupported/Unknown. Real Moroccan telephone/French performance and verified accent comparisons remain unmeasured; no untouched promotion holdout, calibration fit, confidence-interval-powered coverage or broad noise validation exists. Production UI emotion labels remain NO-GO and automatic punitive/QA score changes remain prohibited. Source licensing/annotation/pretraining assumptions and manual 2026-11-28 retention review remain explicit. See STEP_20 report and EMOTION_SOURCE_REVIEW.md. Final 427-test passing regression does not close these evidence gaps.

STEP_21 (2026-10-29): Feedback capture is implemented and tested, but no genuine human labels, population inter-rater reliability or model adaptation were collected. Validation uses signed synthetic accounts/generated audio. Production OIDC/SSO onboarding and static-asset/image integration remain pending; the preview is not production identity. Audio review uses matching local files, not an integrated cloud playback workflow. Group-key reservations protect declared partitions within each tenant; historical external test locks, cross-source identities and cross-tenant duplicates are not automatically resolved. Consent evidence is an administrator attestation; distinct accounts do not prove independent people or blind review. Revocation/deletion refresh live membership and source cascades remove annotation rows, but external copies/backups cannot be recalled; consumers must revalidate manifests. Restrictive split-key digests remain after annotation erasure and need governance. No append-only history of deleted corrections or trainer-enforced lifecycle exists yet. Queue/export/metric limits and production load remain documented. STEP_20 production emotion NO-GO and earlier platform limitations remain in force. Final 437-test regression and browser checks validate tested behavior only.


## STEP_22 frontend foundation — 2026-10-31

The shared shell and health/auth error states pass their scoped acceptance tests.
Six feature pages remain explicit placeholders for later steps. Manual short-lived
bearer connection is validated against the server; production OIDC/PKCE onboarding,
refresh/session design, CSP rollout and container packaging of frontend assets are
not implemented. The two isolated pgvector integration cases were skipped; all
453 remaining configured backend tests passed. Browser axe and keyboard checks do
not constitute full WCAG/assistive-technology certification or load evidence. The
existing Compose Redis was observed restarting; STEP_22 worker regression used a
separate test Redis and did not repair that service. Model accuracy and human-review
limitations remain; this UI does not promote a model or enable production emotion
judgments. See [STEP_22 report](STEP_22_initialize_react_vite_typescript_frontend_REPORT.md).


## STEP_23 integrated workspace - 2026-10-31

Selected views are now integrated with stored scoped API records. This supersedes
STEP_22's six-placeholder limitation for the selected capability views, not its
production sign-in/deployment limits. Live transport and training/promotion remain
unavailable. Knowledge is saved report evidence, not global current-policy search;
coaching is stored action items, not measured employee improvement. Emotion is
withheld by default in shared HTTP report conversion and exposed only from the
explicit synthetic preview setting. Local WAV/MP3 playback has byte/duration
limits but no source identity verification or hard decoded-memory guarantee.
Lists/selectors are bounded; large-call/concurrent capacity and full assistive
technology checks are unmeasured. Two separate pgvector integration tests remain
skipped. Existing ML/data/rights/retention restrictions remain. See STEP_23 report.

## STEP_24 transcript/QA review — 2026-10-31

Timestamped corrections, speaker reassignment, uncertainty, audio-backed QA score
overrides, independent submit/approve/reject, immutable original snapshots, audit,
revision conflicts and current permissioned export are implemented and validated.
This supersedes STEP_23's lack of source-file matching **only within registered
annotation reviews**: the browser matches SHA-256 and duration to an administrator-
attested source. General call playback still has no registered source association.
Checksums do not prove rights, completeness, physical listening or correct labels.

No real human-verified labels, annotation productivity, blind agreement or model
improvement were established. Two synthetic segments were exported after synthetic
independent approval, then excluded by revocation/edit/rejection/erasure. The saved
test manifest is a historical receipt and is not authorized training ground truth.
External historical split locks and identity aliases require reconciliation; shared
database cohort reservations only protect registered stable references. Downloaded
exports require current permission/revision/expiry and matching audio checks before
training. They cannot be retracted remotely after revocation. Regex PII detection
is incomplete; authorized reviewers can still encounter sensitive source snapshots.

Local native audio decoding lacks a hard memory bound. Reviews are limited to
500 spans and export considers 100 candidates with explicit truncation. Large-call
and concurrent capacity, full assistive-technology studies and representative
label quality remain unmeasured. Unsaved edits need saving before navigation.
The main bundle remains above the advisory 500 kB threshold. Production OIDC and
schema rollout were not performed; only isolated databases were migrated to
`0005_call_review`. Inherited ML, privacy, corpus, retention and live-streaming
limitations remain. Final backend validation: 484 passed, 2 unrelated pgvector
tests skipped; frontend: 32 passed. See the STEP_24 report for browser, migration
and regression evidence. STEP_25 is eligible for its own prerequisite review.


## STEP_25 browser audio transport — 2026-10-31

This supersedes the absence of browser calling only for the explicitly enabled
single-worker local prototype. Two authenticated Chrome users exchanged real
DTLS-SRTP/Opus audio using synthetic microphone speech. Both users' separate
analysis consent gates bounded HTTP PCM capture to real cached local Whisper CPU
inference. End, signaling disconnect and navigation clear sessions/tickets/buffers
and native tracks. The tested reconnect creates a new room and requires fresh
consent; it is not transparent session resumption or network-handoff recovery.

Remaining: no STUN/TURN or SIP/PBX/PSTN, no remote/mobile/NAT study, no production
HTTPS/WSS deployment test (HTTP/WS was explicitly loopback-only), one ASGI worker,
eight-room/ten-minute limits, ephemeral consent rather than a durable ledger, and
no capacity/ingress or physical microphone/echo study. Native inference already
running cannot be interrupted; revoked/terminated results are fenced and discarded.
Cross-party timestamps are receipt-anchored estimates; four-second ASR windows are
not stabilized partial revisions and partial tails are discarded at termination.
No final full-call transcript, assistant events, multilingual accuracy, model
training or benchmark promotion was established. The cached Tiny CPU checkpoint
was transport-path evidence, not a replacement for existing batch model choices.
Regex PII limitations and all earlier dataset/rights/retention restrictions remain.

Current checks: 505 backend passed, two unrelated pgvector skips; 36 frontend
passed; seven native-media browser scenarios, 11 live screenshots/zero-violation
axe scans; existing nine-view regression also passed. Short synthetic loopback
metrics (zero of 597 packets lost, no concealment in sampled receivers, one of one
fresh-room reconnect) do not establish real-world reliability. See STEP_25 report,
transport-metrics.json and browser-calling runbook. STEP_26 is next eligible for
its own prerequisite review.


## STEP_26 update — 2026-10-31

The STEP_25 fixed four-second append-only limitation is superseded for the local
live prototype: speech windows now publish replaceable provisional rows and
immutable final revisions, reconcile overlapping word context and retry one
transient decoder failure. This does not establish native streaming or correct
recognition on arbitrary speech.

Remaining limitations:

- Energy-based speech detection can miss quiet speech or activate on noise.
- The cached Tiny CPU adapter repeatedly decodes bounded chunks; measured
  incremental effective RTF was 0.2531 versus 0.1292 for the four-second baseline.
  Earlier partial text costs additional computation.
- Boundary ownership relies on model word timestamps; estimated timings from
  older adapters are explicitly labeled. Explicit finalization can cut a word.
  Final immutability is a display contract and does not prove transcript accuracy.
- Evidence uses synthetic English speech and short local 1/2/4-source runs,
  including only five final events in the four-source case. It provides no
  human-reviewed multilingual call accuracy or production capacity guarantee.
- Participant receipt anchors approximate cross-party time. Consent revocation
  and termination discard unfinished text; no durable complete call transcript
  or transparent network-handoff recovery is implemented.
- One worker and four pending inference windows bound compute. Overload still
  pauses analysis safely; already-running native inference cannot be interrupted.
- Existing TLS/NAT/telephony, ephemeral consent, PII, corpus rights, retention,
  training and deployment limitations above remain applicable.

Validation: 522 backend tests passed, two unrelated pgvector tests skipped;
43 frontend tests passed. Seven live and 13 existing-workspace browser scenarios
passed. Source, raw execution logs, actual screenshots and precise metric scopes
are linked from [STEP_26 report](STEP_26_implement_stabilized_incremental_asr_with_partial_revis_REPORT.md).
STEP_27 is eligible for prerequisite review and has not started.

## pgvector test coverage update — 2026-11-09

All 12 knowledge tests passed locally against a fresh, disposable PostgreSQL 17
database with pgvector 0.8.7. The two cases skipped in the STEP_26 run now have
execution evidence for scoped retrieval, version replacement and abstention after
deletion. The CI workflow now provisions an isolated knowledge database and
includes these tests. The updated workflow still needs its first GitHub Actions
run. Production knowledge authorization and retrieval quality remain open.

## Audio memory bounds update — 2026-11-09

The shared analysis entry point reads at most 50 MiB plus one byte before
rejecting an oversized file. Microphone recordings that would exceed the limit
in PCM16 are rejected before WAV encoding, with the resulting file size also
checked. Optional per-channel diarization now limits its stereo float32 decode
to 128 MiB plus one guard frame. A recording beyond that budget fails explicitly
instead of allocating a larger waveform. This is a buffer limit for that path.
Native codec allocations, model memory, browser decoding and end-to-end process
isolation remain open. The focused audio and pipeline suite passed 76 tests,
including upload rejection and stereo budget boundary cases.

## Live boundary repetition update — 2026-11-09

A live transcript could drop a deliberately repeated word when the second word
began within 200 ms of the first, even with disjoint word timestamps. Boundary
deduplication now requires matching words with overlapping timestamps. The new
repetition regression failed before the fix and passed afterward. All 39
streaming tests passed against isolated PostgreSQL, and the cached Whisper
replay matched its synthetic English reference in four final rows. Timestamp
errors can still misassign words or leave duplicates, and representative live
multilingual accuracy remains unverified.

## Live manual finalization ordering update — 2026-11-09

The browser now waits for its outstanding full audio upload before finalizing and
checks that capture is still authorized. A new frame waits behind finalization
within the existing single-frame buffer limit. Regression tests cover request
ordering and consent revocation during the wait. All 45 frontend tests passed,
along with type checks, lint, API contract checks and both builds. Subsecond audio
still being assembled in the worklet remains outside the manual finalize boundary.

## Live manual finalization capture update — 2026-11-09

Manual finalization now includes the frame being assembled at click time. It waits
for that frame to complete and be accepted before requesting the final revision.
The cut follows the next one-second frame boundary and can include speech after
the click. Missing frames time out after two seconds and consent revocation cancels
the wait. All 45 frontend tests and both builds passed. Seven local Chrome call
scenarios passed, including an observed post-click upload, receipt, then finalize.
End-call and consent revocation still discard unfinished audio.

## Transcript privacy update — 2026-11-09

The shared text redactor now covers French and Moroccan phone formats with
domestic prefixes, `+33`, `+212` and their `00` equivalents. Unicode decimal
digits are matched without changing source offsets. Overlapping matches are
merged so a phone match inside an email cannot expose the rest of the address.
The live WebSocket test verifies both revision and legacy transcript fields.
All 119 focused security, streaming and review tests passed. Written-out or
incomplete numbers, identifiers split across transcript rows, and other forms
of personal data can still escape pattern matching.

## Batch transcript privacy update — 2026-11-09

Batch redaction checks adjacent rows together and masks each affected row while
preserving timestamps and speaker metadata. It also retains matches found within
individual rows. Correction submissions reject recognizable personal data split
across rows, and training export rechecks approved corrections saved before this
change. All 86 focused security, review and batch pipeline tests passed. This
change does not rescan stored reports or already downloaded exports. Live events
still apply redaction one revision at a time.

## Live transcript privacy update — 2026-11-09

Live revisions now mask digit sequences at the start and end of a transcript row
before broadcasting it. This covers split phone fragments at those boundaries
without waiting for a later revision. The policy also masks ordinary numbers
at row edges. All 90 focused tests passed, including a WebSocket case that checks
provisional text, final text and legacy final segments. Written-out identifiers
and incomplete numbers in the middle of a row can still escape detection.

## Live speech detection update — 2026-11-10

`LIVE_SILERO_VAD=true` enables the bundled Silero detector for local Whisper.
It uses the same sample clock and bounded windows. A detector failure pauses
analysis and clears capture while the call continues. On eight seconds of
generated white noise, RMS scheduled two windows and Silero scheduled none.

Matched local Whisper Tiny CPU results, measured on eight clips per language
from the previously reviewed evaluation-only corpus. The quiet condition uses
speech scaled to RMS 0.009 with generated white noise at RMS 0.005. WER is word
error rate and can exceed 100% when total edits outnumber reference words.

| Language | Clean WER, RMS → Silero | Quiet + noise WER, RMS → Silero |
|---|---:|---:|
| French | 35.9% → 46.9% | 110.9% → 96.9% |
| Standard Arabic | 79.1% → 63.4% | 102.2% → 103.0% |
| Darija | 101.7% → 98.3% | 100.0% → 100.0% |

RMS remains the default because Silero regressed clean French on this sample.
All 42 streaming and 45 frontend tests passed, with both frontend builds.
The local Silero load replay accepted 12, 24 and 48 frames for one, two and four
sources, respectively, without rejection or analysis pauses. Read speech and
broadcast clips do not establish customer-call accuracy. Quiet or noisy speech
can still be missed, and timestamp ownership errors remain possible. See the
[aggregate evidence](../benchmarks/evidence/live-vad-comparison-20261110.json).

## Live word ownership update — 2026-11-10

A word crossing a forced split could disappear when the first decode placed its
midpoint after the cut and the next decode placed it before the cut. The next row
now recovers it when both hypotheses agree and their word timestamps overlap.
The first row stays final. All 44 streaming tests passed. Both RMS and Silero
replays matched the synthetic Whisper reference across four non-overlapping
final rows. Missing or conflicting hypotheses still need better alignment or
model evidence, and the replay does not establish multilingual call accuracy.

## Live model and replay update — 2026-11-10

Local live Whisper can use a GPU with `LIVE_ASR_DEVICE=cuda`. In a short Docker
replay on the RTX 4060 laptop, Whisper Small accepted all frames from four paced
sources. Matched French and standard Arabic samples improved over Tiny CPU, but
Darija word error stayed around 100%. An offline live replay mode now scores
approved validation recordings through the actual windowing and reconciliation.
Representative, human-reviewed customer calls and acceptable Darija recognition
remain open. See the [model comparison](../benchmarks/LIVE_ASR_MODEL_COMPARISON_20261110.md).

## Live agent assistance (STEP_27) — 2026-11-17

Suggestions are optional, private to the opted-in agent and never sent. Relevance
thresholds (0.35 similarity, 0.05 margin) were exercised only with a lexical test-double
embedder and must be recalibrated for BGE-M3 on an approved labelled query set. High-risk
detection is a bilingual keyword list and can miss paraphrased promises. Qwen phrasing,
BGE-M3 retrieval latency/quality, GPU memory and agent helpfulness were not measured;
the feedback endpoint collects ratings but no reviewer study has run. Metrics are in
memory and reset on restart. The two-party demo assumes the other participant is the
customer. The browser evidence used scripted recognition, not Whisper. On the current
machine, Windows Smart App Control blocks some compiled wheels (ctranslate2 4.9.0,
mypyc mypy, jiter) and Redis/MinIO are not running, so worker tests cannot execute.

## Live latency and GPU limits (STEP_28) — 2026-11-18

Measured on an RTX 3050 4 GB laptop with OneDrive syncing the project; each scenario ran
once with 4–24 finals, so p95/p99 are indicative. Live use requires the GPU here: Whisper
Small on CPU cannot keep up with one stream and the CPU fallback after a GPU OOM preserves
session integrity but not latency (147.9 s p95). Automatic language detection causes slow
outliers; `LIVE_ASR_LANGUAGE` fixes this only for single-language calls. Only GPU OOM
triggers degradation automatically; LLM pressure levels must be set by hooks not yet
written. Latency windows are process-local and reset on restart. Qwen, BGE-M3 and emotion
GPU co-residency, remote network jitter, telephony audio and long calls are not measured.

## Operational analytics (STEP_29) — 2026-12-04

Metrics are computed at query time: status changes and approvals rewrite history, and there
are no frozen report snapshots. Teams are the owner's current `users.team`, and calls are
attributed to the uploading owner rather than a captured handling agent. Verified outcomes
come only from independently approved reviews (no CRM feed). "Reviewed audio minutes" is
attested playback, not reviewer effort, which is not recorded. Duplicate detection covers
only audio submitted through the durable job API. A 365-day summary takes about 1.3 s p95
at 20,000 calls on the laptop container. On this Windows host Smart App Control blocks some
unsigned Python wheels; backend tests run in the Linux runner, which lacks git, Redis,
MinIO and scikit-learn.

## Multi-call coaching (STEP_30) — 2026-12-04

The default drafter is a deterministic template; the local-LLM drafter (`COACHING_DRAFTER=llm`)
was tested only with a fake structured-output model because no Ollama/Qwen runs on this
machine. Patterns use fixed thresholds (3 calls, 50%) rather than statistical tests, so rare
but serious issues are left to per-call QA. Rubric dimension scores on reviewed calls are
still AI scores (reviewers override only overall QA). The emotion guard on wording is a word
list; emotion is excluded structurally from inputs. Approval rate and review time come from
scripted tests, not supervisors, and coaching effectiveness on later outcomes is not yet
measured (STEP_31).

## Coaching quality evaluation (STEP_31) — 2026-12-14

No call-centre supervisor has reviewed any coaching item. Every double review so far comes
from two reviewers scripted by the coding agent, so approval %, factual support % and
inter-rater agreement for real supervisors are not measured, and the example set's reference
judgements are the rubric author's, not supervisor labels. Blinding is partial (one evidence
call vs three or more reveals the source), and the code does not stop a plan's author from
reviewing its themes. The baseline per-call follow-up restates its own call, so it is
factually supported by construction. Results are associational quality judgements of text
against evidence; workforce performance impact needs a controlled longitudinal evaluation
(randomised or stepped-wedge rollout, pre-registered outcomes, several weeks), which has not
been run. Kappa intervals are omitted below 5 double-reviewed items.

## Active-learning prioritisation (STEP_32) — 2026-12-14

No model is fine-tuned, so WER gain per labelled hour is not measured; the benchmark counts
known errors in a synthetic pool as a proxy. When confidence is uninformative, uncertainty
alone is worse than random and the remaining gain depends on the assumption that
under-covered languages have more errors. Only one ASR hypothesis is stored per call, so the
disagreement signal is unavailable in production. Review cost is an assumption (4 review
minutes per audio minute). The queue is strongly non-English by design (91-96% in the
benchmark), so labelled data from it is not representative and evaluation must stay on the
separate partition; language can act as a proxy for region or origin. The queue considers
the 2,000 newest calls and silently skips calls without stored ASR segments. The preview
tenant has only two agents, so the per-agent cap is relaxed there.

## Training dataset versions (STEP_33) — 2026-12-16

No real sample may be used for training: the 9 approved Common Voice clips passed their
retention date on 2026-11-28 and are still on disk awaiting the owner's decision. The
committed pipeline uses synthetic metadata only. Expiry and revocation are checked when a
dataset is built, verified or used, not by a scheduled job. A revocation does not remove a
person's influence from a trained model, and older snapshots keep a hash and reference as
lineage evidence. Splits rely on correct speaker keys; one person under two keys is not
detected. The registry trusts the administrator's card and cannot compare it with the private
snapshot. The DVC store is local, unencrypted and not backed up. `npm run typecheck` and
`npm run build` do not run on the development host while the native TypeScript compiler is
missing.

## ASR fine-tuning pilot (STEP_34) — 2026-12-17

The pilot used 4 training clips from a public French dataset. It changed real weights but gave
no better transcript outside training, and is not to be promoted. The frozen test has 3 clips and
32 words, far below the 1,000 words required for a quality claim. Forgetting is checked only on
synthetic French and English voices; Darija and Arabic are not measured because their evaluation
clips are past their retention date, although the base model is a Darija model. The candidate is
in Transformers format and the production engine (faster-whisper) has not loaded it. Training
runs are recorded by an operator command, not started from the interface. Training needs about 7
GB of free disk and stops other GPU work on this 4 GB card.

## Experiment tracking (STEP_35) — 2026-12-17

MLflow runs on one computer with one shared account, HTTP on the loopback address, SQLite and
no automatic backup. Its login feature is marked experimental by MLflow. Only one real run is
logged. The platform keeps a verified copy of the registry facts and does not notice if the
MLflow files change later, until someone verifies them again. Evaluation covers 3 of 5 planned
slices: Darija and Arabic are missing.

## Model approval and rollback (STEP_36) — 2026-12-18

The decisions and serving rules work, but the production transcription worker (faster-whisper)
does not read the serving plan yet, and the STEP_34 candidate is in Transformers format, which
that worker cannot load. No real candidate has passed the criteria; the full path was shown with
a synthetic candidate. Rollback was timed once (38.6 s, machine under memory pressure). There is
no automatic rollback on live error rates. Reasons are free text and are not checked for
customer details.

## Model families (STEP_37) — 2026-12-18

Only ASR has a trainer and one recorded run. Speaker separation, emotion and QA scoring have
contracts, label counting and evaluation functions, but no trainer; the speaker-time error and QA
agreement functions have only been run on synthetic fixtures. The label minimums are project
policy, not validated values. The status endpoint reads every approved review on each request.

## Security (STEP_38) — 2026-12-18

Names and street addresses in transcripts are not redacted, and audio in the object store is
not encrypted by the application: these are the two open high risks. Injection patterns catch
known phrasings only (0 of 6 reworded attacks). Rate limits are kept in each API process's
memory. Deletion after the retention period needs an administrator run; there is no backup
schedule and no backup key configured on this computer. Redis traffic is not encrypted on the
internal network. No data protection impact assessment or legal review has been done.

## Monitoring (STEP_39) — 2026-12-19

Traces stay in each API process's memory (1 hour, 500 traces); no OpenTelemetry exporter is
installed and Grafana is not shipped. The Prometheus scrape mixes all workspaces' stage counts
(admin only). Job p95 and failed-job % need Redis and MinIO running; measured WER needs
approved transcript corrections; drift indicators need 40 calls. Summary/QA timing is not
measured because no language model was running.

## Failure and recovery (STEP_40) — 2026-12-19

Not tested on this computer, and why:
* Redis/MinIO restart and job republish: those services are not running here. The refusal
  during an outage was tested.
* A real GPU memory exhaustion: the driver's error was injected instead.
* WebRTC disconnects between two real browsers: tested at the transport layer with a test
  client only.

Not covered by the backup drill: the audio object store and MLflow artefacts.

No alert on retry rate. Recovery time was measured on a 2.3 MB database only, and no RTO/RPO
has been agreed.

## Docker Compose (STEP_41) — 2026-12-19

* **GPU worker image** (`--profile live`) not built or booted here. Its configuration is valid,
  and its lease was tested with the training image.
* **MinIO** uses `bitnamilegacy/minio` 2024-12-18 pinned by digest, because MinIO no longer
  serves public quay.io images. It will receive no updates.
* **Language model:** with the default settings no language model is reachable, so analyses end
  `failed` at summary/QA until `OLLAMA_BASE_URL` is set.
* **Building on this computer** needs the staged build context (OneDrive) and the antivirus
  root certificate at build time.
* **Local identities** come from a local key pair, for this computer only.
* **No TLS** between containers; every port is on loopback.

## End-to-end tests (STEP_42) — 2026-12-19

* **Six paths not covered end to end:**
  * a two-browser WebRTC call (STEP_44);
  * analysis with a real language model;
  * the GPU worker image;
  * Redis/MinIO restart and republish;
  * a real identity provider (JWKS);
  * clicking a coaching approval in the browser (proven through the API).
* **The preview has no model deployment or pending plan,** so Roll back and Approve plan are not
  clicked in the browser; both are proven through the API.
* **Visual baselines** must be re-approved (`--update`) after an intended UI change.
* `tests/frontend/dashboards.mjs` was not re-run (it writes into the STEP_23 evidence folder).
  Only a button name changed in it.

## Benchmarks (STEP_43) — 2026-12-19

* **No production-representative accuracy figure.**
  * WER: 3 French clips (32 words) and 5 unreviewed telephone calls.
  * DER: 2 clean media clips.
  * Emotion: 64 acted/media records.
* **Not available:**
  * WER on real telephone calls in Darija, Arabic or mixed speech;
  * real-call DER, role accuracy and emotion F1;
  * LLM output quality and groundedness;
  * model-vs-human QA agreement;
  * job completion with an LLM;
  * GPU co-residency.
* **Intake** spends about 1 s per upload importing modules the decoder never uses. The fix is
  recorded, not applied.
* **Live latency** comes from synthetic TTS speech; p99 equals the maximum (n < 100).

## Demo (STEP_44) — 2026-12-19

* **Live assistance misses matches at a natural speaking pace.** The search uses the last two
  customer sentences; an unrelated neighbour hides the relevant one (0 suggestions in 90 s).
* **Whisper invents short texts** on near-silence ("Sous-titres réalisés").
* **The demo is scripted:** synthetic voices, placeholder corrections and attestations. The
  `demo-calls` dataset must not be used for training.
* **No Darija in the demo,** and no continuous chain from upload to training without a language
  model.

## Final delivery (STEP_45) — 2026-12-20

The full list, with owners and next actions, is in
[FINAL_DELIVERY.md](../reports/FINAL_DELIVERY.md).

* **Darija is not usable:** 94.3 % word errors with the current model, 53.9 % with the best model
  tested.
* **No language model is included,** so an uploaded call ends in a clean error and stores no report.
* **Two high security risks are open:** names and addresses stay in transcripts; stored audio is not
  encrypted by the application.
* **Frontend tests are sensitive to load.** With parallel runs on battery and little free memory,
  1 to 9 of 90 exceeded their time limits. One process: 90 of 90.
* **The killed-worker test** needs the code on a fast disk: from the OneDrive folder the worker took
  23–25 s to start, above its 15 s limit.
* **Not checked again in STEP_45:** live call with GPU, alarms, backup restore, GPU worker image.
