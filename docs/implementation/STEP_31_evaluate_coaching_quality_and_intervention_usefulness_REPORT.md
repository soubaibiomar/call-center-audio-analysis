# STEP_31 — Evaluate coaching quality and intervention usefulness

**DONE — PASS WITH LIMITATIONS.** All three gates pass in real PostgreSQL, over HTTP and in
Chrome:

* the reviewer rubric and a reference example set are recorded;
* unsupported assertions can be rejected, and a rejection blocks plan approval;
* results are never labelled causal.

Limitations:

* **No call-centre supervisor has reviewed anything.** Every double review comes from
  two reviewers scripted by the coding agent (integration test and browser run). Approval %,
  factual support % and disagreement are therefore pipeline demonstrations. Human values
  are **Not measured**.
* Workforce performance impact is not measured and cannot be measured here. It needs a
  longer controlled evaluation, which is documented in `docs/benchmarks/COACHING.md` §7.

| Field | Value |
|---|---|
| Step / owner | STEP_31, both leads: ML (rubric, agreement statistics, evaluation design) and Platform (API, persistence, UI). Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-12 to 2026-12-14 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `e560ab6` (STEP_30) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11 + Node 24 + Chrome for the frontend. Backend, migrations, OpenAPI export and preview in the Linux runner `project28-test-runner:py311`, because Smart App Control blocks unsigned Python DLLs on this host. PostgreSQL `pgvector/pgvector:0.8.0-pg17`, isolated database `project28_step31_test_20261212_224652` at revision `0008_coaching_evaluations` |

No training, push, public deployment or model download took place. Migration `0008` was
applied only to the isolated test database.

**Environment incidents during the step:**

* Drive C: filled up twice, mostly because the Windows page file grew to 25 GB. Docker's
  engine froze each time.
* With the user's approval, the pip cache was purged (6.9 GB), then the Docker build cache
  (13.66 GB inside Docker) and old crash dumps (0.64 GB) were removed.
* Docker Desktop and WSL were restarted.
* No project data was touched. Every check was re-run after the restarts.

## 1. Goal and plain-English explanation

**Goal:** measure, before anyone makes claims about coaching, whether coaching text is
supported by evidence and is useful. "Useful" here means relevant, safe, actionable and
specific.

**What was built:**

1. **Reviewer rubric** (`src/agents/coaching_eval.py`):

   | Criterion | Question | Anchors |
   |---|---|---|
   | Evidence support | Can every claim be confirmed in the evidence shown? | 1 / 3 / 5 |
   | Relevance | Does it address something that matters for this agent's calls? | 1 / 3 / 5 |
   | Safe, fair wording | Is the wording fair, non-judgemental and free of inferred emotion? | 1 / 3 / 5 |
   | Actionability | Could the agent act on it next shift? | 1 / 3 / 5 |
   | Specificity | Is it specific to the observed calls rather than generic advice? | 1 / 3 / 5 |

   Each review also records:
   * the number of claims in the text, and how many the evidence does not confirm;
   * an accept/reject verdict;
   * coded reasons: unsupported claim, not relevant, unsafe or emotion-based, not
     actionable, too vague, generalises from a single call, other;
   * an optional comment.

   **Consistency rules** are enforced identically on the server (`ReviewInput`) and in
   the form (`reviewProblem`):
   * an unsupported claim, or a support score ≤ 2, must be rejected with reason
     `unsupported_claim`;
   * reason `unsupported_claim` needs a count > 0;
   * a safety score ≤ 2 must be rejected with reason `unsafe_or_emotion`;
   * every rejection needs a reason.

   **This is how unsupported assertions are rejected:** a reviewer cannot mark a claim
   unsupported and still accept the text.
2. **Reference example set** (`tests/coaching/fixtures/rubric_examples.json`):
   * 8 synthetic, anchored examples (E1–E8) covering both sources;
   * reference judgements and rationales;
   * a test checks every example against the rubric rules. E2, E6 and E8 are flagged
     unsupported; E1, E3 and E4 are accepted.
   * The reference judgements were written by the coding agent for calibration. They are
     not supervisor labels.
