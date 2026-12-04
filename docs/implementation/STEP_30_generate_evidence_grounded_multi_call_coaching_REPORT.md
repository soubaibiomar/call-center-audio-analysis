# STEP_30 — Generate evidence-grounded multi-call coaching

**DONE — PASS WITH LIMITATIONS.** All three gates pass in real PostgreSQL, over HTTP and in
Chrome:

* every theme cites reviewed calls;
* no private data leaks across agents;
* supervisor edit and audit work.

Limitations:

* The default drafter is deterministic. The local-LLM path (`COACHING_DRAFTER=llm`) is
  implemented and tested with a fake structured-output model only, because there is no
  Ollama or Qwen on this machine.
* Approval rate and review time come from scripted test decisions, not human supervisors.

| Field | Value |
|---|---|
| Step / owner | STEP_30, ML (coaching engine, grounding) and Platform (API, workflow, UI). Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-04 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `8db2e78` (STEP_29) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11 + Node 24.22.3 + Chrome for the frontend. Backend, migrations, OpenAPI export and preview run in the Linux runner (`project28-test-runner:py311`), because Smart App Control blocks unsigned Python DLLs on this host (see STEP_29). PostgreSQL is `pgvector/pgvector:0.8.0-pg17`; isolated database `project28_step30_test_20261204_104912` at revision `0007_coaching_plans` |

No training, push, public deployment or model download took place. The schema migration
(`0007`) was applied only to the isolated test database.

During this step the user asked to chain steps automatically. STEP_31 starts after this
step's local commit.

## 1. Goal and plain-English explanation

**Goal:** advisory coaching plans built from *reviewed* patterns across several calls,
instead of judgments drawn from a single call or from unverified model guesses.

**What was built:**

1. **Coaching engine** (`src/agents/coaching.py`):
   * **Aggregation:** `detect_patterns` turns per-call rubric scores into candidate
     themes. A candidate needs at least **3 approved reviews and at least 50%** of the
     period's reviewed calls with the same dimension at ≤ 2 (improvement) or ≥ 4
     (strength).
   * **Drafting:** `TemplateCoach` is deterministic and the default. `LLMCoach` requests
     **structured output** (`CoachingDraft` schema: strengths, improvement themes, cited
     calls, exercise, confidence, abstain reason) through the existing
     `invoke_validated`, with a system prompt and **two few-shot examples** (one grounded
     theme, one abstention).
   * **Grounding:** `ground` drops any theme that has no matching repeated pattern, cites a
     call outside the evidence, cites fewer than 3 calls, cites a call that does not show
     the pattern, uses emotion or affect language, contains instruction-like text, or
     duplicates another theme. Confidence is capped by the support count (3–4 → low,
     5–7 → medium, ≥ 8 → high).
   * **Abstention:** when nothing survives, the plan carries an explicit abstain reason.
2. **Emotion exclusion by construction.**
   * Evidence comes only from the **immutable review snapshot** of approved reviews
     (`ReviewSnapshot`: transcript QA rubric scores and justifications) plus the reviewer's
     override and verified outcome.
   * `EvidenceCall` has no emotion field, so acoustic emotion predictions cannot reach a
     prompt, a theme or a decision.
   * Emotion wording in drafts or supervisor edits is refused (422).
3. **Persistence (migration `0007_coaching_plans`):**
   * `coaching_plans` holds a frozen evidence snapshot plus digest, versioned content, and
     draft/approved/rejected state with check constraints. A trigger makes scope and
     evidence immutable.
   * `coaching_plan_events` is append-only (UPDATE and DELETE blocked by trigger; the
     runtime role is granted `SELECT, INSERT` only).
   * Both tables use RLS.
   * `SCHEMA_REVISION` is bumped.
