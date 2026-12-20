# Project 28 implementation progress



**Current status — 2026-10-31:** STEP_26 is DONE — PASS WITH LIMITATIONS.

Next eligible: STEP_27, subject to its own prerequisites; not started.

STEP_01–STEP_26 completion and prototype/research limitations are documented in

their latest reports. Older dated attempts below remain historical.



## Earlier execution notes



Updated: 2026-10-28. STEP_01–STEP_11 are DONE; STEP_12 is DONE WITH LIMITATIONS;

STEP_13 is DONE WITH LIMITATIONS; STEP_14 is PARTIAL; STEP_15–STEP_45 remain NOT STARTED. Earlier entries preserve historical attempts.



STEP_14 (2026-10-28): **PARTIAL**. Added an opt-in local Community-1 adapter,

conservative speaker/timing alignment and nullable role metadata; default heuristic

behavior remains available, and neural mode bypasses the legacy audio-only cache.

Regenerated OpenAPI; 351 full-suite tests passed. Added real pyannote.metrics

scoring, a local evaluation CLI and synthetic overlap/role checks. No gated Community-1 model or

optional runtime is available; actual neural inference, reviewed role labels, DER

and channel-role wiring remain incomplete. STEP14 is still the next step.

See STEP14 report and evidence/step14-final-20261028/.



STEP_13 (2026-10-28): **DONE — PASS WITH LIMITATIONS**. Both models ran on

the same five non-commercial call previews. Source-reference WER/CER: Whisper

0.36511/0.26277; Qwen 0.26169/0.17939. Qwen ran locally on RTX 4060; Whisper

ran on CPU, so timing is not hardware-normalized. 339 full-suite and 38 dataset

tests passed. References are unverified, speaker separation is unknown, and

commercial use is not granted. Qwen is a provisional candidate; the production

default is unchanged. STEP14 is next for prerequisite review. See report section 17.



Historical STEP_12 partial entry (superseded by the completion entry below): metadata schema, permission-aware disjoint split planner, pinned lock,

source catalogue and Darija/French annotation guide implemented. 326 tests pass.

A user-selected public LibriSpeech intake has3 clips/24.625s, all permission and

human-label reviews pending; the planner refuses a real lock. No Darija/French gold

or approved corpus exists yet. STEP12 needs human review, source/version/retention

verification and a real locked split before STEP13's real benchmark. See the STEP12

report and evidence/step12-20261027T190603Z/. No training or commit/push.



STEP_12 completion (2026-10-28): **PASS WITH LIMITATIONS**. Nine CC0 French

Common Voice clips with published community-validation votes, 4 speaker pseudonyms,

36.408 seconds, and a locally hash-verified 4/2/3 split. Retain through 2026-11-28.

This is a small read-speech sample, not a representative call-center or Darija

benchmark; no independent listening or automatic retention enforcement was performed.

The pending LibriSpeech intake remains pending. STEP_13 is next for prerequisite

review; see STEP12 report section 14 and evidence/step12-reviewed-20261028/.



Latest STEP_11 correction audit (2026-10-27): **PASS WITH LIMITATIONS**.

Four confirmed groups corrected: remote-backed model alias rejection, local sync

HTTP cleanup, accurate/safe failure model IDs, and nonzero failed-benchmark status.

Eight new regressions;301 tests pass in50.93s; Ruff/mypy65 files pass. Cached7B/9B

both6/6 schema-valid; actual Docker CPU ASR/local-Qwen job finishes with report/PDF200

and two model receipts. Primary counts and prior evidence seals preserved. Real

IdP/production validation and immutable runtime model pinning remain limitations.

See STEP11 A–O appendix and evidence/step11-correction-20261027T091952Z/.

STEP12 remains eligible, NOT STARTED. No commit/push.



STEP_11: **DONE — PASS WITH LIMITATIONS**. Opt-in local Ollama/Qwen adapter,

JSON-schema/Pydantic validation, bounded retry/timeouts, safe model receipts and

additive authorized report metadata. 293 tests pass; mypy65 files/Ruff pass.

Cached 7B and 9B each6/6 schema-valid; observed p95 12.383s/33.146s under different

server contexts and CPU offload. Actual Docker CPU ASR → local Qwen → PG job finishes

with report/PDF200 and two model receipts; four primary reports preserved. No

training, model download, default-provider change or Ollama reconfiguration. Real

IdP/production load/immutable runtime digest remain limits. STEP12 not started.

See STEP11 report and evidence/step11-20261027T085643Z/. No commit/push.



Latest STEP_10 queue revalidation (2026-10-26): **PASS WITH LIMITATIONS**.

Four confirmed failure groups corrected: canonical tenant IDs, bounded numeric

configuration, retained attempt metrics, and Windows Redis health authentication.

275 tests pass; actual queued GPU sample finishes with report/PDF200 and stable

idempotency. Final CPU/GPU deployed source hashes match; Redis/PG/S3/app/API healthy.

No real IdP; final fresh base rebuild blocked by registry TLS, verified local image

source overlays deployed. See latest report A–O appendix and sealed evidence.

STEP_11 remains eligible, NOT STARTED; no commit or push.



GPU correction (2026-10-26): **PASS** for tiny Whisper CUDA/float16 and durable GPU

jobs. Dedicated GPU image fixes missing cuBLAS/cuDNN; CPU image unchanged.

260 tests pass in42.57s. Direct10s clip0.711s; full GPU job7.645s execution,

report/PDF200; local GPU worker running. IdP/other models/production load remain

unverified. See GPU_VERIFICATION.md and STEP10 correction appendix.



STEP_10: **DONE — PASS WITH LIMITATIONS**. Durable PG job/outbox, Redis/Dramatiq

CPU/GPU queue separation, private S3, idempotency/retry/cancel/recovery and atomic

report completion. **256 tests pass in43.84s**, including12 real-service worker

cases and actual killed-process recovery; mypy63 files/Ruff pass. Real Docker CPU

sample: upload202, queued/running/finished,8.054s execution, report/PDF200; duplicate

returns same job. Four primary reports preserved. IdP, actual GPU inference and

production load/retention remain unverified. See STEP10 report and

evidence/step10-20261026T142036Z/. STEP11 not started; no commit or push.



STEP_09 correction: **PASS WITH LIMITATIONS**. Four reproduced failure groups fixed;

244 tests pass in27.36s, strict mypy53 files/Ruff pass. See A–O correction appendix.



STEP_09: **DONE — PASS WITH LIMITATIONS**. Typed FastAPI factory/versioned routes,

RS256 verification, enabled database identity mapping, tenant/owner authorization,

bounded uploads, generated OpenAPI, safe errors and original analysis adapter.

**235 passed in 27.60s**, including **37 API cases**, strict mypy **52 files**,

Ruff/format/dependency checks pass. Actual loopback sample returns201 in38.21s,

38 segments, five authorized report reads/downloads200; measured health/list p95

1.070/9.423ms (100 requests each). Identity migration/recovery verified; final

Docker Gradio healthy and all four primary reports preserved. User has no OIDC

provider: default external access remains fail-closed; real-provider integration