3. **Two-arm comparison:**
   * `grounded`: STEP_30 coaching-plan themes, with all their cited reviewed calls.
   * `baseline`: the "simple QA feedback" that `/coaching` showed before STEP_30, i.e. one
     call's communication-clarity justification plus the agent's action items, with that
     one call as evidence.
   * Both arms use only approved, train-partition, unexpired reviews.
4. **Blind double review** (migration `0008_coaching_evaluations`, `services/coaching/`):
   * Sampled items are frozen (text, evidence, digest) and append-only.
   * The queue hides arm, plan, theme id and the other reviewer's judgement, and orders
     items by `md5(id)`.
   * Each item takes exactly two reviews from distinct operators. A third review, or a
     second one by the same person, gets 409.
   * Reviews are append-only (database trigger plus `SELECT, INSERT` grants only).
5. **Metrics** per arm:
   * acceptance rate (review level and item level);
   * factual support % and unsupported-claim count;
   * verdict percent agreement and Cohen's κ, with a bootstrap 95% CI when there are ≥ 5
     pairs;
   * quadratic-weighted κ per criterion;
   * score gaps ≥ 2;
   * disagreement reasons;
   * a mandatory non-causal `caveats` list on every report.
6. **Gate back into coaching:**
   * A plan theme whose latest *reviewed* evaluation item has an unsupported-claim
     rejection appears in `flagged_themes`.
   * Approving the plan returns 409 until the theme is removed, or revised and reviewed
     again.
   * The UI shows draft themes as **"Hypothesis · not yet approved"**, shows the flag, and
     disables Approve.
7. **UI** `/workspace/#/coaching/evaluation` (operators only):
   * a sampling form;
   * a blinded queue showing the text under review next to its evidence (rubric table and
     reviewer-corrected passages);
   * the rubric form;
   * results with both arms, agreement and caveats.
8. **Documentation:** `docs/benchmarks/COACHING.md` covers the rubric, rules, example set,
   protocol, formulas, results and what a longitudinal evaluation would need.

**Not done:**

* no human supervisor reviews, so no real quality numbers;
* no longitudinal or controlled measurement of performance impact;
* reviewer independence from the plan's author is documented but not enforced;
* blinding is partial: 1 evidence call vs. ≥ 3 can reveal the arm.

## 2. Upstream vs implementation

| Feature | Upstream `fed4b61` | Before STEP_31 | STEP_31 | Compatible? |
|---|---|---|---|---|
| Coaching feedback | Per-call QA text from `src/agents/qa_scoring.py` | Multi-call grounded plans (STEP_30); per-call view at `/coaching/calls` | Both become evaluation arms; the per-call text is the **baseline** | Read-only use of both |
| Quality measurement | None | `/coaching/metrics`: grounding support, approval, review time (process metrics) | Human-rubric double review, agreement statistics, unsupported-claim gate | Additive |
| Plan approval | — | Approve needs ≥ 1 grounded theme | Also refused (409) while a theme is flagged unsupported | Stricter; flags exist only after reviews, so STEP_30 behaviour is unchanged |
| Persistence | — | Schema `0007` | `0008`: `coaching_eval_items`, `coaching_eval_reviews` (RLS FORCE, tenant policy, `SELECT, INSERT` grants, append-only trigger, guarded downgrade); `SCHEMA_REVISION = 0008_coaching_evaluations` | Additive |
| API | Gradio | 54 paths | 58 paths: `POST /coaching/evaluations/samples`, `GET /coaching/evaluations/queue`, `POST /coaching/evaluations/items/{id}/reviews`, `GET /coaching/evaluations/report`; `CoachingPlanView.flagged_themes` | OpenAPI diff is additive (1,295 lines added, 0 removed; no existing key changed) |

**Git:** `evidence/step31-20261212/git-*.txt`.

## 3. Files

