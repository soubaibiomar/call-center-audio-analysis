# STEP_40 — Test failure modes and data recovery

**DONE — PASS WITH LIMITATIONS.** All three done gates are met:

* **Faults yield bounded errors.** We injected 16 kinds of fault: bad uploads, crashing,
  out-of-memory or timed-out analysis, database down, queue and object store down, corrupt
  stored audio, duplicate deliveries, live disconnects, an offline browser and an expired
  session. Each one ends with:
  * a known status code or job state;
  * the generic error body with a request ID;
  * no exception text, and an answer within the time limit.
* **Recovery preserves source data.**
  * After an out-of-memory failure and a retry, the uploaded audio is unchanged byte for byte.
  * A job that ran out of retries still keeps its upload, so it can be run again.
  * No fault created a duplicate call record.
* **Backup and restore verified.** We encrypted a real PostgreSQL dump, restored it into a new
  database and compared table by table:
  * 27 tables, 40,697 rows, 0 differences;
  * triggers and row-level-security policies are identical;
  * the append-only audit tables still refuse changes after the restore;
  * a tampered file and a truncated file are both refused;
  * recovery took 28.9 s.

One real bug was found and fixed: **opening a page while offline blanked the whole
application**. React keeps a failed page download forever. Reloading would sign the user out,
because the token is kept only in memory. The page now shows "This view could not be loaded"
with a **Try again** button that downloads the page again in place.

Limitations:

* The real Redis/MinIO restart-and-republish path was not run here: those services do not run
  on this computer. The refusal during the outage was tested.
* GPU out-of-memory was injected as the driver's exception, not provoked by filling the 4 GB.
* Live disconnects were tested with the transport test client, not two real browsers.
* The audio object store is not part of the backup drill.

| Field | Value |
|---|---|
| Step / owner | STEP_40, lead Platform. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-19 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `8ac59de` (STEP_39) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Docker Python 3.11 test runner, PostgreSQL 16 container `project28-step27-pg`, Chrome via Playwright |

## 1. Goal and plain-English explanation

Before launch we need to know what happens when things break, not only when they work. The
step asked for four things:

1. Break each piece on purpose: uploads, the worker, the language model, the GPU, the
   database, the queue, live calls and the browser.
2. Check that each failure is short and safe: a clear code, no internal details, nothing lost.
3. Prove that a database backup can be restored.
4. Write down what an operator does for each failure, and which risks are still open.

Most of the protection already existed from earlier steps: idempotent durable jobs with retry
and backoff, live transcript revisions and revocation, model rollback (STEP_36) and encrypted
backups (STEP_38). This step adds:

* the missing fault tests, run on real PostgreSQL;
* a restore drill that actually restores;
* browser checks of the failure screens;
* the runbook.

## 2. Upstream vs implementation

| Area | Before (HEAD `8ac59de`) | After |
|---|---|---|
| Worker faults | Retry, exhausted retries and cancellation tested only with Redis + MinIO (skipped on this host) | 5 fault tests on real PostgreSQL with an in-memory store: out of memory, LLM timeout, corrupt stored audio, concurrent duplicate deliveries, backoff |
| API faults | Upload validation and 403/401 tested; no outage tests | 5 tests: hostile uploads, analysis crash/out-of-memory/timeout → 502, database down → 503 with `/ready` 503, queue/store down → 503 and no job row, no upload content in logs |
| Live and model faults | Already tested (streaming 33 tests, MLOps 25) | Unchanged, re-run and mapped in the runbook |
| Backup | `backup_crypto.py` encrypts and decrypts files; never restored into PostgreSQL | `scripts/backup_restore_drill.py`: dump → encrypt → refuse tampering → decrypt → restore → compare every table, trigger and policy → check append-only → drop the copy |
| Browser failures | A failed page download blanked the app | `lazyPage()` shows an alert with Try again, recovering in place; checked in Chrome with 6 failure screens |
| Operations | `docs/operations/SLO.md` only | `docs/operations/RUNBOOK.md`: 16 failures with action and proof, backup procedure, 9 open risks |