is unverified. See STEP_09 report and evidence/step09-20261025T083345Z/.

STEP_10 is next; not executed. No commit, push or adjusted timestamp.



STEP_08: **DONE — PASS WITH LIMITATIONS**. PostgreSQL17.11/Alembic implemented;

193 tests pass in23.11s, independent upstream113 pass, strict mypy46 files passes.

Three original reports/three audit rows/one cache row imported with full legacy

field/ID parity; empty down and populated restore tested. App uses restricted

PostgreSQL role; original SQLite retained. Fresh Gradio analysis stored its fourth

report and31 segments. See STEP_08 report and evidence/step08-20261025T075147Z/.

No STEP_09 implementation, commit or push performed.



STEP_08 correction review (2026-10-25): **PASS WITH LIMITATIONS**. Reproduced three

failure groups in five new failing cases; corrected SQLite connection cleanup,

WAL/snapshot checksum consistency and runtime-role membership validation. Final

suite **198 passed in24.33s**; strict mypy/Ruff/hooks pass. Fresh isolated recovery

and exact primary snapshot replay pass; four live reports preserved. See the

STEP_08 A–O appendix and evidence/step08-correction-20261025T082228Z/.



Latest STEP_07 error correction (2026-10-25): **PASS for the requested repairs**;

**175 passed in21.23s**, full strict mypy passes39 files. Docker startup recovered

without deleting data; app/PostgreSQL healthy, authenticated SQL and fresh real

Gradio analysis/export pass. STEP_07 remains PASS WITH LIMITATIONS for its existing

product/privacy scope. STEP_08 is eligible. See the follow-up report and

`evidence/step07-error-fixes-20261025T073924Z/`. No advancement, commit or push.



Earlier STEP_07 failure revalidation: **PASS WITH LIMITATIONS**, **165 passed in

25.79s**. Corrected the wheel-verification isolation method; inherited full mypy

still fails, and Docker Desktop now fails startup on its secrets-engine socket.

Native cached-model app import and isolated installed service imports pass.

Restore Docker before STEP_08 database work. See the STEP_07 A–O appendix and

`evidence/step07-revalidation-20261025T073355Z/`. No advancement, commit or push.

Historical STEP_01 quality review and correction: **PASS WITH LIMITATIONS** on 2026-10-24. The prior

four diagnostic/test fixes remain recorded. This correction reproduced five failure

groups: two corrected (strict lint and formatting), three unresolved (full mypy,

native FFmpeg, editor launcher). STEP_01 suite at that capture: **125 passed in 17.97 s**.

Strict Ruff lint and formatting pass; low RAM and full typing debt remain explicit.



STEP_02 now has a fresh clean full clone, 87-file provenance and source review.

STEP_02 initial suite: **133 passed in 20.21 s** (including eight provenance tests). Clean

upstream suite: **113 passed in 10.70 s**. All STEP_02 acceptance gates pass; existing

application/native-tool limitations remain. The earlier preparation does not

automatically complete STEP_03–STEP_06. Supplied report templates remain unexecuted.



Latest STEP_02 quality review: **PASS WITH LIMITATIONS**; corrected the repository-

subdirectory output-boundary bypass. Review suite at that capture: **135 passed in 20.82 s**,

including **10 provenance tests**. Strict lint/format and new-code typing pass.



Latest failure revalidation: **135 passed in 21.26 s**, including **10 provenance

tests**. Both historical code/test defects reproduce only in isolated pre-fix

copies; their current corrections pass. No new active STEP_02 failures. The A–O

correction appendix and structured inventory preserve failures and limitations.



STEP_03: **PASS WITH LIMITATIONS**. Existing branch reused; local workflow/PR/label

conventions implemented. Current suite: **137 passed in 20.86 s**, including two

label configuration/consumer checks. Remote protections, label activation and

actual peer-account assignment remain unapplied/unverified. No push or commit.



STEP_04: PASS WITH LIMITATIONS; relocated environment repaired with all 127 versions

unchanged, safe diagnostics and installed hooks validated. 145 passed in 20.44s.

Selected hosted-provider credential is still missing at capture; STEP_06 remains

dependent on private user configuration. No model downloaded or production change.



STEP_05: PASS WITH LIMITATIONS. Sealed baseline: current 141 unit/security + four

integration cases pass; original 113 pass. Current lint/format pass; full mypy

FAILS in both trees with six initial errors before abort. Failure categories and

raw outputs retained. Real launch/credentials remain STEP_06 dependencies.



STEP_06: BLOCKED / FAIL. Real app attempt exited 1 before model/server startup:

selected OPENAI_API_KEY is missing. No screenshots/sample/export success claimed.

User will configure privately; resume STEP_06 afterward. STEP_07–STEP_15 have not

started and cannot advance on this failure.





Latest STEP_05 independent quality review (2026-10-24): **PASS WITH LIMITATIONS**.

Fresh full current suite **145 passed in 21.03 s**; clean upstream **113 passed in

10.40 s**. Ruff lint/format pass; original baseline seal verified. Full mypy still

fails identically in both trees. STEP_06 selected credential remains missing;

BLOCKED / FAIL is unchanged. Report section 14 links fresh, separate evidence.



DONE means this step's acceptance gates passed; it does not mean all workstation

readiness issues or pre-existing static-analysis failures have been resolved.



| Step | Title | Status | Report / handoff |

|---|---|---|---|

| 01 | Verify Windows, Docker and GPU environment | DONE | [Report](STEP_01_verify_windows_docker_and_gpu_environment_REPORT.md) |

| 02 | Clone and fingerprint upstream repository | DONE | [Report](STEP_02_clone_and_fingerprint_upstream_repository_REPORT.md) |

| 03 | Establish branching and collaboration conventions | DONE | [Report](STEP_03_establish_branching_and_collaboration_conventions_REPORT.md) |

| 04 | Install dependencies and configure secrets safely | DONE | [Report](STEP_04_install_dependencies_and_configure_secrets_safely_REPORT.md) |

| 05 | Run original tests and static checks | DONE | [Report](STEP_05_run_original_tests_and_static_checks_REPORT.md) |

| 06 | Launch the original Gradio app and create baseline report | DONE | [Report](STEP_06_launch_the_original_gradio_app_and_create_baseline_repo_REPORT.md) — section16, PASS WITH LIMITATIONS |

| 07 | Define modular target structure and compatibility layer | DONE | [Report](STEP_07_define_modular_target_structure_and_compatibility_layer_REPORT.md) — PASS WITH LIMITATIONS |

| 08 | Migrate SQLite persistence to PostgreSQL with Alembic | DONE | [Report](STEP_08_migrate_sqlite_persistence_to_postgresql_with_alembic_REPORT.md) — PASS WITH LIMITATIONS; all three acceptance gates pass |

| 09 | Create typed FastAPI endpoints and auth boundaries | DONE WITH LIMITATIONS | [Report](STEP_09_create_typed_fastapi_endpoints_and_auth_boundaries_REPORT.md) — see current decision and retained limitations |

| 10 | Build durable Redis background processing | DONE WITH LIMITATIONS | [Report](STEP_10_build_durable_redis_background_processing_REPORT.md) — see current decision and retained limitations |

