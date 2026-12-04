# STEP_29 — Aggregate accurate agent/team operational analytics

**DONE — PASS WITH LIMITATIONS.** All three gates passed:

* metric formulas are documented;
* counts reconcile to the call list;
* the authorized scope is enforced.

All three are exercised by tests against real PostgreSQL with row-level security and signed
tokens, by a 20,000-call benchmark and by a real browser. Limits:

* "Review minutes" is defined as **reviewed audio minutes**, because reviewer effort time is
  not recorded anywhere.
* Verified outcomes come only from approved human reviews; there is no CRM feed.
* Teams are current assignments, not history.

| Field | Value |
|---|---|
| Step / owner | STEP_29, Platform (lead) with ML for metric semantics. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-04 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `62a8d9e` (STEP_28); changes uncommitted |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11 Pro; Node 24.22.3; Chrome. Backend tests, OpenAPI export, preview and benchmark run in a **Linux container** (`python:3.11-slim`, pinned `pyproject.toml` deps). PostgreSQL is `pgvector/pgvector:0.8.0-pg17` on loopback |

No training, push, commit, public deployment or model download took place. The schema
migration (`0006`) was applied only to the new isolated test database
`project28_step29_test_20261204_092851`.

### Execution blocker found and how it was handled

Windows **Smart App Control** (enforcement mode, state 1) began blocking unsigned Python
extension DLLs on this machine. `xxhash`, imported by LangGraph, was blocked consistently,
which prevented importing the API at all. Verdicts varied between attempts: `av` was blocked
once and then allowed.

The user chose to run the backend in a Linux container rather than disable SAC. Disabling
SAC is irreversible on Windows 11 and is the user's decision, not the assistant's.

HTTPS on this machine is intercepted by **Norton Web/Mail Shield**. Its public root
certificate was exported to `.local/` (never committed) so that `pip` inside the container
trusts it. No Windows security setting was changed.

The runner is versioned in `infrastructure/test-runner/` with a README. Its known gaps: there
is no `git` in the image, because the Debian mirrors were blocked (403) by the same network
filter; Redis, MinIO and `scikit-learn` are not provided.

## 1. Goal and plain-English explanation

**Goal:** reliable operational analytics from versioned, access-scoped analysis records. The
point is to report numbers whose population is explicit, so that "56% resolved" can never
quietly mix an AI guess with a human-checked fact, or "coverage" switch denominators.

**What was built:**

1. **Metric catalogue** (`services/api/analytics/definitions.py`): 17 metrics, each with
   label, kind, source (`records` / `ai_estimate` / `human_verified`), numerator and
   denominator text. Every API response carries these definitions.
   [`docs/analytics/METRIC_DEFINITIONS.md`](../analytics/METRIC_DEFINITIONS.md) documents
   them, and a test fails if the document misses one.
2. **PostgreSQL aggregation** (`queries.py`): one subquery with **one row per call** (the
   grain). The review annotation is joined on its unique key, so a call can never be
   counted twice. All numerators and denominators use `COUNT(*) FILTER (WHERE …)` over that
   single population. It also provides:
   * trend buckets (day up to 62 days, ISO week beyond) with model-version comparability;
   * breakdowns by agent, team, language and model version;
   * review turnaround from the append-only event log;
   * duplicate-audio detection;
   * a drill-down that lists the exact calls behind each population.
3. **Migration `0006_operational_analytics`**: a nullable `users.team` with a check
   constraint, plus 5 indexes (owner, language and model version over processing date;
   annotation state; team). `SCHEMA_REVISION` was bumped so the application refuses an
   unmigrated database.
4. **Verified outcome**: an optional `resolution_outcome` in the review correction payload,
   with a reviewer UI control. It counts only after independent approval (end-to-end test).
5. **Role-aware API**:
   * `GET /api/v1/analytics/summary` and `GET /api/v1/analytics/calls?segment=…`;
   * agents are restricted to their own calls, with no agent or team comparisons, and get a
     403 if they request another agent;
   * supervisors and admins see the tenant;
   * spans are limited to 366 days, and empty denominators return `null`, not 0%.