4. **Workflow API** (`services/coaching/`):

   | Route | Purpose |
   |---|---|
   | `POST /coaching/plans` | Generate a draft (operators) |
   | `GET /coaching/plans` | List plans |
   | `GET /coaching/plans/{id}` | Plan detail with resolved evidence and a currency check |
   | `PATCH /coaching/plans/{id}` | Wording or removal in draft; task status only after approval; citations never editable; rationale required |
   | `POST /coaching/plans/{id}/decisions` | Approve or reject with rationale; approve needs at least one grounded theme |
   | `GET /coaching/plans/{id}/history` | Audit trail |
   | `GET /coaching/metrics` | Process metrics (operators) |

5. **Coaching UI** (`/workspace/#/coaching`):
   * operator draft form (agent or team, UTC window);
   * plan list with neutral status badges;
   * themes with linked evidence calls (date, score, justification) and an exercise with
     task status;
   * a rationale-gated approve/reject;
   * an audit trail.

   Agents get a read-only view of their own approved plans. The former single-call view
   moved to `/coaching/calls`.
6. **Evaluation:** `scripts/benchmark_coaching.py` (12 labelled synthetic agents; template
   vs. a scripted adversarial drafter), the preview step 30 seeding, and the browser test.

**Not done:**

* no real-LLM drafting run (no local model on this machine);
* no human supervisor study, so approval rate and review time are not measured
  operationally;
* no later-outcome tracking of coaching effectiveness (STEP_31);
* no rubric version identifier separate from the model version.

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_30 | STEP_30 | Compatible? |
|---|---|---|---|---|
| Coaching | QA agent writes per-call feedback text (`src/agents/qa_scoring.py` prompt) | `/coaching` = `ReportWorkspace kind="coaching"`: one call's action items and clarity justification | Multi-call plans: aggregation, structured drafting, grounding, abstention, supervisor workflow; per-call view kept at `/coaching/calls` | Additive; the old view is still reachable |
| Evidence | — | Reviews with immutable snapshots (STEP_24); analytics (STEP_29) | Coaching reads **approved, train-partition** review snapshots only | Read-only use |
| Emotion | Not used | Experimental acoustic emotion (STEP_19–21), excluded from production analytics | Structurally absent from coaching inputs; emotion wording refused | — |
| Persistence | — | Schema `0006` | `0007`: `coaching_plans`, `coaching_plan_events` (RLS, triggers, grants); `SCHEMA_REVISION = 0007_coaching_plans`; runtime grants in `provision_runtime` | Additive; downgrade refuses if plans exist |
| API | Gradio | 49 paths | 54 paths | `test_api.py` 49 → 54 |

