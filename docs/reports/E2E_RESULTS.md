# End-to-end results

Generated 2026-12-19 22:22 UTC from HEAD `4966b1d` plus the working tree, by `scripts/e2e_report.py`. A skipped test is **not** evidence of success.

## Critical flows (pytest, real API on PostgreSQL)

| Flow | Passed | Skipped | Failed | Seconds | Demonstrated |
|---|---|---|---|---|---|
| batch upload to report | 4 | 0 | 0 | 8.7 | Yes |
| review to training dataset | 3 | 0 | 0 | 7.6 | Yes |
| live call to suggestions | 3 | 0 | 0 | 2.3 | Yes |
| knowledge retrieval and citations | 3 | 0 | 0 | 0.2 | Yes |
| emotion result | 1 | 0 | 0 | 0.0 | Yes |
| coaching approval | 3 | 0 | 0 | 10.2 | Yes |
| model rollback | 3 | 0 | 0 | 1.5 | Yes |
| security permissions | 5 | 0 | 0 | 14.7 | Yes |

Flow tests: 25 passed, 0 skipped, 0 failed, 0 not collected (a test serving two flows is counted in each). Average duration 1.81 s per flow test.
Whole run: 24 passed, 0 skipped, 0 failed, 42.7 s.

## Browser suite (Playwright, Chrome, axe)

8 checks, 0 failed. Visual: admin-call-detail-1440:match, admin-emotion-1440:match, admin-models-1440:match, admin-overview-1440:match, supervisor-coaching-1440:match, supervisor-calls-390:match. Self-test: an injected pink recolour changed 0.1 % of pixels and was caught.

| Check | Result | Detail | Seconds |
|---|---|---|---|
| routes agent | pass | 11 routes | 7.242 |
| routes supervisor | pass | 11 routes | 6.214 |
| routes admin | pass | 11 routes | 6.633 |
| role scoping | pass | agent denied model registry; supervisor and admin see calls | 0 |
| role-scoped calls | pass | {"agent":{"api":3,"rows":3},"empty":{"api":0,"rows":0},"supervisor":{"api":3,"rows":3},"admin":{"api":3,"rows":3}} | 11.465 |
| features | pass | {"rollbackButtons":0,"approvePlanButtons":0,"generatePlan":0,"agentRollbackButtons":0,"agentApproveButtons":0} | 19.563 |
| mobile and keyboard | pass | skip link, 8/8 focus rings, menu by keyboard | 6.948 |
| visual self-test | pass | injected pink change detected: 0.10% pixels | 4.167 |

### Role × route matrix

| Route | agent | supervisor | admin |
|---|---|---|---|
| overview | shown | shown | shown |
| calls | shown | shown | shown |
| analytics | shown | shown | shown |
| qa | shown | shown | shown |
| emotion | shown | shown | shown |
| coaching | shown | shown | shown |
| live | shown | shown | shown |
| knowledge | shown | shown | shown |
| models | restricted | restricted | shown |
| settings | shown | shown | shown |
| health | shown | shown | shown |

## Failures found by this suite

| Failure | Outcome | Reproduce |
|---|---|---|
| Skip link left the page: `#main` replaced the router hash and showed Page not found | Fixed in `App.tsx` (focus main, keep the route) | `git stash` the fix, `node tests/e2e/ui_release.mjs`: check `skip link keeps the page` |
| Transcript time buttons: visible text not in the accessible name (WCAG 2.5.3) | Fixed in `CallDetailPage.tsx` | axe `label-content-name-mismatch` on a call detail page |
| Dataset from fewer than three conversations is refused | Expected rule, the slice now uploads three calls | `build()` on one call: `at least three independent components are required` |
| Visual comparison unstable: late table rows and scores rewritten as times | Fixed in the suite (`stabilise`) | two runs now differ by 0 pixels |

## Uncovered paths

| Path | Why |
|---|---|
| Live call between two real browsers over WebRTC | Transport, consent and suggestions are tested with the socket test client; a two-browser call is STEP_44 |
| Full analysis with a real language model | No language model runs on this computer; summary/QA use fixtures or fail bounded (RUNBOOK F5) |
| GPU worker image under the live profile | Image not built (STEP_41); the CPU worker path and the GPU lease are tested |
| Redis/MinIO restart and republish | Tested only where those services run; the Compose drill covers queue persistence across restart |
| External identity provider (JWKS) | Local RS256 keys only; JWKS validation is unit-tested, no real provider |
| Coaching approval clicked in the browser | Approval is tested through the API; the preview has no pending plan to click |