6. **Operations analytics page** (`/workspace/#/analytics`):
   * filters for date, language, team, agent and model version;
   * 6 KPI cards with fraction, source pill and definition;
   * an emerald/sage/graphite/amber trend chart with a text legend and a data table;
   * a mixed-model-version warning;
   * breakdown tables and drill-down;
   * a reconciliation line.
7. **Evidence tooling**: `scripts/benchmark_analytics.py` (20,000 synthetic calls, real HTTP,
   `EXPLAIN ANALYZE`), the STEP 29 preview seeding, and the browser test.

**Not done:**

* no CRM or verified outcome feed beyond reviews;
* no reviewer effort tracking;
* no historical team snapshots;
* no persistent metric snapshots (everything is as-of query time);
* no human usability study.

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_29 | STEP_29 | Compatible? |
|---|---|---|---|---|
| Dashboard metrics | Gradio history tab, no aggregation API | `GET /dashboard`: total / completed / failed / flagged / average QA (no denominators, AI and human not separated); `GET /dashboard/activity`: daily counts and languages | New `/analytics/summary` and `/analytics/calls`; 17 defined metrics with numerator, denominator, n and source; existing endpoints unchanged | Additive |
| Grain / denominators | Implicit | Implicit (averages over whatever rows matched) | Explicit per call; "analysed" = completed + flagged; failed excluded from rates; `null` for empty denominators | — |
| Verified outcomes | None | Reviews store transcript, speaker and QA overrides | `CorrectionPayload.resolution_outcome` (optional), reviewer control, approved-only counting | Older payloads validate (field defaults to `None`) |
| Teams | None | None | `users.team` (nullable), filter and breakdown, `Unassigned` bucket | Nullable column |
| Indexes | — | `ix_calls_tenant_processed`, `ix_calls_tenant_status` | Adds `ix_calls_tenant_owner_processed`, `ix_calls_tenant_language_processed`, `ix_calls_tenant_model_processed`, `ix_call_annotations_tenant_state`, `ix_users_tenant_team` | Additive; downgrade drops them |
| Schema guard | — | `SCHEMA_REVISION = "0005_call_review"` | `"0006_operational_analytics"` | Requires `alembic upgrade head` (additive) |
| Frontend | — | Overview dashboard | New route and nav item "Operations analytics"; Overview unchanged | Additive |
| HTTP API | Gradio | 47 paths | 49 paths | `test_api.py` path count 47 → 49 |

