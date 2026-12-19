# STEP_42 — Run full end-to-end functional and security tests

**DONE — PASS WITH LIMITATIONS.** All three done gates are met:

* **Critical flows demonstrated.** Eight flows, 25 named tests, real HTTP on PostgreSQL: **25
  passed, 0 skipped, 0 failed** ([E2E_RESULTS.md](../reports/E2E_RESULTS.md)). The flows are:
  * batch upload → report;
  * review → training dataset;
  * live call → suggestions;
  * knowledge citations;
  * emotion;
  * coaching approval;
  * model rollback;
  * security permissions.

  Two new vertical slices go through the public API only, with no hand-made database rows:
  * three uploads → reports → supervisor review → admin approval → training permission →
    dataset version, refused for an agent;
  * a durable job → worker → stored report, served to its owner only.
* **Failures are reproducible.**
  * Every result comes from one command and a JUnit/JSON file.
  * The browser suite found two real product bugs; both are fixed and now guarded:
    * the skip link left the page;
    * the transcript time buttons broke WCAG 2.5.3.
  * Each finding is listed with its reproduction.
* **No security bypass.**
  * `tests/security` + `tests/e2e`: 64 passed. This covers every route with missing or invalid
    tokens, the permission table against what the API does, disabled people, and rate limits.
  * In the browser, data is scoped by role, and every count shown in the UI equals the API's:
    * an agent sees their 3 calls;
    * a second agent with no calls sees 0;
    * an agent has no Roll back or Approve controls.

Browser suite (Playwright + axe, real Chrome):

| Check | Result |
|---|---|
| Overall | 8 checks, 0 failed |
| Routes covered | 11 routes × 3 roles |
| Blue/pink colour audit | 0 offenders on every admin route |
| axe | 0 violations on 8 audited screens, at 1440 and 390 px |
| Skip link, focus, mobile menu | Skip link keeps the route; 8/8 focus rings; menu opens by keyboard |
| Visual regression | 6 baselines, 0 pixels changed between runs; an injected pink recolour of the theme (0.10 % of pixels) is caught |

Limitations:

* **Six paths are not covered end to end** (listed in E2E_RESULTS):
  * the two-browser WebRTC call (STEP_44);
  * analysis with a real language model (none runs here);
  * the GPU worker image;
  * Redis/MinIO republish;
  * a real identity provider;
  * clicking a coaching approval: the preview has no pending plan, so approval is proven
    through the API.
* **The model lab in the preview shows no deployment,** so the Roll back button is not exercised
  in the browser. Rollback is proven through the API (3 tests).

| Field | Value |
|---|---|
| Step / owner | STEP_42, lead QA. Executed by Claude Code (Opus 5.5) |
| Date | 2026-12-19 (Africa/Casablanca) |
| Branch / HEAD before | `feature/call-intelligence-foundation` / `4966b1d` (STEP_41) |
| Pinned upstream | `fed4b610742c1337147281fcec8f2cdcc0a79be5` |
| Environment | Windows 11; tests in Docker `project28-test-runner:py311` against the isolated PostgreSQL test database; Chrome via Playwright; preview `project28-preview42` on 127.0.0.1:8813 |

## 1. Goal and plain-English explanation

Unit tests prove that pieces work. A release needs proof that the pieces work **together**, the
way people use them:
* an agent's upload becomes a report;
* a supervisor's correction becomes training data only with permission;
* a live turn yields a cited suggestion;
* an agent cannot reach what is not theirs.

This step:
* names those journeys (`tests/e2e/flows.json`);
* adds the missing vertical slices;
* drives the real web workspace in Chrome for every role;
* writes one results page that counts a skipped test as *not demonstrated*.

## 2. Upstream vs implementation