| 11 | Integrate Qwen through a safe model-provider adapter | DONE WITH LIMITATIONS | [Report](STEP_11_integrate_qwen_through_a_safe_model_provider_adapter_REPORT.md) — see current decision and retained limitations |

| 12 | Inventory datasets and build permission-aware splits | DONE WITH LIMITATIONS | [Report](STEP_12_inventory_datasets_and_build_permission_aware_splits_REPORT.md) — see current decision and retained limitations |

| 13 | Benchmark Whisper against Qwen3-ASR | DONE WITH LIMITATIONS | [Report](STEP_13_benchmark_whisper_against_qwen3_asr_REPORT.md) — see current decision and retained limitations |

| 14 | Integrate neural diarization and role attribution | DONE WITH LIMITATIONS | [Report](STEP_14_integrate_neural_diarization_and_role_attribution_REPORT.md) — see current decision and retained limitations |

| 15 | Harden audio preprocessing, VAD and segmentation | DONE WITH LIMITATIONS | [Report](STEP_15_harden_audio_preprocessing_vad_and_segmentation_REPORT.md) — see current decision and retained limitations |

| 16 | Extend LangGraph with typed analysis nodes | DONE WITH LIMITATIONS | [Report](STEP_16_extend_langgraph_with_typed_analysis_nodes_REPORT.md) — see current decision and retained limitations |

| 17 | Create controlled company knowledge ingestion | DONE WITH LIMITATIONS | [Report](STEP_17_create_controlled_company_knowledge_ingestion_REPORT.md) — see current decision and retained limitations |

| 18 | Ground QA and recommendations in RAG | DONE WITH LIMITATIONS | [Report](STEP_18_ground_qa_and_recommendations_in_rag_REPORT.md) — see current decision and retained limitations |

| 19 | Integrate acoustic emotion classification baseline | DONE WITH LIMITATIONS | [Report](STEP_19_integrate_acoustic_emotion_classification_baseline_REPORT.md) — see current decision and retained limitations |

| 20 | Benchmark emotion model and assess transfer bias | DONE WITH LIMITATIONS | [Report](STEP_20_benchmark_emotion_model_and_assess_transfer_bias_REPORT.md) — see current decision and retained limitations |

| 21 | Collect reviewed emotion labels without contaminating data | DONE WITH LIMITATIONS | [Report](STEP_21_collect_reviewed_emotion_labels_without_contaminating_d_REPORT.md) — see current decision and retained limitations |

| 22 | Initialize React Vite TypeScript frontend | DONE WITH LIMITATIONS | [Report](STEP_22_initialize_react_vite_typescript_frontend_REPORT.md) — see current decision and retained limitations |

| 23 | Build dashboards for calls, live and model lab | DONE WITH LIMITATIONS | [Report](STEP_23_build_dashboards_for_calls_live_and_model_lab_REPORT.md) - read-only integrated research UI; retained live/training/data limits |

| 24 | Build timestamped human transcript and QA review | DONE WITH LIMITATIONS | [Report](STEP_24_build_timestamped_human_transcript_and_qa_review_REPORT.md) - independent approval, immutable predictions, concurrent-edit protection and permissioned export; synthetic validation only |

| 25 | Create real browser-to-browser audio and secure transport | DONE WITH LIMITATIONS | [Report](STEP_25_create_real_browser_to_browser_audio_and_secure_transpo_REPORT.md) - actual WebRTC, consent-gated local ASR, cleanup and fresh-room reconnect; single-worker local prototype |

| 26 | Implement stabilized incremental ASR with partial revisions | DONE — PASS WITH LIMITATIONS | [Report](STEP_26_implement_stabilized_incremental_asr_with_partial_revis_REPORT.md); local chunked adapter, synthetic load evidence; real multilingual call quality remains unvalidated |

| 27 | Add grounded real-time agent assistance | NOT STARTED | Await preceding step and explicit review |

| 28 | Measure live end-to-end latency and GPU limits | NOT STARTED | Await preceding step and explicit review |

| 29 | Aggregate accurate agent/team operational analytics | NOT STARTED | Await preceding step and explicit review |

| 30 | Generate evidence-grounded multi-call coaching | NOT STARTED | Await preceding step and explicit review |

| 31 | Evaluate coaching quality and intervention usefulness | NOT STARTED | Await preceding step and explicit review |

| 32 | Implement active learning sample prioritization | NOT STARTED | Await preceding step and explicit review |

| 33 | Version permission-checked audio datasets with DVC | NOT STARTED | Await preceding step and explicit review |

| 34 | Fine-tune ASR candidate using PyTorch and evaluate | NOT STARTED | Await preceding step and explicit review |

| 35 | Track experiments and models with MLflow | NOT STARTED | Await preceding step and explicit review |

| 36 | Approve, canary deploy and rollback a model | NOT STARTED | Await preceding step and explicit review |

| 37 | Prepare learning interfaces for other neural networks | NOT STARTED | Await preceding step and explicit review |

| 38 | Complete authentication, privacy and security threat model | NOT STARTED | Await preceding step and explicit review |

| 39 | Introduce traces, metrics and privacy-safe monitoring | NOT STARTED | Await preceding step and explicit review |

| 40 | Test failure modes and data recovery | NOT STARTED | Await preceding step and explicit review |

| 41 | Package a reproducible Docker Compose environment | NOT STARTED | Await preceding step and explicit review |

| 42 | Run full end-to-end functional/security tests | NOT STARTED | Await preceding step and explicit review |

| 43 | Publish reproducible technical and ML benchmarks | NOT STARTED | Await preceding step and explicit review |

| 44 | Demonstrate both live intelligence and neural improvement | NOT STARTED | Await preceding step and explicit review |

| 45 | Deliver code, reproducibility and final handover | NOT STARTED | Await preceding step and explicit review |



STEP_04 requested re-execution (2026-10-24): **PASS WITH LIMITATIONS**. Existing

installation retained: 127 compatible distributions, 21 matching direct/dev pins,

12 setup/integration cases passed in 0.98 s; four hooks and new-script typing pass.

Private .env and source preserved. Fresh evidence linked in STEP_04 section 14.

STEP_05 is already done; STEP_06 remains blocked by provider configuration.



STEP_04 subsequent quality audit: **PASS WITH LIMITATIONS**; fresh 12 setup and

integration tests passed in 0.97 s, script typing/source-key/whitespace checks pass.

Report section 15 maps all ten review requirements to evidence. STEP_06 stays blocked.





Requested STEP_05 re-execution: **DONE — PASS WITH LIMITATIONS**. Fresh current

145 passed in 20.91 s; upstream 113 passed in 10.27 s. Current Ruff passes;

full mypy failure remains inherited in both trees. Separate sealed evidence in

STEP_05 section 15. STEP_06 stays BLOCKED / FAIL; no further step executed.



STEP_05 latest execution quality review: **PASS WITH LIMITATIONS**. Verified all

three evidence digests, raw 145/113 pass results, expected static failures and report

links against current Git state; no code fix required. See report section 16.

STEP_06 remains BLOCKED / FAIL; no advancement.