**Git** (`evidence/step29-20261204/git-*.txt`): the tracked and untracked changes are listed
there. `docs/api/openapi.json` was regenerated inside the container, and line endings were
restored to the repository's CRLF so the diff stays semantic.

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `services/api/analytics/__init__.py`, `definitions.py` | created | `Metric`, `CATALOGUE` (17), `BY_ID`, `SEGMENTS` (11) | Catalogue-documentation test |
| `services/api/analytics/contracts.py` | created | `AnalyticsFilters`, `MetricValue`, `BreakdownRow`, `TrendBucket`, `Reconciliation`, `AnalyticsSummary`, `AnalyticsCallRow`, `AnalyticsCallPage` | API tests, TS contract |
| `services/api/analytics/queries.py` | created | `window`, `call_rows`, `_measures`, `totals`, `by_status`, `breakdown`, `trend`, `turnaround_hours`, `duplicate_audio_calls`, `segment_condition`, `drilldown`, `default_window` | `tests/analytics` (7) |
| `services/api/analytics/router.py` | created | `analytics_router`, `filters_from`, `resolve_filters`, `summarise`, `ratio`, `nearest_rank`, `metric` | `tests/analytics` |
| `services/api/app.py` | modified | Includes the analytics router behind the existing principal dependency | API suite |
| `services/api/db/models.py` | modified | `User.team`, `ck_user_team`, 5 indexes | Migration and tests |
| `services/api/db/settings.py` | modified | `SCHEMA_REVISION` → `0006_operational_analytics` | Persistence suite |
| `migrations/versions/0006_operational_analytics.py` | created | Additive upgrade and safe downgrade | Applied to the isolated DB |
| `services/reviews/call_contracts.py`, `call_service.py` | modified | `resolution_outcome` field, kept by `edit` | `tests/reviews` (27) and the end-to-end analytics test |
| `apps/web/src/features/analytics/OperationsPage.tsx`, `operations.ts`, `operations.css`, `operations.test.tsx` | created | Page, helpers (`defaultFilters`, `query`, `percent`, `rate`, `trendPoints`, `metricMap`, `SERIES`), styles, 4 tests | Vitest and browser test |
| `apps/web/src/features/reviews/CallReviewPage.tsx` | modified | "Verified call outcome" select | Typecheck and lint |
| `apps/web/src/app/App.tsx`, `lib/api/client.ts`, `scripts/generate-api.mjs`, 4 generated files | modified | Route and nav (ChartBar icon); GET allowlist `analytics/(summary|calls)`; contracts | `api:check`, typecheck |
| `docs/api/openapi.json`, `tests/api/test_api.py` | modified | 49 paths | API test |
| `tests/analytics/{__init__,conftest,test_operational_analytics}.py` | created | Hand-computed dataset; 7 tests | Linux runner |
| `scripts/benchmark_analytics.py` | created | Seeds a 20k-call synthetic tenant, measures HTTP p50/p95, reconciles against SQL, `EXPLAIN ANALYZE` | Executed (§9) |
| `scripts/preview_workspace.py` | modified | Step 29 (port 8796) seeding; container host mode; `host.docker.internal` accepted only in that mode | Browser test |
| `tests/frontend/operations-analytics.mjs` | created | 5 scenarios, 7 screenshots, 7 axe scans | Executed |
| `infrastructure/test-runner/Dockerfile`, `README.md` | created | Linux test runner | Used for all backend runs |
| `docs/analytics/METRIC_DEFINITIONS.md` | created | Grain, scope, sources, every metric, comparability, reconciliation, limits | Test |
| Report, `PROGRESS.md`, `CURRENT_LIMITATIONS.md`, `evidence/step29-20261204/` | created/updated | Records | — |

## 4. Code explanation

**`call_rows` (the grain).**

* It selects from `calls`, joins the owner in `users` on `(tenant_id, id)` and outer-joins
  `call_annotations` on its unique `(tenant_id, call_id)`. That join can only ever produce
  one row per call.
* Verified fields use
  `CASE WHEN state='approved' THEN payload->>'resolution_outcome' END`, and likewise for the
  QA override and reviewed duration. Draft, submitted and rejected reviews can therefore
  never feed a verified metric.
* Language is `coalesce(nullif(trim(language), ''), 'Unknown')`.
* The scope applies `call_query(identity).whereclause`, i.e. the same tenant (and, for
  agents, owner) predicates as the call list, **directly on `calls`**. The first version
  used `calls.id IN (scoped subquery)`, and the benchmark exposed it (§9).
* Filters: `team='Unassigned'` maps to `team IS NULL`, `model_version_id='unknown'` maps to
  `IS NULL`, and dates map to `[start 00:00 UTC, end+1 00:00 UTC)`.

**`_measures`.** It builds named `count(*) FILTER (WHERE …)` expressions:

* `analysed = status IN ('completed','flagged_for_review')`;
* `ai_known = analysed AND resolution_status IN (labels)`;
* `verified = analysed AND verified_outcome IN (labels)`;
* agreement = `verified AND ai_known AND resolution_status = verified_outcome`;
* `count(DISTINCT coalesce(model_version_id,'unknown'))` drives comparability.

Each numerator is therefore a strict subset of its denominator, and both come from the same
scan. The same dictionary feeds `totals`, `breakdown` (GROUP BY a key) and `trend` (GROUP BY
the UTC day or week), so the three views cannot diverge.

**`summarise`.**