Uncovered path count: **6**.

## Every flow test

| Flow | Test | Result | Seconds | Message |
|---|---|---|---|---|
| batch upload to report | `tests/e2e/test_release_slices.py::test_upload_report_review_and_dataset_version` | passed | 2.52 |  |
| batch upload to report | `tests/e2e/test_release_slices.py::test_durable_job_result_is_served_to_its_owner_only` | passed | 2.48 |  |
| batch upload to report | `tests/api/test_api.py::test_upload_executes_shared_pipeline_and_persists_current_owner` | passed | 1.26 |  |
| batch upload to report | `tests/observability/test_trace_api.py::test_upload_to_result_is_one_trace_with_every_stage` | passed | 2.39 |  |
| review to training dataset | `tests/e2e/test_release_slices.py::test_upload_report_review_and_dataset_version` | passed | 2.52 |  |
| review to training dataset | `tests/reviews/test_call_reviews.py::test_word_speaker_score_original_and_audit` | passed | 1.57 |  |
| review to training dataset | `tests/dataset_versions/test_registry.py::test_reviewed_calls_become_a_version_and_a_revocation_removes_them` | passed | 3.54 |  |
| live call to suggestions | `tests/streaming/test_transport.py::test_authorized_audio_reaches_asr_and_disconnect_clears` | passed | 2.19 |  |
| live call to suggestions | `tests/live_assist/test_assistant.py::test_only_final_customer_turns_trigger_private_suggestions` | passed | 0.06 |  |
| live call to suggestions | `tests/live_assist/test_graph.py::test_supported_suggestion_cites_the_actual_policy` | passed | 0.09 |  |
| knowledge retrieval and citations | `tests/rag/test_grounding.py::test_grounded_store_path` | passed | 0.05 |  |
| knowledge retrieval and citations | `tests/rag/test_ingestion.py::test_version_changes_citation` | passed | 0.00 |  |
| knowledge retrieval and citations | `tests/live_assist/test_graph.py::test_missing_policy_abstains_and_requests_escalation` | passed | 0.11 |  |
| emotion result | `tests/emotion/test_baseline.py::test_probabilities_timestamps_and_pilot_label` | passed | 0.01 |  |
| coaching approval | `tests/coaching/test_workflow.py::test_supervisor_edit_approve_and_append_only_audit` | passed | 3.21 |  |
| coaching approval | `tests/coaching/test_workflow.py::test_abstention_cannot_be_approved_and_metrics` | passed | 3.33 |  |
| coaching approval | `tests/coaching/test_evaluation.py::test_reviewer_confirmed_unsupported_claim_blocks_plan_approval` | passed | 3.62 |  |
| model rollback | `tests/mlops/test_deployment.py::test_full_path_and_rollback_to_the_exact_previous_version` | passed | 1.50 |  |
| model rollback | `tests/mlops/test_serving.py::test_rollback_restores_the_exact_previous_version` | passed | 0.00 |  |
| model rollback | `tests/mlops/test_serving.py::test_a_failing_canary_loses_no_call_and_is_stopped` | passed | 0.00 |  |
| security permissions | `tests/security/test_access.py::test_every_route_refuses_missing_and_invalid_tokens` | passed | 1.53 |  |
| security permissions | `tests/security/test_access.py::test_permission_table_matches_what_the_api_does` | passed | 1.90 |  |
| security permissions | `tests/security/test_access.py::test_disabled_and_unknown_people_are_refused` | passed | 1.39 |  |
| security permissions | `tests/api/test_api.py::test_ownership_tenant_and_database_role` | passed | 2.94 |  |
| security permissions | `tests/reviews/test_call_reviews.py::test_agent_cannot_review` | passed | 6.98 |  |

## Environment and commands

- Host: Windows 10; tests in Docker `project28-test-runner:py311` (Python 3.11) against the isolated PostgreSQL test database; browser: Chrome via Playwright.
- `sh .local/ds.sh -m pytest <flow tests> --junitxml docs/reports/e2e/pytest.xml` (test database URL files via `DS_ARGS`)
- `node tests/e2e/ui_release.mjs` against `sh .local/preview.sh 42 8813 step36`
- `python -m scripts.e2e_report --junit … --ui … --output docs/reports/E2E_RESULTS.md`