STEP_06 requested resumption: **BLOCKED / FAIL**. Fresh actual load_config exits 1

for missing OPENAI_API_KEY; four integrations pass in 0.94 s. Private .env preserved,

21 pins match. No new full launch/model/browser/sample/export success claimed.

See STEP_06 section 14; STEP_07 remains ineligible.



STEP_06 latest attempt quality review: **FAIL / BLOCKED**. Report section 15 maps

all ten review checks. Raw missing-key failure and four integration passes verified;

credential still absent, real demo/UI/exports unvalidated. No code fix or advancement.





STEP_07 prerequisite quality audit: **FAIL / BLOCKED**, implementation not started.

Report section 14 verifies all ten review areas; no adapter/compatibility tests or

UI migration implemented. STEP_06 FAIL persists; STEP_08 is ineligible.





STEP_08 quality review: **FAIL / BLOCKED**. Section 14 verifies raw two-test SQLite

result and unchanged database source; migration/import/recovery remain unimplemented.

No new source defect or advancement. Resume STEP_06, then STEP_07 before STEP_08.





STEP_09 quality review: **FAIL / BLOCKED**. Report section 14 verifies unmet

API/schema/auth/adapter gates, absent paths and matching prerequisite evidence.

No API tests executed, no code defect fixed, no advancement. Resume STEP_06 first.





STEP_10 quality review: **FAIL / BLOCKED**. Report section 14 verifies unmet

job-ID/idempotency/persisted-failure gates and absent worker/API/schema paths.

No worker tests executed, no code fix or advancement. Resume STEP_06 first.



Latest outcome: STEP_06 DONE / PASS WITH LIMITATIONS. User-authorized private Groq

configuration works; unavailable-model override, av18.1 compatibility, UUID prompts

and UTF-8 export corrections validated. 150 tests pass in20.57s. Real sample UI

completes; JSON/PDF endpoints200, history/observability observed. Full typing and

baseline privacy/UI/metrics limitations remain. STEP_07 now eligible; not executed.



Operational Docker request (2026-10-24): project28-app-1 and project28-postgres-1

are healthy; UI on127.0.0.1:7861, PostgreSQL on127.0.0.1:5433. Authenticated

PostgreSQL transaction and three existing Ollama model generations pass; Ollama

started without reconfiguration. 19 focused tests pass in1.25s, strict lint/format

and new-script typing pass. See ../environment/docker-local.md and sealed evidence.

App remains SQLite/Groq; no STEP_08 migration or STEP_11 adapter claimed complete.





STEP_06 requested Docker re-execution: **DONE — PASS WITH LIMITATIONS**. Real

bundled sample, summary/QA, client downloads, input rejection, history/dashboard

validated;152 tests pass in21.58s,strict Ruff passes. Full mypy remains inherited

FAIL. See STEP_06 section17 and separate sealed evidence. STEP_07 remains next.



STEP_07 completed: shared service/contracts, internal API adapter, preserved Gradio,

explicit packaging and import map.165 tests pass in22.10s; targeted typing/Ruff,

wheel import, guarded imports, Docker app import and real analysis pass. Full mypy

remains inherited FAIL. STEP_08 is next; no migration/API/auth/worker claimed done.





STEP_14 local GPU follow-up (2026-10-28): **PARTIAL**. Real offline Community-1 inference and DER/overlap scoring succeeded on two annotated VoxConverse media clips; 14 focused tests and Ruff passed. Verified call-center roles and end-to-end channel-role mapping remain missing, so role error is unmeasured and STEP_15 is not yet eligible. See STEP_14 report section 16.





STEP_14 channel-role follow-up: **PARTIAL**. Programmatic transcription now accepts explicit trusted stereo roles, with real GPU validation on a controlled four-speaker stereo mix. Focused tests 16 passed; broader suite 288 passed and 67 skipped. Graph/API metadata propagation and role error on a reviewed two-speaker call remain open. STEP_15 remains blocked. See report section 17.





STEP_14 final prototype decision: **DONE — PASS WITH LIMITATIONS**. Explicit trusted channel mappings flow through the programmatic service and graph; two constructed annotated two-speaker fixtures yielded role error 1.738% (weighted), with substantial DER on one fixture. Original-audio DER and overlap results, dataset limitations and real-call role accuracy remaining unmeasured are in report section 18. 32 focused tests passed; broader suite 290 passed and 67 skipped. STEP_15 is next, subject to its prerequisites.





STEP_15: **DONE — PASS WITH LIMITATIONS**. Four generated codecs decoded, stereo and sample-coordinate timing tested, optional local FFmpeg/Silero chunk ASR executed, and clean/noisy denoising compared. Final focused suite 41 passed; earlier broader suite 299 passed and 67 skipped. Representative call-center VAD/WER, streaming and decoder isolation remain open. See STEP_15 report. STEP_16 is next subject to prerequisites.





STEP_15 correction: fixed declared WAV frame truncation, added short-decode guard for optional compressed processing, and implemented channel-specific VAD/transcription for segmented mode. Actual local anti-phase Silero/Whisper checks passed; service-configured regression 371 passed. Remaining default-path stereo, streaming, decoder isolation and representative benchmark limitations are recorded in STEP_15 section 14.





STEP_15 follow-up: long segmented audio is decoded in bounded windows and severe stereo phase cancellation triggers the channel-aware path by default unless explicitly overridden. Five-call non-commercial paired evaluation completed (baseline WER 32.12%, segmented 33.44% against unverified source transcripts); the ordinary path remains default because this comparison showed no general quality benefit. Full isolated-service suite 374 passed. Decoder isolation, representative reviewed evaluation, partial cancellation and trusted role provenance remain open; see report section 15.





STEP_15 follow-up: one-second local phase-cancellation screening and float-WAV compatibility added. Three AppTek human-transcribed role-play calls evaluated; baseline WER 30.72%, segmented 30.81%, VAD missed 2.106/775.38 reference speech seconds. One-call denoising WER experiment and its limits documented. Final service-configured suite 376 passed. Decoder isolation, chunk-boundary reconciliation and verified real-call role/accuracy remain open. See report section 16.





STEP_15 intake hardening: bounded, timed decoder subprocess preflight now runs before accepted media persistence. Full service regression 378 passed; final worker/intake checks 3 passed. This is process containment, not an OS sandbox. The request to remove every limitation remains incomplete; see report section 17.





STEP_15 additional hardening: decoder Job Object memory/CPU/process limits tested on Windows; overlap context with word timestamp ownership and optional expected input digest added. Full suite 382 passed before final optional digest change; final checksum/intake/state checks 23 passed. Full security sandbox and representative generalization/role provenance remain open. See report section 18.





STEP_15 bounded remediation cycle: optional host Docker decoder preflight now enforces pinned image, no network/mounts, read-only root, unprivileged user and resource caps; a real WAV passed locally. Full suite 384 passed; final decoder suite 7 passed. Deployed end-to-end isolation and representative source/provenance validation remain open. See report section 19.





STEP_16: PARTIAL. Added typed, conservative timestamped evidence after redaction; 7 focused tests passed. Intent/resolution nodes, review routing/events and security validation remain incomplete. Do not advance to STEP_17.