`git diff --stat` against `8ac59de` (tracked files):

```
 apps/web/src/app/App.tsx         | 94 +++++++++++-------------------
 scripts/preview_workspace.py     | 10 +++++
 docs/implementation/PROGRESS.md, CURRENT_LIMITATIONS.md (appended)
```

New files: `tests/failure/{__init__,conftest,test_worker_faults,test_api_faults}.py`,
`scripts/backup_restore_drill.py`, `apps/web/src/app/{lazyPage.tsx,lazyPage.test.tsx}`,
`tests/frontend/failure_ux.mjs`, `docs/operations/RUNBOOK.md`, this report and the evidence folder.

## 3. Files

| File | Status | Purpose |
|---|---|---|
| `tests/failure/conftest.py` | New | `MemoryStore` (same contract as `AudioStore`: verified put, size- and SHA-256-checked get) and the `memjobs` fixture on the real PostgreSQL test database |
| `tests/failure/test_worker_faults.py` | New | Worker fault injection through the real `JobRunner` and `AnalysisService` |
| `tests/failure/test_api_faults.py` | New | API fault injection through `create_app` with failing analysis, a dead database engine and unreachable queue/store |
| `scripts/backup_restore_drill.py` | New | Encrypted dump/restore drill with a JSON report |
| `apps/web/src/app/lazyPage.tsx` | New | Page loader that survives a failed download |
| `apps/web/src/app/lazyPage.test.tsx` | New | Fails twice, then recovers; first-try success |
| `apps/web/src/app/App.tsx` | Changed | The 13 `lazy()` pages now use `lazyPage(title, load)` |
| `scripts/preview_workspace.py` | Changed | Preview 40 on port 8812; adds a correctly signed but expired token for the browser test |
| `tests/frontend/failure_ux.mjs` | New | Chrome: expired session, offline, reconnect, denied access (390 px), knowledge, unknown call; axe and overflow on each |
| `docs/operations/RUNBOOK.md` | New | Playbook and risk register |

## 4. Code explanation

### 4.1 Fault injection without mocks of our own code

The worker tests use the real `submit`, `JobRunner.run`, `record_failure` and `AnalysisService`
against PostgreSQL. Only two things are replaced:

* the object store, by `MemoryStore`, which keeps the real integrity checks;
* the LangGraph workflow, by a class whose `behaviour(call_number)` raises, returns a
  `failed` state, or lets the real `run_intake` + `compile_report` produce a report.

```python
def oom_once(call):
    if call == 1:
        raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
    return None
```

The first delivery raises, so the runner records `retrying` / `analysis_failed` with
`attempts=1`. The test then checks that neither the job metrics nor the stored error contain
"memory", and that `store.objects` is byte-identical. It moves `next_attempt_at` into the past
(standing in for the backoff wait) and delivers again: the job is `finished` with exactly one
`CallRecord`.

### 4.2 Retry storm bound

```python
for _ in range(4):  # more deliveries than attempts: no retry storm
    runner.run(identity.tenant_id, job)
    due_now(engine, identity.tenant_id, job)
assert status == "failed" and attempts == settings.max_attempts == workflow.calls
```

Four deliveries of a job whose language model always times out produce exactly
`max_attempts` (2) model runs. The bound comes from `record_failure` in
`services/workers/jobs.py`: once a job reaches a terminal state, later deliveries return early.
The delay before each retry is `min(300, backoff_seconds * 2 ** (attempts - 1))`.

### 4.3 Concurrent duplicates

Three threads deliver the same job while the workflow is held on an `Event`. Then a fourth
delivery arrives after success. The per-job advisory lock in `JobRunner` lets one thread run.
The others find the job owned or finished. Result: `attempts == 1`, one model run, one call
record.