| Area | Upstream (pinned) | Now |
|---|---|---|
| End-to-end tests | None; Gradio app with unit tests | 8 named flows; 2 new vertical slices; a 25-test JUnit run; browser release suite |
| Visual regression | None | 6 baselines with an in-browser pixel diff, a measured noise floor and a self-test |
| Results report | None | `docs/reports/E2E_RESULTS.md` generated from JUnit + JSON |
| Skip link | — | Fixed: it used to navigate away from the page (hash router) |

## 3. Files

| File | Purpose |
|---|---|
| `tests/e2e/test_release_slices.py` | Two vertical slices through the public API |
| `tests/e2e/conftest.py`, `__init__.py` | Reuse the real API, keys and durable-job fixtures |
| `tests/e2e/flows.json` | Flow → exact pytest node IDs (the manifest the report reads) |
| `tests/e2e/ui_release.mjs` | Playwright release suite: roles × routes, data scope, features, mobile, keyboard, colours, axe, visual |
| `tests/e2e/visual-baseline/*.png` | 6 approved baselines (desktop and 390 px) |
| `scripts/e2e_report.py` | Writes `E2E_RESULTS.md` from JUnit + UI JSON; found failures; uncovered paths |
| `docs/reports/E2E_RESULTS.md`, `docs/reports/e2e/` | Results, JUnit, UI JSON, current screenshots |
| `apps/web/src/app/App.tsx` | Skip link focuses `<main>` without changing the route |
| `apps/web/src/features/calls/CallDetailPage.tsx` | Transcript time buttons: accessible name starts with the visible time |
| `tests/frontend/workspace.mjs`, `tests/frontend/dashboards.mjs` | Assert the route is kept; new button name |
| `scripts/preview_workspace.py` | Preview step 42 on port 8813 |

## 4. Code explanation

### 4.1 Vertical slices

* `test_upload_report_review_and_dataset_version`:
  1. Uploads three WAV files as an agent (`POST /api/v1/calls/analyze`).
  2. Reads each report; another agent gets 404.
  3. Runs the real review workflow: enrol, supervisor edit, submit, admin approval.
  4. Records training permission bound to the audio SHA-256.
  5. Exports the training records and checks each is `approved` with the right hash.
  6. Builds a snapshot and posts its card: 403 for an agent, 201 for an admin.
  7. Checks the supervisor's registry page shows aggregates only.

  Three calls are needed because the splitter refuses fewer than three independent
  conversations. That is a real rule, found by this test.
* `test_durable_job_result_is_served_to_its_owner_only`:
  1. `submit` → `JobRunner` (the real worker loop, in-memory object store) → `finished` with a
     `call_id`.
  2. The report is 200 for the owner, 404 for another agent and 401 without a token.

### 4.2 The browser suite

* **Login.** Each role signs in through the real access form.
* **Routes.** Every route must render an h1 with no error alert. Permission states are recorded,
  not failed.
* **Data scope.** `#/calls` table rows are compared with `GET /api/v1/calls` for the same token.
* **Colour audit.** Reads the computed `color`, `background`, `border`, `outline`, `fill` and
  `stroke` of every visible element. It flags saturated hues at 190–255° (blue) and 300–345°
  (pink).
* **Keyboard.** Starts at the top of the document: the first Tab must reach "Skip to content".
  Enter must focus `<main>` and keep the route. Then 8 Tabs must each show a focus ring, and the
  mobile menu must open by keyboard.

### 4.3 Visual regression without an image library

* The baselines are PNG screenshots. Before capture, dates and clock times are replaced (never
  scores such as "4.00 / 5"), and the suite waits until requests settle.
* The comparison draws both images on an `OffscreenCanvas` in the browser. A pixel counts as
  changed when its summed RGB distance is above 48.
* **Measured noise between two runs: 0 pixels.** The threshold is therefore 0.02 %.
* **Self-test.** The theme green is turned pink (`--green`, `--color-forest`, …), which changes
  0.10 % of an overview screenshot. The run must detect it.

### 4.4 The two product fixes

* **Skip link.** `href="#main"` is a fragment link. In a hash-routed app it replaced `#/calls`
  with `#main` and showed "Page not found". The old test only checked focus, so it passed.

  Now the click handler prevents navigation and focuses `<main>`. Both browser suites assert
  that the route is unchanged.