STEP_16 completed: DONE — PASS WITH LIMITATIONS. Typed evidence/intent/resolution/review nodes, deterministic supervisor routing, additive report contract and application tracing guard implemented. Full suite 389 passed; final graph checks 5 passed. Lexical inference and privacy/evaluation limits recorded in the report. STEP_17 is next subject to prerequisites.





STEP_17 (2026-10-29): **DONE — PASS WITH LIMITATIONS** for trusted internal knowledge ingestion. BGE-M3 checkpoint verified, actual offline CPU embeddings indexed in isolated PostgreSQL pgvector 0.8.7; synthetic Recall@1 2/2, encoding 2.4646073s, insertion 0.1896453s, total relation allocation 204800 bytes including prior test rows. Tenant/role exclusion, updates, citations and deletion tested. Full service-configured suite 399 passed, 1 warning; final knowledge suite 9 passed; Ruff/mypy passed. No HTTP approval workflow, production migration/RLS, archive or erasure job; no representative corpus benchmark. See STEP_17 report. STEP_18 next subject to prerequisites; not started.



STEP_18: PARTIAL (2026-10-29). Added preliminary extractive citation checker and one focused test; integration, effective dates, adversarial tests and benchmarking remain. Do not advance to STEP_19. See STEP_18 report.



STEP_18 completed (2026-10-29): **DONE — PASS WITH LIMITATIONS**, integrated extractive policy evidence in graph, QA and reports; effective dates and scoped SQL retrieval; missing/conflicting/known malicious evidence abstains; no document tool dispatch. Full suite 401 passed before final contract additions; final full run found only stale OpenAPI (401 passed/1 failed), regenerated specification and reran affected tests successfully (see final-affected.txt). Knowledge suite 12 passed, mypy seven files and Ruff passed. Four-case synthetic benchmark: 1/1 exact supported quote, three abstentions, zero unsupported passages. No representative semantic compliance/recall claim. STEP_19 next subject to prerequisites. See STEP_18 report and saved limitations.



STEP_19 (2026-10-29): **DONE — PASS WITH LIMITATIONS** for optional local acoustic emotion baseline. Pinned English SUPERB Wav2Vec2 checkpoint downloaded with explicit authorization and hash verified. Typed timestamp/probability/Unknown outputs integrate into batch reports; disabled by default; no automatic QA/HR score changes. Actual CPU inference on a generated two-second tone: model load/hash 14.8874795s, stage 0.2820366s, peak process working set 875503616 bytes, unknown 0/1. This is not speech accuracy evidence. Full service-configured regression **417 passed, 1 warning in 56.23s**, Ruff/format and mypy passed. No training, macro F1, calibration or representative transfer claim. STEP_20 next subject to permissioned reviewed-data prerequisites; not started. See STEP_19 report and updated limitations.



STEP_20 (2026-10-29): **DONE — PASS WITH LIMITATIONS for research evaluation; production emotion labels NO-GO**. Reproducible macro-F1/per-class/confusion/calibration/slice evaluator and source-validated local benchmark implemented. Public bounded intake: 16 CREMA-D acted-English and 16 MDER-MA Darija media clips, no real telephone corpus identified. Actual CPU scoring 64 clean/noisy predictions; clean raw macro F1 0.267857 English acted / 0.335852 Darija media, ECE 0.592812 / 0.434244. Operational Darija coverage 0%; no threshold tuning or training. Language/accent causal gaps and French/real-call performance unmeasured. Source/license/label provenance and NO-GO criteria saved. Optional scikit-learn extra and missing ML wheel packaging corrected/verified. Final full service suite **427 passed, 1 warning** after restarting stopped isolated knowledge test DB; initial failures retained. Ruff/format and eight-file mypy pass. STEP_21 next subject to permissions/reviewer prerequisites; not started.



STEP_21 (2026-10-29): **DONE — PASS WITH LIMITATIONS** for authenticated local emotion feedback capture. Added React/TypeScript green-neutral annotation UI with original/correction separation, local source checksum/playback and explicit confirmation; tenant-scoped APIs, immutable inference snapshots, dual-review/adjudication, separate training consent, live revocable manifest and test-partition key reservations. PostgreSQL migration 0004_emotion applied only to isolated test DB. Final full suite **437 passed, 1 warning in 76.33s** after correcting readiness revision and preserving legacy call kwargs; initial failures retained. Focused API suite ten passed. Actual browser flow used signed synthetic identities and generated audio: source mismatch refused, correction verified then revoked, permission form separate; no overflow across eight states and zero axe findings across desktop/tablet/mobile. No real human corpus or model training claimed. Production emotion NO-GO and rollout limitations remain. STEP_22 next subject to prerequisites; not started. See STEP_21 report and emotion-review runbook.





STEP_22 (2026-10-31): **DONE — PASS WITH LIMITATIONS**. Separate approved-style

application shell at /workspace/, preserving /review-ui/ and Gradio. Strict types,

seven navigation destinations, six protected placeholders, server-verified memory-only

access, generated Health/Identity DTOs, TanStack Query, Tailwind tokens and frontend

CI added. Final 17 frontend tests; 453 backend passed / 2 unrelated pgvector skips;

17 browser assertions, seven axe audits with zero violations, ten shell screenshots.

Actual build 3.719s; no production OIDC/PKCE deployment, feature dashboards, training

or automatic model promotion. STEP_23 next eligible; not executed. See STEP_22 report.





STEP_23 (2026-10-31): **DONE - PASS WITH LIMITATIONS**. Nine integrated capability

views; five stored-record KPIs, scoped UTC trends/languages, calls filters/sort,

local waveform/transcript/captions and timestamp citations, QA/compliance, saved

policy/action evidence, synthetic-only emotion, admin registry/report receipts and

authorized batch-job monitoring. No browser-live transport, training/promotion or

company-wide knowledge HTTP search. Standalone generated validators avoid browser

dynamic code compilation. Final 27 frontend tests; 458 backend passed, 2 pgvector

skips; 13 browser assertions, 17 screenshots, 16 axe audits, zero page errors or

violations. STEP_24 next eligible, not executed. See STEP_23 report.





STEP_24 (2026-10-31): **DONE — PASS WITH LIMITATIONS**. Added timestamped

transcript/speaker/uncertainty correction and separately justified audio-backed QA

overrides. Authenticated independent approval, revision conflict protection,

immutable original snapshots, audit history, current permissioned annotation

export and erasure are implemented. Full backend: 484 passed, 2 unrelated pgvector

tests skipped; frontend: 32 passed; strict checks/builds pass. Production-build

Chrome: 9 review scenarios / 14 screenshots / 14 zero-violation axe scans; existing

workspace: 13 scenarios / 9 views / 17 screenshots / 16 zero-violation axe scans.

Synthetic approval exported two fixture segments, then revocation excluded them;

no real verified labels, model training or accuracy improvement claimed. Only

isolated databases migrated to 0005_call_review. STEP_25 next eligible, not started.

See STEP_24 report and CURRENT_LIMITATIONS.md.



