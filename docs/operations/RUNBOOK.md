# Runbook: failures and recovery

Status: STEP_40, 2026-12-19. Each entry says what the system does on its own, what an
operator does, and which test proves the behaviour. "Tested" means a test in this repository
injects the fault and checks the result. "Not tested" is said plainly.

Related: [SLO.md](SLO.md) (targets and alarms), [../security/RETENTION_AND_BACKUP.md](../security/RETENTION_AND_BACKUP.md),
[../security/THREAT_MODEL.md](../security/THREAT_MODEL.md).

## 1. How errors look

Every API failure answers with a known status code and the same body:
`{"error": {"code", "message", "request_id", "retryable"}}`. No exception text, stack trace,
driver name or audio content is returned. The `request_id` matches the `X-Request-ID` header
and the trace in *System health → Operations monitor* (STEP_39), so a support ticket can quote
it without quoting the call.

Background jobs store only a short `error_code` (`analysis_failed`, `audio_integrity_failed`,
`report_not_committed`, …) and counters (`attempts`, `retries`, `last_attempt_ms`).

## 2. Playbook

| # | Failure | What the system does | What the operator does | Proof |
|---|---|---|---|---|
| F1 | Empty, non-audio, truncated or lying WAV upload | Refused with 415 before analysis; 413 above 50 MB | Nothing; the caller fixes the file | `tests/failure/test_api_faults.py::test_corrupt_and_hostile_uploads_are_refused_before_analysis` |
| F2 | Stored audio changed after upload (bit rot, tampering) | Checksum mismatch → job `failed` / `audio_integrity_failed`; the model never runs | Restore the object from backup or ask for a new upload | `test_worker_faults.py::test_corrupt_stored_audio_is_a_permanent_failure_and_never_reaches_the_model` |
| F3 | Same upload sent twice, or delivered to several workers at once | Same `Idempotency-Key` returns the same job; a different body with that key gets 409; concurrent deliveries are serialised by an advisory lock → exactly one call record | Nothing | `test_duplicate_and_concurrent_deliveries_produce_exactly_one_call`, `tests/workers/test_durable_jobs.py` |
| F4 | GPU out of memory during analysis | Attempt fails → `retrying` with backoff; the next attempt succeeds; the source audio is untouched | If it repeats: check the GPU tile (STEP_39), stop other GPU jobs (training must not share the card with live inference) | `test_gpu_out_of_memory_is_retried_once_then_recovers_without_losing_the_call` |
| F5 | LLM timeout / LLM unreachable | Graph ends `failed`; job retried up to `max_attempts`, then `failed`; no half report is saved; the upload is kept | Start or fix the LLM service, then submit the same audio again | `test_llm_timeout_ends_as_a_bounded_retryable_failure`; real run in STEP_39 (`pipeline-measure.json`, 9 of 9 runs failed at summary with no LLM, every one bounded) |
| F6 | Analysis crashes in the synchronous endpoint (out of memory, timeout, bug) | 502 with the generic body | Look up the `request_id` trace | `test_analysis_crash_out_of_memory_and_timeout_become_502` |
| F7 | Database down | 503 within the connect timeout; `/health` stays 200 (process alive), `/ready` turns 503 so a load balancer stops sending traffic | Restart PostgreSQL; if data is lost, restore (section 3) | `test_database_outage_answers_503_quickly` |
| F8 | Queue (Redis) or object store (S3/MinIO) down | Upload answers 503 and writes no job row, so a client retry is safe | Restart the service; queued jobs are republished from PostgreSQL after `republish_seconds` | `test_queue_and_object_store_outage_answers_503_and_creates_no_job`; republish in `tests/workers/test_durable_jobs.py` (needs Redis + MinIO) |
| F9 | Retries piling up (retry storm) | Backoff `min(300 s, backoff_seconds × 2^(attempt−1))`; at most `max_attempts` (≤ 5) model runs per job, however many deliveries arrive; admission capped per tenant (`capacity`, 429 above) | Watch *Failed jobs* and *Job p95* tiles; fix the cause before re-submitting | `test_llm_timeout_ends_as_a_bounded_retryable_failure` (4 deliveries → exactly 2 model runs), `test_retry_is_scheduled_after_a_backoff_not_immediately` |
| F10 | Live call: browser disconnects | The session is cleared; queued audio is discarded; nothing keeps listening | Participants reconnect with a new one-use ticket | `tests/streaming/test_transport.py::test_authorized_audio_reaches_asr_and_disconnect_clears`, `test_expired_ticket_invitation_and_disabled_socket_clear` |
| F11 | Live call: recogniser fails mid-turn | One retry; the transcript continues with a new revision instead of appended duplicate text; a second failure pauses analysis without ending the call | None, or restart the worker if it repeats | `test_incremental.py::test_failure_recovers_with_a_new_revision`, `test_incremental_transport.py::test_decoder_failure_retries_once_then_recovers_or_revokes`, `test_local_silero_failure_pauses_analysis_without_ending_call` |
| F12 | Live call: events out of order or late | Results carry a revision; revoked or stale results are fenced out; finalising twice is idempotent | None | `test_revocation_fences_queued_and_inflight_results`, `test_explicit_finalize_is_scoped_versioned_and_idempotent`, `test_manual_flush_closes_only_current_turn_and_cannot_duplicate_it` |
| F13 | Live call: the server cannot keep up | Back-pressure revokes analysis and discards the queued audio rather than falling behind silently | Lower concurrent live calls | `test_backpressure_revokes_analysis_and_discards_queued_audio` |
| F14 | A promoted model misbehaves | Roll back to the exact previous version (weights checksum verified); a failing canary is stopped without losing a call | Use *Model lab → Roll back* (administrator, reason required, audited; `POST /api/v1/model-versions/{id}/decisions`) | `tests/mlops/test_serving.py::test_rollback_restores_the_exact_previous_version`, `test_a_failing_canary_loses_no_call_and_is_stopped`, `test_deployment.py::test_full_path_and_rollback_to_the_exact_previous_version` |
| F15 | Browser offline when opening a page | The page shows "This view could not be loaded" with **Try again**, which downloads the page again in place (no reload, so the in-memory session survives) | None | `apps/web/src/app/lazyPage.test.tsx`, `tests/frontend/failure_ux.mjs` |
| F16 | Expired or invalid access token | Refused; the connect page says "Your access has expired or is invalid. Connect again." and shows no protected data | Issue a new token | `tests/frontend/failure_ux.mjs` |