### 4.4 Bounded API errors

`bounded()` checks five things:

* the status code;
* that the body has exactly `code, message, request_id, retryable`;
* that `request_id` equals the `X-Request-ID` header;
* that none of `Traceback`, `Error(`, `psycopg`, `botocore`, `CUDA` or `timed out` appears;
* the elapsed time.

The dead database is a real SQLAlchemy engine pointed at port 1 with `connect_timeout=2`. It
answers 503 well inside 15 s. `/health` stays 200 (the process is alive) while `/ready` is 503,
which is what a load balancer needs.

### 4.5 The restore drill

The drill runs in seven stages:

1. **Dump.** `pg_dump -Fc` runs inside the container (`docker exec`), so no database password
   leaves the container.
2. **Encrypt.** `encrypt_stream` seals the dump in authenticated AES-256-GCM chunks with a fresh
   key in a fresh folder.
3. **Refuse damage.** A flipped byte and a 20-byte truncation must both raise `BackupError`.
4. **Restore.** `decrypt_stream` decrypts the file, then
   `createdb project28_restore_drill_<UTC time>` and `pg_restore --exit-on-error`.
5. **Compare.**
   * Each table: `count(*) || ':' || md5(string_agg(t::text, '|' order by t::text))`, which does
     not depend on row order.
   * Triggers and policies: aggregated with an explicit `order by`. The first run compared them
     with `order by 1`, which is unstable for aggregates and gave a false "not equal".
6. **Check append-only.** An `UPDATE` on each non-empty append-only table must be refused.
7. **Clean up.** Only the database the drill created is dropped.

### 4.6 `lazyPage`

```tsx
return lazy(async () => {
    try { return { default: await fetchPage() }; }
    catch { return { default: PageDownloadProblem }; }
});
```

The lazy import never rejects, so React never caches an error. On failure the page shown is
`PageDownloadProblem`: the usual `Heading` plus the shared `QueryProblem` alert. Its Try again
calls `fetchPage()` again:

* on success it renders the real page through state;
* on failure it says "Still unable to download the page".

A successful download is kept in the closure, so later visits render the page at once.

### 4.7 Example (real, `evidence/step40-20261219/backup-restore-drill.json`)

```json
{"tables": 27, "rows": 40697, "tables_mismatched": [], "triggers_equal": true,
 "policies_equal": true, "tamper_refused": true, "truncation_refused": true,
 "timings": {"dump_seconds": 0.861, "decrypt_seconds": 0.012, "restore_seconds": 1.796,
             "recovery_seconds": 28.895}}
```

## 5. Imports and dependencies

No new package.

| Import | What it is | Why |
|---|---|---|
| `threading` (tests) | Standard library threads and `Event` | Deliver one job from three workers at once |
| `struct` (tests) | Standard library binary packing | Build a WAV header that lies about its data length |
| `sqlalchemy.create_engine` (tests) | Engine factory | A real engine pointed at a closed port, to simulate a database outage |
| `subprocess` (drill) | Standard library processes | Run `pg_dump`, `pg_restore`, `psql`, `createdb` and `dropdb` through `docker exec` with a timeout |
| `src.security.backup_crypto.{encrypt_stream, decrypt_stream, new_key, load_key, BackupError}` | STEP_38 module | The same encryption the backup procedure uses |
| `react.lazy`, `useState` | React 19 | Code-split pages; hold the downloaded page after a retry |

## 6. Concepts

* **Fault injection.** We cause a failure on purpose at a known point (an exception, a dead
  port, a flipped byte) and check the outcome, instead of waiting for it in production.
* **Idempotency.** Repeating the same request or delivery has the same effect as doing it once:
  * the same `Idempotency-Key` returns the same job;
  * redelivering a finished job does nothing.
* **Bounded retry.** A limited number of attempts, spaced by exponential backoff with a cap, so
  that a broken dependency is not hammered (a "retry storm").