* **Time buttons.** Their name was "Seek to 1.25 seconds" while they display "0:01.3". Voice
  users say what they see. The name is now "0:01.3, seek recording".

## 5. Imports and dependencies

No new package.

| Import | Why |
|---|---|
| **Playwright** (`apps/web` dev dependency) | Real browser automation for UI flows, with the system Chrome |
| **axe-core** (already present) | Automated WCAG checks on every audited screen |
| **pytest** | API and service flows, with a JUnit report (`--junitxml`) |
| **Full vertical slice** | Each slice crosses UI/API, workflow, database, permissions and storage, instead of mocking a layer |
| **Test fixtures** | Synthetic WAV bytes, the fixture report, seeded preview data; never real call audio |
| `xml.etree.ElementTree` (stdlib) | Reads the JUnit file |

## 6. Concepts

* **Flow manifest.** A journey is "demonstrated" only when **every** named test passed. A skip
  or an uncollected test turns it to **No**. Parametrized cases fold into their test, which
  passes only if every case passed.
* **Golden fixtures.** Fixed, reviewed data (the fixture report, seeded preview calls, approved
  baseline images). Any difference means behaviour changed.
* **Noise floor.** A visual threshold is chosen from measured run-to-run variation (0) plus a
  realistic regression (0.10 %), not guessed.

## 7. Data, privacy and security

* Only synthetic WAV bytes and fixture transcripts. No real or rights-limited audio is used.
* Tokens are short-lived local test tokens from the preview context. They are never written to
  the report or the screenshots.
* Security coverage:
  * every route refuses missing and invalid tokens;
  * the permission table matches the API;
  * disabled and unknown people are refused;
  * rate limits answer 429;
  * the `project28_app` role is checked against tenant and ownership;
  * an agent cannot review, export or erase.
* The browser confirms the same scoping from the user's side.

## 8. Verification

| Check | Command | Result |
|---|---|---|
| Vertical slices | `sh .local/ds.sh -m pytest tests/e2e` (test DB via `DS_ARGS`) | 2 passed |
| All flow tests | `pytest <25 manifest node IDs> --junitxml docs/reports/e2e/pytest.xml` | 29 cases passed, 0 skipped, 47.6 s ([JUnit](../reports/e2e/pytest.xml)) |
| Security + e2e folders | `pytest tests/security tests/e2e` | 64 passed ([log](evidence/step42-20261219/security-e2e-pytest.txt)) |
| Browser release suite | `node tests/e2e/ui_release.mjs` (preview 42) | 8 checks, 0 failed; run 3 times, stable ([JSON](../reports/e2e/ui-results.json)) |
| Results page | `python -m scripts.e2e_report …` | 8/8 flows demonstrated |
| Frontend | `sh .local/frontend.sh` | vitest 90 passed; oxlint, API types, both builds, type check, ruff, format (379 files), mypy (175 files) clean |
| Not re-run | `tests/frontend/dashboards.mjs` writes into the STEP_23 evidence folder | Only its button name changed; the same button passes axe in the release suite |

## 9. Analytics

| Metric | Value | Conditions |
|---|---|---|
| E2E pass / skip / fail (flows) | 25 / 0 / 0 | 8 flows; a test serving two flows counts in each |
| JUnit cases | 29 passed (6 parametrized cases of one security test) | 47.6 s wall clock inside Docker |
| Average test duration | 1.53 s per flow test | from JUnit `time` |
| Browser suite duration | about 62 s | 8 timed checks |
| Uncovered path count | 6 | listed with reasons in E2E_RESULTS |
| Visual noise floor / threshold / self-test | 0 % / 0.02 % / 0.10 % caught | 1440 and 390 px |
| Product bugs found | 2 (skip link, label in name) | both fixed and guarded |

## 10. Questions and answers