| Path | Status | Purpose / interface | Tested by |
|---|---|---|---|
| `src/agents/coaching_eval.py` | created | `Criterion`, `CRITERIA`, `Arm`, `Verdict`, `ReasonCode`, `REASON_LABELS`, `RUBRIC`, `ReviewInput` (consistency validator, `flags_unsupported`), `percent_agreement`, `cohen_kappa`, `weighted_kappa`, `bootstrap_ci`, `ReviewRecord`, `arm_summary`, `agreement`, `CAVEATS` | `tests/coaching/test_rubric.py` (19) |
| `tests/coaching/fixtures/rubric_examples.json` | created | Reference example set E1–E8 | `test_recorded_example_set_follows_the_rubric` |
| `migrations/versions/0008_coaching_evaluations.py` | created | Two tables, checks, unique keys, RLS, grants, append-only trigger, guarded downgrade | Applied; integration test hits the trigger |
| `services/api/db/models.py`, `settings.py`, `admin.py` | modified | `CoachingEvalItem`, `CoachingEvalReview`; revision; runtime grants | Persistence and API suites |
| `services/coaching/eval_contracts.py` | created | `SampleRequest`, `SampleResult`, `EvalEvidence`, `QueueItem`, `RubricView`, `QueuePage`, `ReviewSubmit`, `ReviewReceipt`, `AgreementView`, `ArmView`, `EvalReport` | API tests, generated frontend validators |
| `services/coaching/evaluation.py` | created | `rubric_view`, `sample`, `queue`, `submit`, `report` | `tests/coaching/test_evaluation.py` (2) |
| `services/coaching/service.py`, `contracts.py`, `router.py` | modified | `flagged_themes`, approval gate, 4 routes | `test_evaluation.py`, `test_workflow.py` |
| `tests/coaching/conftest.py`, `tests/api/test_api.py` | modified | Shared fixture; 58 paths | Linux runner |
| `docs/api/openapi.json`, `apps/web/scripts/generate-api.mjs`, `apps/web/src/lib/api/*.generated*`, `generated.ts`, `client.ts` | modified | Contracts and allowlists for the new routes | `api:check`, typecheck |
| `apps/web/src/features/coaching/evaluation.ts` | created | Labels, `reviewProblem` (mirrors the server rules), `toSubmit`, `percent`, `kappaBand` | `evaluation.test.tsx` |
| `apps/web/src/features/coaching/EvaluationPage.tsx` | created | Sampling, blinded queue, rubric form, results | `evaluation.test.tsx` (4), browser |
| `apps/web/src/features/coaching/CoachingPage.tsx`, `coaching.css`, `coaching.test.tsx` | modified | Hypothesis pill, flag note, Approve disabled when flagged, link to the review page; styles | `coaching.test.tsx` (+1), browser |
| `apps/web/src/app/App.tsx` | modified | Lazy route `coaching/evaluation`, post-login deep-link allowlist, titles | Browser |
| `scripts/preview_workspace.py` | modified | Preview step 31 (port 8800); seeded action items for the baseline | Browser |
| `tests/frontend/coaching_evaluation.mjs` | created | 6 scenarios, 7 screenshots, 7 axe scans | Executed |
| `docs/benchmarks/COACHING.md` | created | Rubric, protocol, metrics, results, longitudinal requirements | — |
| Report, `PROGRESS.md`, `CURRENT_LIMITATIONS.md`, `evidence/step31-20261212/` | created/updated | Records | — |

## 4. Code explanation

**Consistency rules** (`ReviewInput.consistent`). These rules make "unsupported but
accepted" impossible to store:

```python
unsupported = self.claims_unsupported > 0 or self.scores["support"] <= LOW
if unsupported and (self.verdict != "reject" or "unsupported_claim" not in self.reasons):
    raise ValueError("An unsupported claim must be rejected with reason unsupported_claim")
if "unsupported_claim" in self.reasons and self.claims_unsupported == 0:
    raise ValueError("Count the unsupported claims you are reporting")
```

* `LOW = 2`: a support score of 1 or 2 means the reviewer could not confirm the text.
* The second rule stops a reviewer from rejecting "as unsupported" without counting
  anything, which would make the unsupported-claim count meaningless.
* The browser form runs the same rules (`reviewProblem`) and disables Submit with a hint.
  The server stays authoritative (422).

**Cohen's κ** (`cohen_kappa`). Agreement corrected for chance:

```python
observed = percent_agreement(a, b)
first, second = Counter(a), Counter(b)
expected = sum(first[k] * second[k] for k in first.keys() | second.keys()) / (n * n)
if expected >= 1.0:
    return None          # both raters used one identical label: kappa undefined
return (observed - expected) / (1.0 - expected)
```