* **Disaster recovery.** Restoring service and data after a loss. Here, the database from an
  encrypted backup, verified before use.
* **Liveness vs readiness.**
  * `/health` says the process runs.
  * `/ready` says it can serve: database reachable, keys loaded.

## 7. Data, privacy and security

* Every test uses synthetic WAV bytes (`make_wav_bytes`). The drill copies the STEP_36 test
  database, which holds only synthetic fixtures.
* The drill key is written to a new git-ignored folder under `.local/`. `new_key` sets mode
  0600 on Linux; on Windows the folder's own access rules apply. The restored copy is dropped,
  and the source database is only read.
* `test_fault_log_never_contains_the_upload` puts a phone-number-like marker in the upload and in
  the exception text: the marker never appears in captured logs. This relies on the STEP_38
  log redaction.
* The expired token in preview 40 is signed with the preview's throwaway key, already expired
  when issued, and used only on 127.0.0.1.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Failure tests | `pytest tests/failure` (Docker, PostgreSQL) | 10 passed |
| Failure + live + model rollback | `pytest tests/streaming tests/mlops tests/failure` | 81 passed, 1 skipped (MLflow not in this image; tested in STEP_35) |
| Restore drill | `python -m scripts.backup_restore_drill …` | All checks true; [JSON](evidence/step40-20261219/backup-restore-drill.json) |
| Full backend | `sh .local/backend.sh …` | 717 passed, 15 skipped; 21 failed + 10 errors, the same environmental ones as STEP_39 (no Redis, MinIO, git or scikit-learn in the runner): `SAME_FAILURES` ([log](evidence/step40-20261219/backend-tests.txt)) |
| Frontend | vitest, oxlint, API types, workspace build, type check, ruff, Prettier, mypy | vitest 90 passed; oxlint, API check, both Vite builds, type check (60 + 42 files), ruff, Prettier, mypy (174 files) all clean |
| Browser | `node tests/frontend/failure_ux.mjs` | 6 checks passed, 5 screenshots, 0 axe violations, no overflow ([JSON](evidence/step40-20261219/browser-results.json)) |

The full `npm run build` cannot start `tsc.exe` on this computer (the separate executable is
blocked). Type checking ran through the same TypeScript 6.0.3 library (60 + 42 files,
0 errors), and `vite build` built the workspace.

## 9. Analytics

| Metric | Baseline | Actual | Sample / conditions | Formula | Interpretation |
|---|---|---|---|---|---|
| Recovery seconds (worker) | Not measured before | 1.5–1.8 s (3 runs: 1.745, 1.834, 1.536) | Out-of-memory test; backoff 0.01 s in the test | time from the failing delivery to the job `finished` | Dominated by the second analysis. In production the first retry waits `backoff_seconds` (5 s) |
| Recovery seconds (database) | Never restored | 28.9 s (first drill 33.0 s) | 2.3 MB dump, 27 tables, 40,697 rows, one laptop | decrypt + restore + verification | Restore itself is 1.8 s; 27 s is verification hashing every row. Re-measure at production size |
| Lost calls | Not measured | 0 | 10 failure tests, 16 fault kinds | calls submitted whose audio or report is gone | Failed jobs keep their audio, and nothing half-written is committed |
| Duplicate calls | Not measured | 0 | 4 deliveries (3 concurrent + 1 late) | call records − 1 per job | Idempotency holds under concurrency |
| Retry storms | Not measured | 0 | 4 deliveries of an always-failing job | model runs ÷ `max_attempts` | Exactly 1.0: bounded by design. No alert yet on retry rate (risk R6) |
| Critical failures | Not measured | 0 | 13 API fault requests + 5 worker faults + 6 browser screens | unbounded answers (no code, leak, hang) or data loss | None |

## 10. Questions and answers