**Git:** `evidence/step30-20261204/git-*.txt`. `docs/api/openapi.json` was regenerated in the
container, with CRLF line endings restored.

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `src/agents/coaching.py` | created | `EvidenceCall`, `CandidatePattern`, `ThemeDraft`, `CoachingDraft`, `GroundedTheme`, `GroundingReport`, `CoachingResult`; `detect_patterns`, `TemplateCoach`, `LLMCoach` (`messages`, `draft`), `SYSTEM_PROMPT`, `FEW_SHOT`, `evidence_packet`, `ground`, `generate`, `cap_confidence`, `EMOTION`, `prompt_revision`, `digest` | `tests/coaching/test_engine.py` (14) |
| `services/coaching/{__init__,contracts,service,router}.py` | created | Request, view, edit and decision contracts; `reviewed_evidence`, `generate`, `visible`, `view`, `listing`, `edit`, `decide`, `history`, `metrics`; `coaching_router` | `tests/coaching/test_workflow.py` (4) |
| `services/api/db/models.py` | modified | `CoachingPlan`, `CoachingPlanEvent`; `Date` import | Migration and workflow tests |
| `migrations/versions/0007_coaching_plans.py` | created | DDL generated from the models, RLS, grants, immutability triggers, guarded downgrade | Applied to the isolated database |
| `services/api/db/settings.py`, `admin.py` | modified | Revision guard; runtime grants (events `SELECT, INSERT`; plans `SELECT, INSERT, UPDATE`) | Persistence suite |
| `services/api/app.py` | modified | `coaching_router`, `coach_from_env`, `create_app(coaching_coach=...)` | API suite |
| `tests/coaching/{__init__,conftest,test_engine,test_workflow}.py` | created | Engine and full HTTP/DB workflow | Linux runner |
| `tests/api/test_api.py`, `docs/api/openapi.json` | modified | 54 paths | API test |
| `apps/web/src/features/coaching/{CoachingPage.tsx,coaching.ts,coaching.css,coaching.test.tsx}` | created | Page, helpers, styles, 5 tests | Vitest and browser |
| `apps/web/src/app/App.tsx`, `lib/api/client.ts`, `scripts/generate-api.mjs`, generated files, `package.json` (lint scope) | modified | Route plus `/coaching/calls`; allowlists; contracts; `oxlint` now covers `src/features/coaching` | Typecheck, lint, `api:check` |
| `scripts/benchmark_coaching.py` | created | Labelled grounding evaluation | Executed (§9) |
| `scripts/preview_workspace.py` | modified | Step 30 (port 8798) seeding with real review snapshots | Browser test |
| `tests/frontend/coaching.mjs` | created | 5 scenarios, 7 screenshots, 7 axe scans | Executed |
| Report, `PROGRESS.md`, `CURRENT_LIMITATIONS.md`, `evidence/step30-20261204/` | created/updated | Records | — |

## 4. Code explanation

**`detect_patterns(evidence)`**

* Returns nothing when there are fewer than 3 reviewed calls.
* For each of the 5 rubric dimensions and each direction, it collects the calls with a
  score ≤ 2 (improvement) or ≥ 4 (strength), keeping the candidate when that count is ≥ 3
  **and** ≥ 50% of reviewed calls.
* Two thresholds together mean neither "three bad calls among thirty" nor "two of two"
  counts as a pattern.
* The candidate stores the exact supporting call ids, which grounding later requires
  citations to come from.

**`LLMCoach.messages`**

* `[SystemMessage(SYSTEM_PROMPT), Human(example 1 input), AI(example 1 output),
  Human(example 2 input), AI(example 2 output), Human(evidence_packet)]`.
* `evidence_packet` serialises only `call_id`, the five rubric scores and justifications
  (each at most 300 characters, already redacted at load), plus the candidate patterns.
* `draft` calls `invoke_validated(factory, CoachingDraft, …, max_attempts=2)`. That helper
  (STEP_11) uses `with_structured_output(schema, method="json_schema")` for Ollama,
  validates with Pydantic, retries once, and records a sanitised `ModelRun`.
* Any exception falls back to the template drafter, labelled
  `<name>_fallback_template`, so a model outage never blocks coaching.

**`ground(draft, evidence, patterns)`**

Each drafted theme is checked in order, and the first failing rule names the rejection:

1. Does a candidate exist for (kind, dimension)?
2. Are all cited ids in the evidence?
3. Are there ≥ 3 distinct citations?
4. Is every cited id among that pattern's supporting calls?
5. Is the text free of emotion terms (`EMOTION`)?
6. Is it free of injection signatures?
7. Is it not a duplicate?

Accepted themes then get:

* PII-redacted text;
* confidence equal to `min(drafter confidence, cap(support))`;
* a stable `theme_id` (`s1`, `i1`…);
* `task_status="not_started"` when an improvement carries an exercise.

**`reviewed_evidence` (service).** It selects `CallAnnotation` joined to `Call` for the
tenant with these filters:

* `state='approved'`;
* `partition='train'`, because evaluation items are hidden from supervisors under the
  STEP_24 rule;
* owner in the scope's agents;
* processing date in the window;
* call not expired;
* at most 20 calls, newest first.

Each row is validated with `ReviewSnapshot` and `CorrectionPayload`; malformed rows are
skipped, never guessed.