* Every metric is returned with its catalogue definitions.
* `ratio(n, d)` returns `None` when `d == 0`.
* `ai_qa_mean` is withheld, with a note, when more than one model version is in range.
* Turnaround is reported as p50/p95 (nearest rank) with n.
* Notes state what `reviewed_audio_minutes` and turnaround do **not** mean.

**Reconciliation.**

* `by_status` sums must equal `calls_total`, and so must the trend bucket sums. Both checks
  are computed by the server and returned.
* `/analytics/calls?segment=` reuses the same `call_rows` plus a segment predicate, so its
  `total` is by construction the metric's population. Tests verify this for all 11
  segments, plus equality with the existing `/api/v1/calls` total.

**Turnaround and duplicates.**

* Turnaround groups the immutable events per annotation:
  `min(created_at) FILTER (action='submit')` and
  `max(created_at) FILTER (action IN ('approve','reject'))`. It keeps rows where both exist
  and the decision is later.
* Duplicates are calls whose `analysis_jobs.audio_sha256` is shared with another call in
  scope.
* Both use JOINs to `call_rows`, for the reason given in §9.

**Role enforcement (`resolve_filters`).**

* Roles other than agent, supervisor or admin get 403.
* An agent asking for another `agent_id` gets 403.
* Agents get empty `by_agent` / `by_team`.
* Another tenant's token fails authentication or identity mapping (401/403).
* PostgreSQL RLS (`app.tenant_id`) remains a second wall under every query.

**UI.**

* Only non-empty filters are sent.
* `rate()` returns `null`, so chart lines show a gap rather than a false 0%.
* Each KPI's "View calls" requests the drill-down with the metric's own segment (unit
  test); breakdown row links add that row's dimension filter.

## 5. Imports and dependencies

No new package. Existing versions: SQLAlchemy 2.0.41, FastAPI 0.162.0, Pydantic 2.11.3,
psycopg 3.3.6, Recharts 3.10.1, React 19.3.1.

| Import | Origin | Why / where |
|---|---|---|
| `from sqlalchemy import case, and_, distinct, func, select, true, false, Date, Float, ColumnElement, Select, Subquery` | SQLAlchemy 2.0.41 (existing) | `case` for approved-only verified columns; `func.count().filter()` (PostgreSQL `FILTER`); `func.timezone` / `func.date_trunc` for UTC buckets; `func.extract('epoch')` for turnaround; `true` / `false` for the "all" / invalid segments. Used in `queries.py` |
| `from sqlalchemy.orm import Session, aliased` | SQLAlchemy | `aliased(User)` keeps the owner join explicit next to other `User` references |
| `CallAnnotation.payload["qa_override"]["score"].astext` | SQLAlchemy JSONB operators (`->`, `->>`) | Read verified fields without a schema change |
| `from pydantic import BaseModel, Field` | Pydantic | Response contracts with non-negative counts |
| `from fastapi import APIRouter, Depends, HTTPException, Query, Request` | FastAPI | Typed query validation (dates, UUID, bounded strings); a shared filter dependency |
| `dataclasses`, `typing.Literal`, `datetime` (`date`, `time`, `timedelta`, `UTC`) | stdlib | Catalogue records; UTC windows |
| Test-only: `sqlalchemy.update`, `text`, `Session`; existing `add_report`, `fixture_report`; review helpers | Existing | Seed the hand-computed dataset; end-to-end review flow |
| Benchmark: `jwt`, `cryptography` RSA, `TestClient`, `make_url` | Existing pins | Signed tokens and real HTTP; refuses a non-`test` database |
| Frontend: `recharts` `LineChart`/`Line`/`XAxis`/`YAxis`/`CartesianGrid`/`ResponsiveContainer` | Recharts 3.10.1 (existing) | Trend chart; `connectNulls={false}` keeps empty buckets as gaps |

## 6. Concepts

* **Grain:** the unit one row represents. Here it is one call. A metric "per agent" is the
  sum over that agent's calls, never over reviews or events, which would count a call once
  per edit.
* **Denominator:** what a percentage is "out of". Example from the test dataset: 8 calls
  with 1 failure, so AI QA coverage is 6 / **7** analysed calls, not 6 / 8. The failed
  call has no score because the pipeline failed, not because the agent did badly.