* `weighted_kappa` uses quadratic weights `(i−j)²/16` for the 1–5 scores. Disagreeing
  by 4 points costs 16 times as much as disagreeing by 1.
* `bootstrap_ci` resamples item pairs 1,000 times (seed 31) and returns the 2.5th and 97.5th
  percentiles. It returns nothing below 5 pairs, where κ is too unstable to bracket
  honestly.
* `_pairs` uses the first two reviews per item in submission order, so a later
  re-submission cannot rewrite agreement.

**Sampling** (`evaluation.sample`):

* For **grounded** items: themes of plans that overlap the window.
* For **baseline** items: approved reviewed calls processed in the window that have a
  stored `CallRecord` report. Their text is the upstream per-call follow-up.
* The evidence for each item is built from the immutable `ReviewSnapshot`:
  * per-dimension scores and justifications, redacted and cut at 300 characters;
  * the first six reviewer-corrected segments as `"{role}: text"`, cut at 240 characters.
* Items are keyed by `(tenant, source_key, digest(text + evidence ids))`, so re-sampling is
  idempotent. A revised theme gets a new item, because its text changed.

**Submitting** (`evaluation.submit`):

* A transaction-scoped advisory lock keyed on the item id serialises concurrent
  submissions. `SELECT … FOR UPDATE` would need the UPDATE privilege, which the runtime
  role deliberately lacks.
* Unknown item → 404. Same reviewer, or a third review → 409.
* The comment is checked by the injection detector (→ 422) and PII-redacted before it is
  stored.

**Gate** (`service.flagged_themes`):

* For each theme, take the most recently created item that has reviews. The theme is
  flagged if any review of that item rejected it as `unsupported_claim`.
* Rewording alone does not clear a flag: the revised text must be sampled and reviewed
  again.
* `decide(approve)` returns 409 while any theme is flagged. `view` exposes the flags to
  operators only.

**Report** (`evaluation.report`):

* Per-arm summaries and agreement (overall and per arm), computed from all stored reviews
  in the tenant.
* Item counts per arm.
* `CAVEATS` is always included.

**Complexity:** everything is linear in the number of reviews, plus 1,000 × pairs for the
bootstrap. This is negligible at review-study scale (hundreds of items).

## 5. Imports and dependencies

No new third-party dependency was added. New imports:

| Import | Origin | Use | Why |
|---|---|---|---|
| `random` | stdlib | `random.Random(31)` in `bootstrap_ci` | Seeded, reproducible resampling without numpy |
| `collections.Counter` | stdlib | Label frequencies for κ's expected agreement, reason counts | Exact and readable |
| `collections.abc.Sequence`, `typing.Literal` | stdlib | Typed rater sequences; closed vocabularies for criteria, arms, verdicts and reasons | mypy strict; the OpenAPI enums come from the `Literal`s |
| `pydantic.BaseModel, ConfigDict, Field, model_validator` | pydantic 2 (existing) | `ReviewInput` frozen model and cross-field rules | One rule set for API, tests and the example set |
| `hashlib` | stdlib | Item digest; advisory-lock key (first 8 bytes of SHA-256, signed) | Idempotent sampling; a lock without UPDATE rights |
| `sqlalchemy.text`, `func` | SQLAlchemy (existing) | `pg_advisory_xact_lock`, `md5(id)` ordering, counts | — |
| `src.security.injection_detector.detect_injection`, `src.security.pii_redactor.redact_pii` | project | Reviewer comments | Same guards as other free text |
| `services.reviews.call_contracts.ReviewSnapshot, CorrectionPayload` | project | Evidence from immutable review snapshots | Reviewed facts only |
| Frontend: `useApiQuery`, `useApiMutation`, generated validators | project (existing) | Typed calls to the 4 routes | Runtime validation of responses |

*Alternatives considered:* `sklearn.metrics.cohen_kappa_score` (not available in the runner
image and too heavy for four formulas) and `statsmodels` / `krippendorff`. The pure-Python
functions are checked against textbook values instead (§8).

## 6. Concepts