**Visibility (`visible`, `listing`).**

* Supervisors and admins see the tenant.
* An agent sees a plan only if it is `scope_type='agent'`, `agent_user_id = self` and
  `state='approved'`. Drafts, rejected plans, team plans and other agents' plans return 404.
* Generation, edits, decisions and metrics require an operator (403 otherwise).
* PostgreSQL RLS isolates tenants underneath.

**Edits and decisions.**

* `PlanEdit` addresses themes by id and can change title, summary, exercise, `remove` or
  `task_status`. There is **no field for citations**, so evidence links cannot be altered.
* Draft plans accept wording and removals; approved plans accept only task status (409
  otherwise); rejected plans accept nothing.
* Each change is validated (emotion, injection, PII), increments `revision`
  (`expected_revision` gives optimistic concurrency, 409 on conflict) and appends an event
  with the rationale, per-field changes and before/after content digests.
* A decision sets `decided_by` / `decided_at` / rationale, enforced by
  `ck_coaching_plan_decision`.
* `view` re-checks each frozen evidence row: is the review still approved, at the same
  revision? It then exposes `still_approved` per call and `evidence_current` for the plan.

**UI.**

* Default dates use lazy `useState` initialisers, because the React purity lint flagged
  reading the clock during render.
* Theme cards read their citations from the plan's frozen evidence, not from live data.
* Approve stays disabled until the rationale has at least 10 characters and at least one
  theme exists.
* Agent views hide all mutation controls.

## 5. Imports and dependencies

No new package. Existing versions: Pydantic 2.11.3, SQLAlchemy 2.0.41, FastAPI 0.162.0,
langchain-core 0.3.63, React 19.3.1, TanStack Query 5.105.0.

| Import | Origin | Why / where |
|---|---|---|
| `from pydantic import BaseModel, ConfigDict, Field` | Pydantic | Structured-output schema (`CoachingDraft`) and bounded theme fields; frozen `EvidenceCall` |
| `from langchain_core.messages import AIMessage, HumanMessage, SystemMessage` (lazy) | langchain-core | Few-shot conversation for `LLMCoach`; imported only when the LLM drafter is used |
| `from src.utils.structured_inference import invoke_validated` (lazy) | Local (STEP_11) | Schema-validated structured output with bounded retry and a sanitised model-run record |
| `from src.security.injection_detector import detect_injection`, `from src.security.pii_redactor import redact_pii` | Local | Injection screening and PII redaction of drafted and edited text |
| `hashlib`, `json`, `re`, `typing.Literal`/`Protocol` | stdlib | Evidence and content digests; emotion regex; typed dimensions; drafter protocol |
| `from services.reviews.call_contracts import CorrectionPayload, ReviewSnapshot` | Local (STEP_24/29) | The only evidence parsers |
| `from services.api.db.models import CoachingPlan, CoachingPlanEvent, CallAnnotation, Call, User` | Local | Persistence and scoped queries |
| `from src.agents.coaching import Coach, LLMCoach, TemplateCoach` (`app.py`) | Local | Drafter selection via `COACHING_DRAFTER` |
| Frontend: `useQueryClient` | TanStack Query | Invalidate workspace queries after mutations |
| Frontend: `defaultFilters` | Local (STEP_29 helper) | Single UTC default window |

**Alternatives considered:**

* Free-form LLM coaching without grounding: rejected, because it cannot be verified.
* Using acoustic emotion as a feature: rejected per the task, because of bias risk.
* Mutable citations in edits: rejected, because they would break the evidence link.

## 6. Concepts

* **Multi-call aggregation:** a single low score is an anecdote. Here a claim needs three
  or more reviewed calls and half of the period. Example from the preview: clarity scored
  2 on 4 of 6 reviewed calls → improvement theme; another agent with 2 reviewed calls →
  abstention ("Fewer than 3…").