STEP_25 (2026-10-31): **DONE — PASS WITH LIMITATIONS**. Real authenticated
browser-to-browser WebRTC/DTLS/Opus, explicit microphone/analysis consent, one-use
socket tickets, bounded HTTP PCM capture, offline CPU ASR and typed socket events
implemented. End/disconnect/navigation clears rooms, tickets, buffers and tracks;
reconnect requires a new room and fresh consent. Full backend: 505 passed, two
existing pgvector skips; frontend: 36 passed; strict checks and both builds pass.
Live Chrome: seven scenarios, 11 screenshots/zero-violation axe scans; existing
workspace: 13 scenarios, nine views, 17 screenshots/16 zero-violation scans.
Synthetic-only local media evidence: 597 received/zero lost packets, ten accepted
PCM frames, two participant ASR events delivered to both browsers, one successful
fresh-room reconnect. No physical caller, remote TLS/NAT/telephony, production
capacity, stabilized incremental ASR or model improvement claim. STEP_26 next
eligible, not started. See STEP_25 report and persistent limitations.


## STEP_26 execution — 2026-10-31

DONE — PASS WITH LIMITATIONS. Implemented speech-boundary windows, overlapping
word ownership, versioned provisional/final rows, participant-scoped finalization
and one bounded decoder retry. Backend: 522 passed, two unrelated pgvector skips;
frontend: 43 passed; strict checks and both builds passed. Live browser: seven
compound scenarios, 12 screenshots and 12 accessibility scans without violations.
Existing workspace regression: 13 scenarios, nine views, 17 screenshots and
16 scans without violations. Paced synthetic 1/2/4-source runs accepted all
12/24/48 frames with no analysis pauses; four-source final-event p95 was
1367.1729 ms (five final events). These short local tests do not establish
real-world capacity or multilingual accuracy. See the STEP_26 report and
evidence/step26-20261031. STEP_27 is next eligible for prerequisite review only.
Commit scheduling remains pending exact agreed dates; no timestamps were adjusted.

## STEP_27 execution — 2026-11-17

DONE — PASS WITH LIMITATIONS. Added opt-in, agent-private grounded suggestions during
consented live calls: final rows of the other participant only, LangGraph screen →
relevance-gated RAG → extractive (or optional local Qwen) draft → safety guard →
abstain. No send path exists; rate limit, single flight and cancellation are enforced.
Executed on a new machine (Python 3.11 venv and portable Node under `.local/`, isolated
pgvector container). STEP_27 suite: 30 passed; focused live/streaming/RAG/API/security:
194 passed; full backend 541 passed, 27 environmental failures (15 Redis/MinIO absent,
12 also failing on unmodified HEAD), 12 skips; strict mypy and Ruff pass; frontend 50
passed, lint/types/contract/builds pass. Chrome: 7 scenarios, 12 screenshots, 12 axe
scans with 0 violations. Synthetic benchmark (lexical test-double embeddings, extractive
drafter, real pgvector): citation correctness 10/10, abstention 8/8, unsafe drafts
blocked 8/8, broker p95 17.95 ms (n=100). Helpfulness, Qwen latency and BGE-M3 quality
not measured. See the STEP_27 report. STEP_28 next eligible, not started.

## STEP_28 execution — 2026-11-18

DONE — PASS WITH LIMITATIONS. Added 11-stage live latency instrumentation (p50/p95/p99,
OpenTelemetry API spans, server emit timestamps), nvidia-smi VRAM and process RAM sampling,
a prioritised degradation ladder with real CUDA OOM handling (CPU fallback retries the same
window; no session state changes), native Windows CUDA DLL registration, optional
`LIVE_ASR_LANGUAGE`, operator-only `/live/latency` and restore routes, and a collapsed
developer latency panel. 16 reproducible scenarios on an RTX 3050 4 GB laptop with
Whisper Tiny/Small: Small CUDA with the language pinned had stable ASR p95 595 ms,
speech-end to final p95 1.41 s and to suggestion 1.43 s, and sustained 4 streams
(128/128 frames, p95 3.0 s); with auto-detection p95 rose to 4.07 s and only 2 streams
held. Small on CPU could not sustain one stream. A real OOM moved ASR to CPU with 0 failed
rows but 147.9 s p95. Tests: 21 performance, 215 focused backend, 53 frontend; full
backend 561 passed with the same 27 environmental failures as STEP_27; Chrome: 4 scenarios,
4 screenshots, 0 axe violations. Qwen/BGE-M3/emotion GPU co-residency not measured.
STEP_29 next eligible, not started.

## STEP_29 execution — 2026-12-04

DONE — PASS WITH LIMITATIONS. Added operational analytics with a documented metric
catalogue (17 metrics, explicit grain, numerator, denominator and AI-estimate vs
human-verified source), PostgreSQL FILTER aggregations over one row per call, migration
0006 (users.team plus five indexes), a reviewer-verified resolution outcome that counts only
after independent approval, role-aware /analytics/summary and /analytics/calls drill-down,
and an Operations analytics page. Windows Smart App Control began blocking unsigned Python
DLLs (xxhash), so backend tests ran in a new Linux test runner (infrastructure/test-runner).
Tests: 7 analytics plus 27 review in PostgreSQL; full Linux backend 565 passed with only
environmental failures (Redis/MinIO, scikit-learn, git); frontend 57; Chrome 5 scenarios,
7 screenshots, 0 axe violations. At 20,000 synthetic calls the API total equals SQL
(19,944); p95 160 ms (30 days), 1.30 s (365 days), 85 ms agent scope after fixing two
quadratic IN-subquery plans. STEP_30 next eligible, not started.

## STEP_30 execution — 2026-12-04

DONE — PASS WITH LIMITATIONS. Added evidence-grounded multi-call coaching: pattern
aggregation over approved, train-partition review snapshots (>=3 calls and >=50% of the
period), a deterministic template drafter plus an optional local-LLM structured-output
drafter with few-shot examples, a grounding filter (pattern, citation, support, emotion,
injection, duplicate rules) with support-capped confidence and explicit abstention, migration
0007 (coaching_plans with frozen evidence and coaching_plan_events append-only, RLS), a
supervisor edit/approve/reject workflow with rationale and audit, agent-private read access to
approved plans only, and a Coaching page. Emotion is absent from coaching inputs by
construction. Tests: 17 coaching in PostgreSQL; full Linux backend 582 passed with the same
environmental failures as STEP_29; frontend 62; Chrome 5 scenarios, 7 screenshots, 0 axe
violations. Benchmark (12 labelled synthetic agents): template 100% support; scripted
adversarial drafter 20% support with accepted precision/recall 1.0. Real-LLM drafting and
human approval/review time not measured. STEP_31 next eligible.

## STEP_31 execution — 2026-12-14