* **Why test chaos before launch?** Production incidents usually cross subsystem boundaries. For
  example, a dead queue must not leave a half-created job in the database. We tested exactly
  that: 503 and no row.
* **What is an idempotent retry?** It repeats safely without duplicate side effects. Four
  deliveries here gave one call record.
* **Why document unrecovered failures?** Transparency is part of readiness. The runbook's risk
  register lists 9 open risks, including the audio store not being backed up.
* **Why does verification take longer than the restore?** It hashes every row of every table in
  both databases (2 × 40,697 rows). That is slow, but it is the only proof that the restore is
  complete and not merely successful.
* **Why not reload the page when a download fails?** The access token lives only in the tab's
  memory (STEP_38 decision), so a reload signs the user out. Retrying the download keeps the
  session.
* **Why is `/health` still 200 when the database is down?** Liveness answers "should this
  process be restarted?" Restarting would not fix the database. Readiness answers "should it get
  traffic?", and it says no.

## 11. Decisions, risks and handoff

* The tests use an in-memory store with the real integrity checks, rather than skipping without
  MinIO. The real MinIO path stays covered by `tests/workers` wherever those services run
  (STEP_41 Compose).
* The drill restores into a new database and never over the source. The same rule is written
  for production.
* Open risks: see [RUNBOOK.md §4](../operations/RUNBOOK.md) (R1–R9).

### Evidence checklist

- [x] Faults yield bounded errors (`tests/failure`, 10 tests; streaming and MLOps re-run).
- [x] Recovery preserves source data (out-of-memory, LLM timeout, corrupt audio tests).
- [x] Backup/restore verified (drill JSON).
- [x] Runbook and risk register written.
- [x] Imports explained; no new package; no secrets committed.

## 12. Next-step commands

```sh
DS_ARGS="-e PROJECT28_TEST_ADMIN_URL_FILE=… -e PROJECT28_TEST_APP_URL_FILE=…" sh .local/ds.sh -m pytest tests/failure -q
.local/venv311/Scripts/python.exe -m scripts.backup_restore_drill --source <db> --workdir .local/drill-<time> --output <file>
node tests/frontend/failure_ux.mjs
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | Every lazily loaded route (`App.tsx`, `lazyPage.tsx`); connect page; Model lab; Knowledge base; call detail |
| Before | Offline navigation threw an unhandled error: the main area disappeared, with no message and no way back except a reload, which signs out |
| After | Page heading, then "This view could not be loaded" alert with Try again and Check workspace access; back online, Try again shows the real page |
| Truthfulness | Expired token: "Your access has expired or is invalid. Connect again.", no data shown. Agent on Model lab: "Registered model versions are visible to administrators.", no model actions. Unknown call: "unavailable", no report. No failure shows a green or success state |
| Colours | Existing tokens only: white cards, green accents; the access error uses the existing muted error tone; no blue |
| Accessibility | Alerts use `role="alert"`; each page keeps one `h1`; 0 axe violations on 5 screenshots; no horizontal overflow at 390 px |
| Screenshots | [expired](evidence/step40-20261219/fail-expired-session.png), [offline](evidence/step40-20261219/fail-offline.png), [reconnected](evidence/step40-20261219/fail-reconnected.png), [denied 390](evidence/step40-20261219/fail-denied-390.png), [knowledge](evidence/step40-20261219/fail-knowledge.png) |
| Original Gradio | Errors were shown as raw text in the output box |

## UI Reference Compliance

- **UI-related:** Yes (failure states). Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:**
  * the same rounded white cards, eyebrow and heading;
  * the secondary pill button for Try again;
  * the green navigation highlight.
- **Intentional differences:** none. The failure screen reuses the existing `QueryProblem` panel.
- **Remaining gaps:**
  * The empty knowledge base was not shown in the browser, because the fixture has citations.
  * The access-error box on the connect page uses a pale rose tint from earlier steps. It is a
    status colour, not decoration, but it is the closest thing to pink on screen.