* **LLM structured output:** the model must return JSON matching `CoachingDraft`. Pydantic
  validation rejects malformed output, and the code never parses free text.
* **Evidence grounding:** a citation is valid only if the cited call is in the frozen
  evidence **and** actually shows the claimed pattern. The benchmark's adversarial drafter
  proposed 30 themes; 24 were removed for the reasons in §9.
* **Human review:** a supervisor must approve, with a written rationale, before an agent
  sees anything. Edits are versioned, justified and append-only. Approved wording is
  frozen; only task progress continues.
* **Why exclude emotion:** acoustic emotion models can carry dialect and speaker bias
  (STEP_20 measured transfer issues), and an inferred "angry" label is not reviewed
  evidence.

## 7. Data, privacy and security

* **Data.** Synthetic only: test fixtures, 12 labelled benchmark agents, and the preview
  tenant. No real calls or people.
* **Privacy.** Agent plans contain only that agent's calls. Team plans are operator-only.
  Drafts are never shown to agents. Justifications are PII-redacted at load, and drafted
  or edited text is redacted again. The emotion marker planted in test reports
  (`UNVERIFIED-EMOTION-MARKER`, label "angry") is asserted absent from the API response.
* **Integrity.**
  * Evidence and scope are immutable by trigger.
  * Events are append-only: an UPDATE attempt raises, as tested.
  * The runtime role cannot UPDATE or DELETE events, nor DELETE plans.
  * Optimistic concurrency guards edits.
  * Evidence currency is shown when a cited review is later rejected (tested).