* **Why test UI and API together?** Unit tests cannot prove workflows. The skip link passed its
  unit-level check (focus moved) while the page actually went to "Page not found". Only a
  journey check that looked at the route caught it.
* **Why golden fixtures?** They make regressions measurable. The baselines differ by 0 pixels
  between runs, so any change is either intended (update with `--update`, reviewed) or a
  regression.
* **Why document skipped tests?** A skip may hide missing coverage. The report counts a skip as
  "not demonstrated", and the uncovered paths are listed by name.
* **Why not pixelmatch?** It is not installed, and this step adds no package. A canvas diff in
  the same browser is enough, and its sensitivity is proven by the self-test.
* **Why a self-test for the visual check?** A threshold that never fails proves nothing. The
  first 1 % threshold could not see a pink theme leak; the measured 0.02 % does.
* **Why compare UI rows with the API?** Hiding data in the UI is not security. Matching counts
  for each token show that the UI displays exactly what the server allows, no more and no less.

## 11. Decisions, risks and handoff

* **Existing tests are not copied into `tests/e2e`.** The manifest points at them, so one test
  serves both the unit suite and the release evidence.
* **Uncovered paths are stated, not hidden.** STEP_44 covers the two-browser call.
* **Risks:**
  * baselines need re-approval after intended UI changes;
  * the preview has no deployment or pending plan, so rollback and approval clicks are API-only;
  * a real LLM path is untested.

### Evidence checklist

- [x] Critical flows demonstrated (8/8; 25 passed, 0 skipped).
- [x] Failures reproducible (one command per suite; JUnit and JSON; reproduction for each finding).
- [x] No security bypass (64 security/e2e tests; UI scope equals API scope).
- [x] Visual regression snapshots, desktop and 390 px, with self-test.
- [x] Keyboard navigation and focus visibility.
- [x] No blue/pink leakage (computed-colour audit).
- [x] Imports explained; no new package.

## 12. Next-step commands

```powershell
sh .local/preview.sh 42 8813 step36
node tests/e2e/ui_release.mjs
.local/venv311/Scripts/python.exe -m scripts.e2e_report --junit docs/reports/e2e/pytest.xml --ui docs/reports/e2e/ui-results.json --output docs/reports/E2E_RESULTS.md
```

## 13. Approved ERP UI design / visual contract verification

| Check | Evidence |
|---|---|
| Routes | All 11 workspace routes for agent, supervisor and admin on `http://127.0.0.1:8813/workspace/` |
| Screens compared | Overview, call detail, emotion, model lab (admin, 1440); coaching (supervisor, 1440); calls (supervisor, 390) |
| Colours | Computed-colour audit: 0 blue/pink on every admin route. Screenshots: forest-green active navigation and accents, pale green chips, warm white cards |
| Accessibility | 0 axe violations on 8 screens; skip link, focus rings and mobile menu by keyboard |
| Responsiveness | No horizontal page overflow at 390 px; the calls table scrolls inside its card |
| Screenshots | [overview](../../tests/e2e/visual-baseline/admin-overview-1440.png), [call detail](../../tests/e2e/visual-baseline/admin-call-detail-1440.png), [coaching](../../tests/e2e/visual-baseline/supervisor-coaching-1440.png), [calls 390](../../tests/e2e/visual-baseline/supervisor-calls-390.png) |
| Original Gradio | Not part of this suite (separate app on port 7860) |

## UI Reference Compliance

- **UI-related:** Yes. Compared with `design/APPROVED_COMMMERCIALLY_STYLE_REFERENCE.png`.
- **Matching:**
  - light sidebar with green active pill;
  - rounded white KPI cards and panels;
  - green line and donut charts;
  - neutral table header;
  - the synthetic-data notice in a pale amber band (status colour, not a theme colour).
- **Intentional differences:** none. The two fixes change behaviour and names only, not visuals.
- **Remaining gaps:** none visible. Model lab and coaching show empty states in the preview,
  because no deployment or pending plan exists there.