* **AI estimate vs verified:** the model labelled 3 of 6 analysed calls "resolved" (50%).
  Reviewers independently verified only 1 of 4 reviewed calls as resolved (25%). On the 4
  calls with both labels they agreed 3 times (75%). Showing a single "resolution rate"
  would hide that gap.
* **SQL aggregation with FILTER:** `COUNT(*) FILTER (WHERE x)` counts rows matching x in the
  same pass as the denominator, so there is one population and one scan.
* **Auditability:** each number links to the exact calls (drill-down). Verified values come
  from approved reviews whose events are append-only. The response records filters, scope,
  role and `generated_at`.
* **Comparability:** when the analysis model changes, AI QA scores may change meaning. Buckets
  with two versions are marked "mixed", and the blended mean is withheld (test: three versions
  give `null`; filtering to v1 gives 3.0).

## 7. Data, privacy and security

* **Data.** Synthetic only: the hand-computed 8-call test dataset, the 42-call preview
  tenant, and the 20,000-call benchmark tenant generated from `hashtext` seeds. No real
  calls, voices or names.
* **Privacy.** The analytics responses contain no transcript text. The drill-down returns
  ids, agent display names, language, status and labels; this is visible to supervisors for
  the tenant and to agents for themselves only.
* **Access.**
  * Signed RS256 identities and the restricted runtime database role, under RLS.
  * Agents cannot reach other agents' data (403, tested).
  * Another tenant's token is rejected (tested).
  * The benchmark refuses any database whose name lacks `test`.
* **Integrity.**
  * Verified metrics require `state='approved'`, which the database constraint
    `ck_call_annotation_independence` ties to an approver distinct from author and
    submitter.
  * Drafts and submissions do not count (end-to-end test).
* **Training:** none; this step only reads analysis records.

## 8. Verification