## 3. Backup and restore

Command (the drill script never touches the source database; it creates and then drops its own
`project28_restore_drill_<time>` database):

```powershell
.local/venv311/Scripts/python.exe -m scripts.backup_restore_drill --source <database> --workdir .local/drill-<time> --output docs/implementation/evidence/<folder>/backup-restore-drill.json
```

What it does: `pg_dump -Fc` inside the PostgreSQL container → encrypt with
`src/security/backup_crypto.py` (AES-256-GCM, chunked, authenticated) → prove that a flipped
byte and a truncated file are both refused → decrypt → `pg_restore --exit-on-error` into a new
database → compare every table (row count and an order-independent MD5 of all rows), all
triggers, all row-level-security policies → try to change each non-empty append-only audit table
in the restored copy (must be refused) → drop the restored copy.

Production procedure: run the same steps with the key kept outside the backup location, restore
into a new database, compare, then switch the application's URL. Never restore over the live
database.

Last drill (2026-12-19, test database from STEP_36): 27 tables, 40,697 rows, 0 tables
different, triggers and policies identical, 26 tables with forced RLS, all 4 append-only tables
still refused updates, tamper and truncation refused. Timings: dump 0.86 s, decrypt 0.01 s,
restore 1.80 s, verification 27 s (row hashing), **recovery 28.9 s** from encrypted file to a
verified database.

Not covered by the drill: the audio object store (MinIO/S3) is not backed up by this script;
MLflow artefacts are backed up only as files (see RETENTION_AND_BACKUP.md).

## 4. Remaining risks

| # | Risk | Likelihood | Impact | Current state | Next action |
|---|---|---|---|---|---|
| R1 | No LLM service running → every full analysis ends `failed` | High in this environment | High: no summaries or QA scores | Bounded and visible (F5); the transcript itself is produced | Run the LLM container under Compose (STEP_41) |
| R2 | Audio objects are not part of the backup drill | Medium | High: reports survive, the recordings do not | Database restore verified; object store not drilled | Add bucket versioning or a mirrored copy; drill it |
| R3 | Audio at rest is not encrypted (threat #12) | Medium | High | Open since STEP_38 | Server-side encryption on the bucket |
| R4 | Redis/MinIO outage *recovery* (republish after restart) tested only where those services exist | Medium | Medium | Outage refusal tested here (F8); republish tests skip without Redis/MinIO on this host | Run `tests/workers` under Compose (STEP_41) |
| R5 | A real GPU out-of-memory was not provoked; the fault was injected as the exception text the driver raises | Medium | Medium | Retry path tested; real VRAM exhaustion not | Measure under load in STEP_43 |
| R6 | No dedicated retry-storm alarm | Low | Medium | Retries are bounded by design (F9) and counted in job metrics, but no alert fires on retry rate | Add `project28_job_retries_total` and an alert |
| R7 | Recovery time objective not agreed | — | — | 28.9 s measured for a 2.3 MB database; production size unknown | Agree RTO/RPO with the operator; re-measure at real size |
| R8 | WebRTC disconnects tested at the signalling/transport layer with a test client, not with two real browsers | Medium | Medium | Socket disconnect, expiry and back-pressure tested | Two-browser scenario in STEP_44 |
| R9 | Browser-level empty knowledge base not exercised (fixture has citations) | Low | Low | Knowledge page tested with data | Add an empty fixture |