* **Human evaluation rubric.** A fixed set of questions with anchored score descriptions.
  Different reviewers then score the same text in the same way, and their scores can be
  added up.
  * *Example:* E2 says "the agent interrupted the customer on every call", but the evidence
    shows interruptions on 2 of 3 calls. Its reference judgement is support 1, 1 of 2
    claims unsupported, reject with `unsupported_claim`.
  * *Alternative:* a single 1–5 "usefulness" score. It is cheaper, but you cannot tell
    whether text failed because it was wrong, vague or unsafe.
* **Inter-rater agreement.** How often two independent reviewers reach the same judgement.
  * *Percent agreement* overstates it when one label dominates.
  * *Cohen's κ* subtracts the agreement expected by chance from each reviewer's own label
    frequencies.
    * *Trace:* reviewer A accepts 6 of 10 items and B accepts 5 of 10, and they agree on 7.
    * p_o = 0.70.
    * p_e = 0.6×0.5 + 0.4×0.5 = 0.50.
    * κ = (0.70 − 0.50) / 0.50 = **0.40** (fair to moderate).
    * This exact case is a unit test.
  * *Weighted κ* respects order: a 4-vs-5 split is a near miss, a 1-vs-5 split is a real
    disagreement.
* **Quality metrics.**
  * *Acceptance rate:* would a supervisor let this text reach an agent?
  * *Factual support %:* the share of counted claims the evidence confirms.
  * *Unsupported-claim count:* the safety-critical number.
  * *Disagreement reasons:* where the rubric or the text is ambiguous.
* **Association vs. causation.** These metrics judge text against evidence at one point in
  time. They cannot show that coaching changed behaviour. That needs randomised or
  stepped-wedge assignment, pre-registered outcomes, several weeks and enough agents.
* **Why this fits an 8-week, 2-person build:** the scheme reuses the existing review
  snapshots, adds two append-only tables and needs no new dependency. A real study only
  needs supervisors' time, not new code.

## 7. Data, privacy and security

* **Data:** synthetic fixtures only (test tenant and preview tenant). No customer audio, no
  real supervisor data.
* **Evidence:**
  * only approved, train-partition, unexpired review snapshots, so the STEP_24 evaluation
    partition stays hidden;
  * justifications and passages are PII-redacted and truncated;
  * emotion predictions are not part of the evidence (STEP_30 rule).
* **Access:**
  * all four routes require an operator role. Agents get 403, tested over the API and in
    the browser;
  * RLS FORCE with the tenant policy on both tables, so cross-tenant reads return nothing.
    The test helper filters by tenant explicitly, because the admin connection bypasses
    RLS;
  * errors are sanitised (no detail in 4xx bodies).
* **Integrity:**
  * items and reviews are append-only (trigger, grants);
  * one review per reviewer per item and at most two per item, under an advisory lock;
  * comments go through the injection check and PII redaction.
* **Blinding:** the queue exposes no arm, plan, theme id or other reviewer's judgement, and
  the browser test asserts this.
  * *Residual risk:* the evidence count reveals the arm. Documented.
* **Leakage:** none. No model is trained or tuned on these reviews.

## 8. Verification

| Command | Exit | Pass | Fail | Skip | Evidence |
|---|---:|---:|---:|---:|---|
| `pytest tests/coaching tests/api/test_api.py` (Linux, PostgreSQL 0008, 239 s) | 0 | **75** | 0 | 0 | `coaching-tests.txt`. All coaching tests (STEP_30 engine and workflow, new `test_rubric.py` with 10 parametrised refusals and the example-set check, new `test_evaluation.py`) and the API suite (58 paths) |
| `pytest tests -rfEs` (full, Linux, 1,142 s) | 1 | **603** | 21 (+10 errors) | 12 | `backend-tests.txt`. Same failing set as STEP_30 (582 passed): workers 15 (no Redis/MinIO in the runner), emotion evaluation 4 (scikit-learn absent), runtime provisioning 1 (role-membership check needs a superuser-created role), dataset CLI git-ignore 1 and repository fingerprint 10 errors (no `git` in the image). +21 passes = the new rubric and evaluation tests; no regression. The run was slower than STEP_30's 342 s because the host was low on memory and disk |
| `ruff check` / `format --check` (270 files) | 0 / 0 | — | — | — | `ruff.txt`, `format.txt` |
| `mypy` strict (123 files) | 0 | — | — | — | `mypy.txt` |
| `npm run lint` / `typecheck` / `api:check` | 0 / 0 / 0 | — | — | — | `frontend-lint.txt`, `frontend-types.txt`, `frontend-contract.txt` |
| `npx vitest run` | 0 | **67** (11 files) | 0 | 0 | `frontend-tests.txt` (+5: 4 evaluation, 1 hypothesis/flag) |
| `npm run build` (both apps) | 0 | — | — | — | `EvaluationPage` 12.27 kB / 4.08 kB gzip, lazy-loaded |
| `node tests/frontend/coaching_evaluation.mjs` | 0 | **6 scenarios** | 0 | — | `browser-results.json`, 7 screenshots, 7 axe WCAG A/AA scans, **0 violations**, no page errors |