DONE — PASS WITH LIMITATIONS. Added a coaching-quality evaluation: a five-criterion reviewer
rubric (evidence support, relevance, safe wording, actionability, specificity) with anchored
scores, claim counts, coded reasons and consistency rules that force unsupported or unsafe
text to be rejected; an 8-item reference example set; migration 0008 (append-only
coaching_eval_items and coaching_eval_reviews, RLS); blinded sampling of STEP_30 plan themes
against the baseline per-call QA follow-up; exactly two independent reviews per item under an
advisory lock; acceptance, factual support, unsupported-claim counts, Cohen's and
quadratic-weighted kappa with bootstrap intervals, disagreement reasons and mandatory
non-causal caveats; a flag that blocks plan approval (409) when reviewers reject a theme as
unsupported; hypothesis labels on draft themes; and a Coaching quality review page. Tests:
coaching plus API 75 in PostgreSQL; full Linux backend 603 passed with the same environmental
failures as STEP_30; frontend 67; Chrome 6 scenarios, 7 screenshots, 0 axe violations. All
double reviews are scripted (browser run: baseline 25% vs grounded 66.7% acceptance, kappa
0.31 over 11 pairs); human reviewer quality and workforce impact are not measured.
STEP_32 next eligible.

## STEP_32 execution — 2026-12-14

DONE — PASS WITH LIMITATIONS. Added active-learning sample prioritisation: a deterministic
selector (duration-weighted least-confidence or entropy uncertainty, ASR disagreement,
language coverage and hashed-feature novelty) with exact-duplicate collapsing, a
near-duplicate guard, per-agent (34%) and per-language (50%) caps, a reviewer-hour budget,
plain-language reasons and a seeded random baseline; migration 0009 (append-only
training_permissions, RLS) with admin-recorded grants and revocations; exclusion before
scoring of calls without permission, revoked, on legal hold or bound to the evaluation
partition; GET /active-learning/queue and POST /active-learning/permissions; and an
Annotation priorities page linked from Model lab. Tests: active learning plus API 51 in
PostgreSQL; full Linux backend 617 passed with the same environmental
failures as STEP_31; frontend 71; Chrome 6 scenarios, 5 screenshots, 0 axe
violations. Synthetic benchmark (400 calls, 8 reviewer hours, 200 random runs): 355.4 true
errors per reviewer hour vs random 162.6 when confidence is informative, 252.9 vs 168.1 when
it is not (the latter gain comes from the language signal); duplicate fraction 0. WER gain
per labelled hour and human review time are not measured. STEP_33 next eligible.

## STEP_33 execution — 2026-12-16

DONE — PASS WITH LIMITATIONS. Added versioned, permission-checked training datasets: metadata
snapshots (hashes and references, never audio or text) with a rights filter that counts each
exclusion, stable splits by speaker and call, a dataset hash verified on load, a gate to run
before training and a list of versions touched by a revocation; Parquet storage; a DVC
pipeline on synthetic metadata with a private local store; migration 0010 (append-only
dataset_versions, RLS); GET /training-records, POST and GET /dataset-versions; and a dataset
table in Model lab. Tests: datasets, active learning and API 75 in PostgreSQL; full Linux
backend 641 passed with the same environmental failures as STEP_32; frontend 74; Chrome 3
scenarios, 4 screenshots, 0 axe violations. Synthetic versions: 51 then 48 samples after
revoking 3, leakage 0. Real data: 0 permitted samples, because the Common Voice retention
ended on 2026-11-28. The native TypeScript compiler is missing on this host (probably
quarantined by Norton, not confirmed); types were checked with TypeScript 6.0.3. STEP_34 next
eligible; it needs the owner's decision on training data and on installing PyTorch.

## STEP_34 execution — 2026-12-17

DONE — PASS WITH LIMITATIONS. First real neural training in the project: a Whisper small
(Darija) checkpoint fine-tuned with PyTorch 2.14.1 on an RTX 3050 (4 GB). Memory measured first
(1,470 / 1,810 / 3,022 MiB for 2 layers, 4 layers, whole decoder); 12 optimizer steps on 4
permitted French clips; peak 1,628 MiB; loss 1.609 to 1.192 on validation. Frozen test
unchanged: 5 errors on 32 words before and after (WER 15.6%), no change on synthetic French and
English replay. Recommendation recorded: do not promote. An interrupted and resumed run gave
bit-identical weights. A full disk had truncated a checkpoint, so training now checks free space
and skips incomplete checkpoints. Training runs are listed in Model lab (GET /training-runs).
Tests: training and evaluation 18 on GPU image; full Linux backend 661 passed with the same
environmental failures as STEP_33; frontend 77; Chrome 4 views, 0 axe violations. STEP_35 next.

## STEP_35 execution — 2026-12-17

DONE — PASS WITH LIMITATIONS. Added a private MLflow 3.17.2 server (loopback, login required on
every route except /health, non-root, read-only container) and a registration command that checks
the evaluated hash, refuses unsafe file formats, uploads, downloads again and verifies before
setting the candidate alias. The real STEP_34 run is logged (17 settings, 32 measurements, 967 MB
of weights verified) and linked to the platform; Model lab shows an experiment table and a
registry card. Provenance 5 of 5 facts; evaluation completeness 3 of 5 slices. Tests: MLflow 5;
full Linux backend 661 passed with the same environmental failures; frontend 79; Chrome 4 views,
0 axe violations. Nothing is deployed. STEP_36 next.

## STEP_36 execution — 2026-12-18

DONE — PASS WITH LIMITATIONS. Added eight release criteria, a decision state machine
(candidate, evaluated, approved, shadow, canary, deployed, retired, rejected) with an
administrator approval that the training requester cannot give, an append-only
`model_decisions` table (migration 0011), and serving rules (hash check, health check, shadow,
canary with fallback, rollback). Real GPU check: 0 errors on 19 clips for both models, p95 0.76
vs 0.81 s, 1,190 MiB, rollback 38.6 s restoring the exact previous hash. The real STEP_34
candidate fails 2 criteria with 1 not measured and was rejected; the full path was shown with a
labelled synthetic candidate. Tests: deployment 8 on PostgreSQL, criteria and serving 17; full
backend 669 passed with the same environmental failures; frontend 82; Chrome 6 views, 0 axe
violations. The faster-whisper worker is not connected yet. STEP_37 next.

## STEP_37 execution — 2026-12-18

DONE — PASS WITH LIMITATIONS. One contract per model family (speech recognition, speaker
separation, emotion, QA scoring) with label source, metric, evaluation code, trainer and label
minimums; status computed from facts (a recorded training run, an existing trainer, label
counts). Typed extraction keeps speaker turns, QA overrides and emotion labels, marking uncertain
ones unusable. New evaluations: speaker-time error and QA agreement. Model lab shows the status
per family: ASR "Trained: 1 real run", the three others "Not trained: no trainer", all "Not
validated". No non-ASR experiment: the emotion data expired and speaker boundaries are not
verified. Tests: 42 targeted; full backend 674 passed with the same environmental failures;
frontend 84; Chrome 3 widths, 0 axe violations. STEP_38 next.

## STEP_38 execution — 2026-12-18