* **Model.** No training. LLM drafting is optional and local-only (the STEP_11 provider
  refuses remote endpoints).

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/coaching` (Linux runner, PostgreSQL 0007) | 0 | **17** | 0 | 0 | 13 engine tests (including 7 parametrised rejections) + 4 workflow tests |
| `pytest tests -rfEs` (full, Linux, 342 s) | 1 | **582** | 21 (+10 errors) | 12 | `backend-tests.txt`. Identical failing set to the STEP_29 baseline (565 passed): workers (15, no Redis/MinIO in the runner), emotion evaluation (4, sklearn absent), runtime provisioning (1, role-membership check needs a superuser-created role), dataset CLI git-ignore (1) and repository fingerprint (10 errors) need `git` in the image. +17 passes = the new coaching tests; no regression |
| `ruff check` / `format --check` (260 files) | 0 / 0 | — | — | — | `ruff.txt`, `format.txt` |
| `mypy` strict (113 files) | 0 | — | — | — | `mypy.txt` |
| `npm run lint` / `typecheck` / `api:check` | 0 | — | — | — | `frontend-*.txt` |
| `npm test` | 0 | **62** (10 files; 57 + 5) | 0 | 0 | `frontend-tests.txt` |
| Both builds | 0 | — | — | — | `CoachingPage` 12.16 kB / 3.95 kB gzip |
| `node tests/frontend/coaching.mjs` | 0 | **5 scenarios** | 0 | — | 7 screenshots, 7 axe scans, **0 violations**, no page errors |
| `python -m scripts.benchmark_coaching` | 0 | — | — | — | `coaching-benchmark.json` |

**Workflow tests prove:**

1. Every theme cites at least 3 calls, all from the agent's own approved, in-window
   reviews. An unreviewed call and another agent's reviewed call are never evidence, and
   the emotion marker is absent.
2. Agents cannot see drafts, other agents' plans or team plans, cannot generate or edit,
   and see only their own evidence.
3. The edit → 409 → approve → locked wording → task progress sequence works, the history
   is `generated, edited, approve, edited`, an emotion edit gets 422, the append-only
   trigger fires, and evidence currency becomes false once a cited review is rejected.
4. An abstained plan cannot be approved (422) but can be rejected. Metrics, and operator
   access to them, are checked.

**Problems found and fixed:**

* Two test-side mistakes: a few-shot message index, and fixtures that scored every
  dimension 4 and so correctly produced extra strength patterns.
* The history endpoint was wrapped in `PlanHistory` for the frontend schema validator.
* A React purity warning (clock read during render) was fixed.
* The adversarial benchmark initially never exercised the emotion rule; the emotional
  theme was moved onto a genuinely supported pattern.

## 9. Analytics

| Metric | Baseline | Actual | Sample / formula / interpretation |
|---|---|---|---|
| **Evidence support %** | No multi-call coaching existed (per-call text only) | Template drafter **100%** (6/6 proposed themes accepted). Adversarial drafter **20%** (6/30): 12 without a repeated pattern, 6 emotion-based, 3 under-cited, 3 citing calls outside the evidence | accepted ÷ proposed themes over 12 labelled synthetic agents. In both cases accepted themes had **precision 1.0 and recall 1.0** against ground truth, with abstentions correct (6/6) and 0 accepted themes with invalid citations. The adversarial drafter is scripted, not a real LLM |
| **Approval %** | — | Mechanism verified: 1 approved of 2 decided plans (50%) in the workflow test; preview run 1 approved, 1 abstained draft | approved ÷ decided plans (`/coaching/metrics`). Decisions were scripted by tests; **a human supervisor approval rate is not measured** |
| **Review time** | — | **Not measured** for humans. Test plans were decided within seconds of generation (p50 reported by `/coaching/metrics`) | `decided_at − created_at`, nearest-rank p50/p95. Meaningful only with real supervisors |
| Plan-level evidence currency | — | Flips to false when a cited review is rejected (tested) | Share of cited reviews still approved at the same revision |

## 10. Questions and answers

1. **Why multi-call context?** One call is too little evidence for a repeated-pattern claim.
   The engine requires at least 3 reviewed calls and at least half of the period; an agent
   with 2 reviewed calls gets an explicit abstention.
2. **Why avoid emotion-based scoring?** Emotion classifiers can have dialect and speaker
   biases. Here emotion is not in the evidence model at all, and emotion wording is refused
   in drafts (6 adversarial themes rejected) and in supervisor edits (422).
3. **What makes coaching measurable?** Tracking reviewed recommendations and later verified
   outcomes. Plans store task status and frozen evidence; STEP_29 supplies verified-outcome
   metrics. Measuring the effect is STEP_31's job.
4. **Why can't a supervisor edit citations?** Coaching must stay traceable to reviewed
   evidence. Wording can be improved, and a theme can be removed but never re-pointed at
   other calls. Evidence is frozen by a database trigger.
5. **What if the LLM invents a pattern? (trade-off)** Grounding drops it. The benchmark
   shows only 20% of the adversarial drafter's themes surviving, all of them true. The
   trade-off: strict thresholds also hide genuine but rare problems (for example one
   serious compliance lapse). Those belong in the per-call QA and compliance flow, not in
   pattern coaching.
6. **Why not show drafts to the agent?** A draft is an unreviewed machine output. Showing
   it would effectively give feedback before the human decision the task requires.
7. **What happens when the underlying evidence changes later?** The plan keeps its frozen
   snapshot (auditability) but marks each cited review as still approved or not, and
   shows a warning when the evidence is no longer current. Plans are not silently
   rewritten.
8. **Is confidence a probability?** No. It is a capped label driven by the number of
   supporting reviewed calls, so a model cannot assert "high" on thin evidence.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Template drafter by default | LLM by default | Works without a model; fully deterministic; the LLM is opt-in and grounded |
| Rubric snapshot from approved reviews as evidence | Live AI scores on any call | "Reviewed patterns, not unsupported judgments" |
| Thresholds of 3 calls and 50% | Statistical tests | Small samples; transparent rule; documented limitation |
| Separate plan events table | Reuse annotation events | Different lifecycle and grants |

| Risk | Severity | Mitigation |
|---|---|---|
| Rubric dimension scores are still AI scores (on reviewed calls) | Medium | Reviewers can override overall QA; a per-dimension override would strengthen this |
| Emotion regex is a word list | Low–medium | Emotion is absent from inputs anyway; the regex only guards wording |
| No real-LLM evaluation | Medium | Run `COACHING_DRAFTER=llm` with local Qwen on the GPU machine and repeat the benchmark |
| Team plans mix agents' calls | Low | Operator-only, tested |
| Approval and review metrics not human | Medium | STEP_31 evaluation with supervisors |

**Next step: STEP_31 — Evaluate coaching quality and intervention usefulness.** It starts
automatically after this commit, at the user's request.

### Evidence checklist

- [x] Every theme cites reviewed calls (engine, workflow, benchmark and browser).
- [x] No private cross-agent leakage (API tests and browser test with a second agent).
- [x] Supervisor edit and audit work (versioned edits, decisions, append-only events,
  currency).
- [x] Unverified emotion is excluded from decisions (structural plus rejection rules,
  tested).
- [x] Few-shot fixtures and unsupported-pattern abstention are tested.
- [x] Real screenshots and 0 axe violations; no secrets or PII committed.

## 12. Preparation for the next step

STEP_31 can measure coaching quality through:

* `/coaching/metrics` (support, approval, review time);
* plan task status;
* STEP_29 verified-outcome metrics before and after a plan's approval, for the same agent.

It must keep the same evidence rules and report small samples honestly.

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/coaching`: `CoachingPage.tsx`, `coaching.ts`, `coaching.css`; per-call view at `/coaching/calls` |
| Contract items | Individual and team history (plan list per agent or team); reviewed multi-call evidence (linked calls with score and justification); supervisor decision (rationale-gated approve/reject plus decision line); improvement tasks (exercise plus task status); **neutral status badges** (grey `neutral` pills; only "Approved" uses the light-green `positive` pill); **no confetti or celebratory effects** |
| Palette | `#F6F6F3` canvas, white cards, `#1D5B49` left border on improvement cards and on the active segment and plan, `#CBD8C5` border on strengths, neutral pills `#F1F3EE` / `#56645D`, amber `#FFF4E0` / `#6F4513` only for the stale-evidence warning. No blue or pink |
| Responsive | 1440 / 1024 / 390 px with no horizontal overflow; the list and detail stack below 900 px |
| Accessibility | 7 axe WCAG A/AA scans, **0 violations**. Labelled inputs; fieldset and legend for the scope toggle; `aria-current` on the selected plan; `role="alert"` errors; `role="note"` warning; native `details` for evidence and audit |
| Screenshots | [draft 1440](evidence/step30-20261204/coaching-draft-1440.png), [1024](evidence/step30-20261204/coaching-draft-1024.png), [390](evidence/step30-20261204/coaching-draft-390.png), [approved with audit](evidence/step30-20261204/coaching-approved-audit.png), [abstained](evidence/step30-20261204/coaching-abstained.png), [agent 1440](evidence/step30-20261204/coaching-agent-1440.png), [agent 390](evidence/step30-20261204/coaching-agent-390.png) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:** the same shell (light rounded sidebar, search and profile bar), rounded
  white cards, a green primary action, a segmented toggle, quiet typography and generous
  spacing.
- **Intentional differences:**
  * No KPI tiles or charts: coaching is evidence reading, not a scoreboard.
  * Themes use cards with a left accent rather than metric cards.
  * Status badges are deliberately neutral.
- **Tokens:** `#F6F6F3`, `#FFFFFF`, `#ECEEE8`, `#1D5B49`, `#CBD8C5`, `#F1F3EE`, `#56645D`,
  `#E7F4DC` / `#245333` (Approved), `#FFF4E0` / `#6F4513` (stale-evidence warning).
- **Remaining gaps:**
  * agent display names are not unique in the synthetic preview, so the list shows names
    with call counts;
  * no screen-reader user study.