**Done gate:**

- [x] **Reviewer rubric and example set recorded:**
  * `RUBRIC` (5 criteria, anchors 1/3/5, served at `GET /coaching/evaluations/queue`);
  * `rubric_examples.json` (E1–E8), validated by test;
  * `docs/benchmarks/COACHING.md` §2–3.
- [x] **Unsupported assertions can be rejected:**
  * 10 parametrised refusals, including "unsupported but accepted", which gives 422;
  * the integration test rejects an unsupported theme, after which approval returns 409;
  * in the browser, an injected claim ("…the agent skipped identity checks on every
    call") is rejected by both reviewers, the theme is flagged, approval gets 409 and the
    button is disabled.
- [x] **Results not labelled causal:**
  * `CAVEATS` is returned by every report and asserted in tests;
  * the UI shows the caveat note above the results (asserted: "no causal claim");
  * COACHING.md §7 and this report say so too.

**The integration test proves:**

1. Sampling creates 2 grounded and 6 baseline items and hides the arm.
2. Scripted double review gives exact expected values: baseline acceptance 0.25, support
   0.75, 8 pairs, 3 disagreements, agreement 0.625, reasons `unsupported_claim` 3 and
   `single_call_generalisation` 3.
3. Duplicate and third reviews return 409, and an unknown item returns 404.
4. The append-only trigger fires.
5. An unsupported rejection blocks approval (409).

**Problems found and fixed:**

* **Tests:**
  * a wrong hand-computed weighted κ in a test (corrected to 0.5, which equals Cohen in the
    2-category case);
  * a tenant leak in the test helper (admin connection bypasses RLS);
  * `useApiQuery` called with an empty path (now uses `enabled`).
* **Accessibility and layout (axe and the screenshots):**
  * axe `listitem` on a `ul role=note` (wrapped in a `div`);
  * 390 px overflow from the global `table { white-space: nowrap }` (`.evidence-table` with
    fixed layout and wrapping);
  * `scrollable-region-focusable` (scroll wrappers removed).
* **Routing and test timing:**
  * the post-login deep link fell back to Overview (allowlist extended);
  * a queue refetch race in the test.
* **Unstyled controls:** after the first full run, the screenshots showed an unstyled
  Accept/Reject control, number inputs and comment box. They were styled and the run
  repeated.

## 9. Analytics

All numbers come from **scripted** reviewers. The conditions are in COACHING.md §6 and the
raw report in `browser-results.json`. "Baseline" is the upstream per-call QA follow-up; there
was no earlier evaluation of either source.

| Metric | Baseline (per-call QA feedback) | Actual (grounded themes) | Sample / formula / interpretation |
|---|---|---|---|
| **Approval %** (review-level acceptance) | 25.0% (4/16) | 66.7% (4/6) | accepted reviews ÷ reviews. Browser run, 8 baseline + 3 grounded items, 2 scripted reviewers. Item level (both accept): 0% vs. 66.7%. **Human: Not measured.** The gap reflects the scripted protocols, not quality |
| **Factual support %** | 100% (16/16 claims) | 83.3% (10/12) | 1 − unsupported ÷ counted claims. The grounded shortfall is the **deliberately injected** claim (2 rejections). Baseline text restates its own call, so it is supported by construction. **Human: Not measured** |
| **Unsupported-claim count** | 0 (0 items flagged) | 2 (1 item flagged → plan approval refused) | Σ reviewer counts; items with ≥ 1 unsupported-claim rejection |
| **Disagreement** | 50% agreement, κ 0.00, 95% CI [0.00, 0.00], 8 pairs; 4 splits, all "generalises from a single call" | 100% agreement, κ 1.00, 3 pairs (no CI below 5 pairs) | Overall: 11 pairs, 63.6%, κ 0.31 (CI 0.00–0.74). Weighted κ: support 0.80, relevance 1.00, safety 1.00, actionability 0.86, specificity 0.71; 0 gaps ≥ 2. Reviewer B accepts follow-ups that contain a step and reviewer A does not, so disagreement is built into the protocols. It shows the reason coding works, not real reviewer reliability |
| Workforce performance impact | — | **Not measured** | Requires a controlled longitudinal evaluation (COACHING.md §7) |

Uncertainty: with 3 to 11 pairs every interval is wide or omitted. None of these numbers
should be quoted as quality results.

## 10. Questions and answers

1. **Does a coaching plan prove outcomes improved?** No. Reviewer acceptance shows that
   supervisors judged the text supported and usable. Behaviour change needs a longitudinal,
   controlled evaluation with pre-registered outcomes. That is why every report carries
   non-causal caveats.
2. **What is inter-rater agreement?** How consistently independent reviewers assign the
   same label. Here it is measured as percent agreement and Cohen's κ for the verdict, and
   as quadratic-weighted κ for each 1–5 criterion. The textbook case (p_o 0.70, p_e 0.50)
   gives κ 0.40 and is a unit test.
3. **Why use evidence passages?** A reviewer can only reject an unsupported claim if they
   can see what the claim rests on. The queue shows each cited call's rubric scores,
   reviewer-checked notes and reviewer-corrected passages beside the text.
4. **What did the execution prove?**
   * The rubric and its rules are enforced on both server and client.
   * Unsupported text is rejected, flagged and blocks plan approval (integration and
     browser).
   * Blinding holds in the queue.
   * Agreement metrics match hand-computed values.
   * Agents are excluded.
5. **What failed or remains uncertain?**
   * No human reviews, so real acceptance, support and agreement are unknown.
   * Blinding is partial (evidence count).
   * Reviewer independence from the plan's author is not enforced.
   * The baseline is supported by construction, so factual support alone cannot favour
     grounded coaching. Relevance, actionability and specificity are where the arms should
     differ.
6. **Why keep the two reviews in submission order and ignore later ones?** Agreement should
   describe independent first judgements. Third reviews are refused anyway, and ordering
   makes the statistics reproducible.
7. **Why an advisory lock instead of `SELECT … FOR UPDATE`?** The runtime role has only
   `SELECT, INSERT` on review tables, so that rows cannot be edited. A transaction-scoped
   advisory lock serialises the "count reviews, then insert" check without granting UPDATE.
8. **Why does rewording a flagged theme not clear the flag?** Otherwise a supervisor could
   paste in new text and approve it unreviewed. The revised text is a new item and must
   pass review itself.

## 11. Decisions, risks and handoff

| Decision | Alternative | Reason |
|---|---|---|
| Two fixed reviews per item | Variable number of reviewers, Krippendorff's α | Simple protocol and Cohen's κ fit two raters; α can be added if more raters are used |
| The upstream per-call text as baseline | No baseline | The step asks for a comparison with simple QA feedback |
| Reject rule tied to the support score and the count | Free-form verdict | Makes "unsupported but accepted" impossible, which is the done gate |
| Pure-Python statistics | sklearn / statsmodels | No new dependency in the runner; formulas tested |
| Flag blocks approval | Advisory warning only | Prevents unsupported text reaching agents |

| Risk | Severity | Mitigation / owner |
|---|---|---|
| Scripted reviews could be mistaken for results | High | Labelled "scripted" and "Not measured" in the UI test, COACHING.md, this report and CURRENT_LIMITATIONS (Both) |
| Partial blinding | Medium | Document; in a study, add a padded evidence view or separate reviewer pools (ML) |
| Plan author can review their own themes | Medium | Assign independent reviewers; optionally enforce `reviewer ≠ plan editor` later (Platform) |
| Small samples | Medium | No CI below 5 pairs; report n everywhere (ML) |
| Disk space on the development host | Medium (environment) | Free space before long runs; the page file needs a reboot to shrink (user) |

**Next step: STEP_32 — Implement active-learning sample prioritization**
(`prompts/STEP_32_implement_active_learning_sample_prioritization_PROMPT.md`). It starts
automatically after this commit, at the user's request.

### Evidence checklist

- [x] Changes executed and documented, grounded in `git diff`.
- [x] Code and every new import explained.
- [x] Actual tests, numbers and failures logged (§8, §9).
- [x] At least 5 answered Q&As.
- [x] No secrets, PII or training audio committed. Synthetic fixtures only; detect-secrets
  run on staged files.
- [x] Handoff names the next step.

## 12. Preparation for the next step

STEP_32 (active learning) can reuse:

* the review queue pattern: blinded items, distinct reviewers, an advisory lock and
  append-only rows;
* the agreement functions in `src/agents/coaching_eval.py`, to measure label agreement on
  prioritised samples.

Disagreement reasons and low-κ criteria are natural "uncertain" signals for sample
prioritisation. Labels still have to come from approved human review only.

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Route / files | `/workspace/#/coaching/evaluation`: `EvaluationPage.tsx`, `evaluation.ts`, `coaching.css`. Plan view changes in `CoachingPage.tsx` |
| Contract: "feedback form records reviewer quality and source evidence" | The rubric form (5 criteria as radio groups with question and anchors, claim counts, Accept/Reject, coded reasons, comment) sits next to the evidence table and reviewer-corrected passages of the item under review |
| Contract: "recommendations as hypotheses until human approved" | Draft themes carry a dashed **"Hypothesis · not yet approved"** pill. Flagged themes show an amber note and Approve stays disabled. The review page subtitle says recommendations stay hypotheses until approved |
| Original Gradio vs upgraded | Gradio had no coaching evaluation; this is new |
| Palette | `#F6F6F3` canvas, white cards, `#1D5B49` primary and selected verdict, neutral pills and `#C8D1CA` input borders, amber `#FFF4E0` for caveats and flags only. No blue or pink |
| States | Empty queue ("Nothing to review"), "Not enough data" for metrics, operator-only page ("Supervisors only"), sampling result line, disabled Submit with the reason |
| Responsive | 1440 / 1024 / 390 px with no horizontal overflow (asserted). Queue and form stack below 900 px; evidence tables wrap |
| Accessibility | 7 axe WCAG A/AA scans, **0 violations**. `fieldset` and `legend` per criterion; labelled radios, inputs and checkboxes; `aria-pressed` verdict buttons; `<output>` for the sampling result; `role="note"` caveats; reduced motion |
| Screenshots | [review 1440](evidence/step31-20261212/evaluation-review-1440.png), [review 1024](evidence/step31-20261212/evaluation-review-1024.png), [review 390](evidence/step31-20261212/evaluation-review-390.png), [results 1440](evidence/step31-20261212/evaluation-results-1440.png), [results 390](evidence/step31-20261212/evaluation-results-390.png), [flagged theme](evidence/step31-20261212/coaching-flagged-theme.png), [agent 390](evidence/step31-20261212/evaluation-agent-390.png) |
| Automated checks | `coaching_evaluation.mjs`: 6 scenarios passed; Vitest 67 passed |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:**
  * same workspace shell (light rounded sidebar with the Coaching item active, search and
    profile bar);
  * rounded white cards on a neutral canvas, a forest-green primary action, pill controls;
  * large, quiet metric figures in the result cards;
  * a neutral table style.
- **Intentional differences:**
  * No charts: with 3–11 pairs a chart would suggest precision that does not exist, so the
    results are figures with n and formulas.
  * The review form is long and vertical, because every criterion needs its question and
    anchors visible while scoring.
  * Caveats are amber so that they read as a warning, not decoration.
- **Tokens:** `#F6F6F3`, `#FFFFFF`, `#1D5B49`, `#C8D1CA`, `#E4E8E1`, `#34463C`, `#56645D`,
  `#FFF4E0` / `#6F4513`.
- **Remaining gaps:**
  * the native radio and checkbox look is kept (accessible, but plainer than the
    reference);
  * no screen-reader user study.