DONE — PASS WITH LIMITATIONS. Threat model with 20 STRIDE threats over every flow; request rate
limits (600 reads and 120 writes per person per minute, 30 failed sign-ins per address); log
redaction for tokens, credentials and personal data in every logger; AES-256-GCM encrypted
backups; IBAN, ID card and French injection patterns; an Access and privacy page. Measured:
210/210 unauthenticated requests refused over 70 operations; structured PII recall 21/21 (64 %
→ 84 % over all values; names and addresses 0/4); injection 16/16 known but 0/6 held out. Two high
risks stay open (names and addresses not redacted; audio at rest not encrypted by the
application). Tests: security 62; full backend 692 passed with the same environmental failures;
frontend 86; Chrome 4 views, 0 axe violations. STEP_39 next.

## STEP_39 execution — 2026-12-19

DONE — PASS WITH LIMITATIONS. Content-free spans with one correlation ID from upload to
result (API request, audio, ASR, graph, RAG; the job ID continues the trace in the worker;
training writes `trace.jsonl`); Prometheus scrape (admin) and a supervisor summary; measured WER
from approved corrections kept apart from drift indicators; alarms with minimum samples; a
monitoring panel on System health. Real GPU run of the analysis graph: cold ASR 13.85 s, warm
0.87–0.98 s, intake 1.2–1.6 s; all 9 runs failed at summary/QA because no language model is
running; 0 of 12 transcript segments found in telemetry. Job p95, measured WER and drift: not
measured (no queue services, labels or call history). STEP_40 next.

## STEP_40 execution — 2026-12-19

DONE — PASS WITH LIMITATIONS. 10 new fault-injection tests on real PostgreSQL:
* GPU out of memory: retried, then recovered in 1.5–1.8 s with the source audio unchanged.
* LLM timeout: exactly `max_attempts` model runs after 4 deliveries, so no retry storm.
* Corrupt stored audio: permanent failure; the model never runs.
* Concurrent duplicate deliveries: one call record.
* Hostile uploads: 415 or 413.
* Analysis crash: 502.
* Database down: 503 with `/ready` 503.
* Queue or object store down: 503 and no job row.

Encrypted backup and restore drill: 27 tables, 40,697 rows, 0 differences; triggers, policies
and append-only rules preserved; tampering refused; recovery 28.9 s.

Bug fixed: opening a page while offline blanked the app. It now shows an alert whose Try again
recovers in place. `docs/operations/RUNBOOK.md` gives 16 failures with actions and proof, and
9 open risks.

Tests: full backend 717 passed with the same environmental failures; frontend 90; Chrome
6 failure screens, 0 axe violations. STEP_41 next.

## STEP_41 execution — 2026-12-19

DONE — PASS WITH LIMITATIONS. One `compose.yaml` (12 services; profiles default, `live`,
`training`, `mlops`) and one application image (API, workers and the built web workspace,
1.53 GB, no model or secret inside).

Drill from empty volumes:
* fresh boot to healthy in 16.6 s;
* the same job survives restart (9.1 s), an image upgrade (12.9 s) and down/up (2.7 s + 15.7 s);
* idempotent re-upload returns the same job;
* footprint about 720 MiB.

A GPU lease stops training while live inference holds the GPU: tested between two GPU
containers, refused with code 75 in 3 s. The workspace served by the stack makes only
same-origin requests, with 0 axe violations. The existing Ollama was untouched.

Not done: the GPU worker image was not built (1.3 GB CUDA download). MinIO now comes from the
local Bitnami image, because the quay.io image returns 401. STEP_42 next.

## STEP_42 execution — 2026-12-19

**DONE — PASS WITH LIMITATIONS.** End-to-end and security tests for the release
([report](STEP_42_run_full_end_to_end_functional_security_tests_REPORT.md),
[results](../reports/E2E_RESULTS.md)).

* 8 critical flows, 25 named tests on the real API and PostgreSQL: 25 passed, 0 skipped, 0 failed.
* Two new vertical slices through the public API only:
  * upload → report → review → permission → dataset version;
  * durable job → worker → report, scoped to its owner.
* `tests/security` + `tests/e2e`: 64 passed.
* Browser release suite: 11 routes × 3 roles, UI call counts equal to the API's for each token,
  colour audit, axe, keyboard, 390 px, and 6 visual baselines (0-pixel noise, self-test catches
  a pink theme leak).
* Two product bugs found and fixed:
  * the skip link left the page under the hash router;
  * transcript time buttons broke WCAG 2.5.3.

Not done: six uncovered paths are listed (two-browser call, real LLM, GPU worker image,
Redis/MinIO republish, real identity provider, clicking a coaching approval). STEP_43 next.

## STEP_43 execution — 2026-12-19

**DONE — PASS WITH LIMITATIONS.** Benchmarks published, generated from evidence
([report](STEP_43_publish_reproducible_technical_and_ml_benchmarks_REPORT.md),
[benchmarks](../reports/FINAL_BENCHMARKS.md)).

* 13 evidence files compiled by `ml.evaluation.final_benchmarks`. Every value names its source
  and command; 7 metrics are "Not available" with reasons.
* Confidence limits: speaker-clustered bootstrap for emotion macro-F1 (acted 0.264 [0.175,
  0.341], media 0.448 [0.287, 0.582]; equal to the stored values); Wilson intervals for WER and
  job failure (9/9, [0.70, 1.00]).
* Intake profiled: 99.8 % is the isolated decoder process, and about 1 s of it is unrelated
  imports (knowledge store, psycopg). Fix recorded in the backlog.
* Negative findings stated: fine-tuning gave no gain (15.6 % WER both); no LLM, so every job
  fails at summary/QA; 8 live streams saturate the 4 GB GPU.

Not done: no new accuracy run (the Common Voice renewal is scoped to STEP_34; Darija clips
expired). STEP_44 next.

## STEP_44 execution — 2026-12-19

**DONE — PASS WITH LIMITATIONS.** Two scripted demos on the real API and workspace
([report](STEP_44_demonstrate_both_live_intelligence_and_neural_improveme_REPORT.md),
[results](../demo/RESULTS.md)).

* Live call: two consenting browsers, real French recognition on the GPU, one cited suggestion
  (66.0 s). At a natural speaking pace the assistant gave no suggestion.
* Model decision: 3 corrections, a frozen dataset, then the STEP_34 candidate refused by the gates
  (409) and rejected; the current model stays in use (34.9 s).
* Six workspace views: 0 axe violations, no blue or pink.

Not done: Darija (no usable audio), real participants, and one unbroken upload → training chain
(no language model). STEP_45 next.

**Correction to STEP_38.** Its report was committed as an empty file in `b04c09e`: a failed edit
erased it just before the commit. The original text was restored during the STEP_45 review.

## STEP_45 execution — 2026-12-20

**DONE — PASS WITH LIMITATIONS.** Final handover
([report](STEP_45_deliver_code_reproducibility_and_final_handover_REPORT.md),
[final delivery](../reports/FINAL_DELIVERY.md)).

* The 44 earlier reports were reviewed; three errors were corrected (STEP_12, STEP_38, STEP_43).
* A fresh clone was installed and checked, after correcting the guide.
* All backend tests that fail in the standard test container passed once their tools or services
  were present. Frontend: 90 of 90 with one process.
* Nothing pushed, no release tagged: both need the owner's permission.

The 45 steps are finished. The product remains a research prototype.