| Command (Linux runner unless stated) | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/analytics` | 0 | **7** | 0 | 0 | Hand-computed formulas, reconciliation (11 segments plus call list), scope, filters, missing values, model versions, status change, duplicate events, end-to-end verified outcome |
| `pytest tests/analytics tests/reviews` | 0 | **34** | 0 | 0 | Review workflow regression with the new field |
| `pytest tests -rfEs` (full, final code) | 1 | **565** | 21 (+10 errors) | 12 | `backend-tests.txt`; all failures environmental, listed by name below |
| `ruff check` / `ruff format --check` (Windows; 249 files) | 0 / 0 | — | — | — | `ruff.txt`, `format.txt` |
| `mypy` strict (Windows; does not import code; 108 files) | 0 | — | — | — | `mypy.txt` |
| `npm run lint` / `typecheck` / `api:check` | 0 | — | — | — | `frontend-*.txt` |
| `npm test` | 0 | **57** (9 files; 53 + 4) | 0 | 0 | `frontend-tests.txt` |
| `npm run build:review && build:workspace` | 0 | — | — | — | `OperationsPage` chunk 13.16 kB / 4.07 kB gzip |
| `node tests/frontend/operations-analytics.mjs` (preview in container) | 0 | **5 scenarios** | 0 | — | 7 screenshots, 7 axe scans with **0 violations**, no page errors |
| `python -m scripts.benchmark_analytics --calls 20000 --runs 20` | 0 | — | — | — | `analytics-benchmark.json` |

**Full-suite failures in the container, all unrelated to analytics:**

| Count | Tests | Cause |
|---|---|---|
| 15 | `tests/workers` | Redis / MinIO not running |
| 4 | Emotion evaluation | `scikit-learn` extra not installed |
| 1 | Runtime provisioning | Role-membership test; same failure as on Windows in STEP_27/28 |
| 11 | Repository fingerprint, dataset CLI | No `git` in the image; these passed on Windows in STEP_28 |

The seven LLM tests that failed on Windows (blocked `jiter` DLL) **pass** on Linux.

**Problems found during execution, and fixes:**

1. **Unmigrated-database guard.** 15 errors read "Run the reviewed Alembic migrations…"
   because `SCHEMA_REVISION` still said `0005`. Bumped to `0006`; this raised the pass count
   from 549 to 565.
2. **Turnaround query was quadratic.** `annotation.call_id IN (call_rows)` ran 10 minutes at
   100% CPU on 20,000 calls (a non-hashed subplan under RLS). Rewritten as JOINs, together
   with the duplicate query.
3. **Agent scope was slow.** 365-day p95 was 19.6 s because of `calls.id IN (owner-scoped
   subquery)`. Scope predicates are now applied directly: **84.6 ms**.
4. **Review service dropped the new field.** It rebuilt the payload field by field and lost
   `resolution_outcome`. Fixed and covered end to end.
5. **Smaller fixes:**
   * an `EXPLAIN` step needed `render_postcompile` for expanding `IN` parameters;
   * benchmark array parameters needed explicit casts;
   * an `ANALYZE` was added after the bulk seed, since stale statistics made the first
     scenario's p95 2.77 s;
   * the browser test needed a role-based selector and a separate agent context;
   * strict-TypeScript optional access and Ruff E501 issues were fixed;
   * three files whose CRLF line endings had been altered were restored.

## 9. Analytics

**A. Required KPIs on the synthetic preview tenant** (supervisor, 30 days ending
2026-12-04, as rendered and checked against the API by the browser test):

| Metric | Baseline before STEP_29 | Actual | Formula, sample and interpretation |
|---|---|---|---|
| **Coverage %**: human review coverage | Not available (dashboard had counts and mean QA only) | **14.6%** (6 of 41) | Approved reviews ÷ analysed calls (41 analysed of 45; 4 failed) |
| AI QA coverage | Not available | 92.7% (38 of 41) | Analysed calls with an AI score ÷ analysed |
| **Review minutes**: reviewed audio minutes | Not available | **20.7 min** (n = 6 approved reviews) | Σ attested audio duration ÷ 60; *not* reviewer effort. Turnaround p50 4 h, p95 7 h (n = 6), elapsed submit → decision |
| **Verified resolution %** | Not available | **50.0%** (3 of 6) | Approved reviews verified as resolved ÷ approved reviews with an outcome. The AI estimate for the same window is 56.1% (23 of 41), a different population and source |

These are synthetic fixtures for checking behaviour, not operational results. The hand-computed test
dataset gives exact values for every formula (§8), including coverage 6/7, verified
resolution 1/4, AI resolution 3/6, agreement 3/4, reviewed audio 4.25 min and turnaround
p50 2 h / p95 26 h.

**B. Scale and latency** (20,000 synthetic calls over 365 days in one tenant; 30 agents in
three teams plus unassigned; about 10% approved reviews. In-process HTTP with signed tokens,
restricted role and RLS. PostgreSQL container with a 512 MB limit. `ANALYZE` after seeding.
n = 20 runs each after one warm-up.)

| Scenario | Calls in scope | p50 | p95 | max | Reconciles |
|---|---:|---:|---:|---:|---|
| Supervisor, 30 days | 1,619 | 142 ms | 160 ms | 161 ms | status and trend ✓ |
| Supervisor, 365 days (53 weekly buckets) | 19,944 | 1,130 ms | 1,300 ms | 1,334 ms | ✓ |
| Supervisor, 90 days, team North | 1,294 | 109 ms | 139 ms | 161 ms | ✓ |
| Agent, 365 days (own calls) | 653 | 71 ms | **85 ms** (was 19.6 s) | 171 ms | ✓ |
| Drill-down "reviewed", 365 days | 1,879 | 85 ms | 98 ms | 101 ms | — |
| **API total vs direct SQL count, 365 days** | 19,944 vs **19,944** | | | | Equal |

`EXPLAIN (ANALYZE, BUFFERS)` of the 365-day totals query: **41 ms execution**. It uses
bitmap index scans on `ix_calls_tenant_status`, the new `ix_users_tenant_team` and the new
`ix_call_annotations_tenant_state`. A full-year tenant window legitimately reads all of the
tenant's rows. The composite owner, language and model indexes serve filtered queries.
Summary latency is the sum of about 10 queries, plus HTTP and JSON.

The single-tenant numbers are from a laptop container shared with other benchmark tenants
(about 60,000 rows overall). They are not a production capacity claim.

## 10. Questions and answers

1. **Why define metrics before dashboards?** Similar labels can hide different denominators.
   "Resolution 56%" (AI, out of 41 analysed calls) and "resolution 50%" (verified, out of 6
   reviewed calls) describe different populations. The API returns numerator, denominator,
   n and source with every value, and the UI prints "x of y" and the source pill.
2. **Why version QA rubrics?** Changing score weights invalidates direct historical
   comparisons. Here the rubric travels with `model_version_id`: mixed buckets are flagged
   and the blended AI QA mean is withheld (tested with three versions). A rubric change
   must ship as a new model version.
3. **Can an unresolved outcome be inferred perfectly?** No. CRM or reviewer verification is
   required. The AI label is an estimate; only an approved review's `resolution_outcome`
   counts as verified. AI–human agreement is measured (75% on the test dataset) rather than
   assumed.
4. **Why not count failed calls in coverage denominators?** A failed pipeline has no score
   for technical reasons. Counting it would make coverage look like an agent or reviewer
   problem. Failed calls are still counted and listed separately.
5. **How do you prove counts reconcile?** Three ways: the server checks status and trend
   sums against the total; every segment's drill-down total equals its metric population
   (11 segments tested); and the whole-tenant count equals the existing call list
   (10 = 10) and a direct SQL count at scale (19,944 = 19,944).
6. **What happens when a call's status changes later? (trade-off)** Numbers are computed at
   query time, so history changes too. In the test, a flagged → completed change moved the
   count with totals still reconciling. The trade-off: there is no frozen historical
   snapshot. Reports that must not change need persisted snapshots, which are future work.
7. **Why did the first version fail at scale even though tests passed?** The test dataset had
   10 calls, where any plan is fast. Under row-level security, PostgreSQL planned
   `IN (subquery)` as a per-row subplan. That cost 10 minutes for review turnaround and
   19.6 s for agent scope at 20,000 calls. JOINs and direct predicates fixed both. That is
   why the benchmark exists.
8. **Why "reviewed audio minutes" rather than "review minutes"?** The system records an
   attested playback of the full recording (STEP_24), not how long a person worked. Labelling
   it as effort would be false. Turnaround is shown separately and labelled as elapsed time
   including queueing.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Compute at query time | Materialised snapshots | Correctness first; snapshots later if reports must freeze |
| Team on `users` (current) | Team history table | Minimal additive schema; documented limitation |
| Verified outcome inside the approved review | Separate outcome table or CRM | Reuses independent-approval and audit guarantees |
| `null` for empty denominators | 0% | No data is not zero |
| Linux runner for backend | Disable Smart App Control | Host security unchanged; user's choice |

| Risk | Severity | Mitigation |
|---|---|---|
| Team reassignment rewrites team history | Medium | Add a team-membership history table before team KPIs drive decisions |
| Calls attributed to the uploader (`owner_user_id`), not necessarily the agent on the call | Medium | Capture the handling agent at intake (future step) |
| 365-day summary about 1.3 s p95 at 20,000 calls | Low–medium | Materialised daily aggregates if tenants grow by orders of magnitude |
| Windows SAC blocks unsigned wheels unpredictably | High for local dev | Keep using the Linux runner; consider signed builds or a non-SAC dev host |
| Runner lacks `git`, Redis, MinIO and `scikit-learn` | Low | Documented; run those suites on a host that has them |

**Next eligible step: STEP_30 — Generate evidence-grounded multi-call coaching.** It was not
started. Coaching should consume these metrics with their denominators. Per-agent coaching
must remain operator-scoped and must never present AI estimates as verified performance.

**Next safe command:**

```powershell
docker run --rm -v "${PWD}:/work" -e PROJECT28_TEST_ADMIN_URL_FILE=.local/step29_test_admin_url.docker -e PROJECT28_TEST_APP_URL_FILE=.local/step29_test_app_url.docker project28-test-runner:py311 tests/analytics -q
```

### Evidence checklist

- [x] Metric formulas documented (catalogue, `METRIC_DEFINITIONS.md`, completeness test).
- [x] Counts reconcile to the call list (11 segments, call list, SQL at 20,000 calls).
- [x] Authorized scope enforced (agent own-only, 403 on other agent, other tenant rejected,
  RLS).
- [x] AI estimates are separated from verified outcomes (sources; approved-only, tested end
  to end).
- [x] Missing values, duplicates, status changes and model versions are tested.
- [x] Real screenshots and accessibility scans; no secrets or PII committed. The exported
  CA, database URLs and passwords stay in `.local/`.

## 12. Preparation for the next step

STEP_30 can call `/analytics/summary` and `/analytics/calls` with `agent_id` (operators only)
to select evidence calls. It should preserve the source labels: coaching evidence must say
whether a finding is an AI estimate or a human-verified outcome.

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/analytics`: `OperationsPage.tsx`, `operations.ts`, `operations.css`; nav item "Operations analytics" (ChartBar icon); review page outcome control |
| Original Gradio and Overview | Unchanged |
| Palette | Canvas `#F6F6F3`, white cards. Trend lines: emerald `#1D5B49` (7.94:1 on white), sage `#5E8C4A` (3.94:1, dashed), graphite `#3F4A44` (9.23:1, dotted), amber `#A8651B` (4.62:1). Pills: human-verified `#245333`/`#E7F4DC` (7.78:1), AI estimate `#3F5A36`/`#EEF3EA` (6.84:1), records `#3F4A44`/`#F1F3EE` (8.26:1). Mixed-version note `#6F4513`/`#FFF4E0` (7.6:1). Active segment white on `#1D5B49` (7.94:1). No blue or pink |
| Truthful charts | Rates as % of each bucket's own denominator; gaps for empty buckets; a "mixed" marker; a data-table alternative; a dash pattern plus text legend, so colour is not the only cue |
| KPI definitions | Each card shows "x of y" or n, its source and an expandable definition |
| Filters, drill-down | Date, language, team, agent and model version (team and agent are operator-only). KPI → "View calls"; breakdown row → drill-down; links to call detail |
| Responsive | 1440 / 1024 / 390 px with no horizontal overflow; KPI grid 3 → 2 → 1 columns; filters wrap |
| Accessibility | 7 axe WCAG A/AA scans with **0 violations**. Labelled inputs; fieldset and legend for the dimension toggle (`aria-pressed`); table captions and `scope`; `role="note"` warning; focus outlines |
| Screenshots | [Supervisor 1440](evidence/step29-20261204/analytics-supervisor-1440.png), [1024](evidence/step29-20261204/analytics-supervisor-1024.png), [390](evidence/step29-20261204/analytics-supervisor-390.png), [drill-down](evidence/step29-20261204/analytics-drilldown-reviewed.png), [team North with trend table](evidence/step29-20261204/analytics-team-north-trend-table.png), [agent 1440](evidence/step29-20261204/analytics-agent-1440.png), [agent 390](evidence/step29-20261204/analytics-agent-390.png) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:**
  * the same shell (rounded light sidebar with the active item in green, search and
    profile bar);
  * rounded white KPI cards with large figures and small comparison text;
  * a chart card;
  * a table with a soft-gray header and pill statuses;
  * rounded filter controls and green primary buttons.
- **Intentional differences:**
  * KPI cards show numerators, denominators and source instead of week-over-week deltas.
    No fabricated trend arrows are shown, because small samples make deltas misleading.
  * A line chart of rates, with gaps, instead of the reference's bar chart.
  * Amber is used for the comparability warning and one trend series, as the step contract
    lists.
- **Tokens:** see §13 Palette.
- **Remaining gaps:**
  * daily rates are noisy with small synthetic samples (honest, but busy);
  * dates use the browser's locale format;
  * no saved filter presets;
  * no screen-reader user study.
