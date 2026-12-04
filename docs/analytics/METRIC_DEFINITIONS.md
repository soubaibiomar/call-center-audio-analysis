# Operational metric definitions (STEP_29)

Source of truth: `services/api/analytics/definitions.py`. A test fails if a metric defined there
is missing from this page. The API returns each metric with its numerator, denominator,
sample size and source, so a reader never has to guess the population.

## Grain, scope and time

* **Grain:** one row per stored call in `calls`. A review annotation is joined on its unique
  `(tenant_id, call_id)` key, so no join can duplicate a call.
* **Time:** calls are bucketed by the UTC calendar date of `processed_at` (analysis completion
  time, not call start). Windows are inclusive dates, at most 366 days. They are bucketed by
  day up to 62 days and by ISO week (Monday start) beyond that.
* **Scope:** the verified API identity decides scope before any filter.
  * Agents see only calls they own, and never per-agent or team comparisons.
  * Supervisors and admins see their whole tenant, with breakdowns by agent, team, language
    and model version.
  * Other tenants are never visible (PostgreSQL row-level security plus explicit tenant
    predicates).
* **Analysed calls:** status `completed` or `flagged_for_review`. `failed` calls are counted
  but excluded from rate denominators, so a failed pipeline cannot look like a low score.
* **Team:** the call owner's *current* `users.team` label (migration 0006). Missing labels
  appear as `Unassigned`. Reassigning a person moves their history, so team trends are not
  historical snapshots.
* **Language:** the trimmed `calls.language`. An empty or missing value appears as `Unknown`.
* **As-of semantics:** every number is computed at request time from current rows. A status
  change, review approval or deletion changes past buckets. The response's `generated_at`
  records when.

## AI estimate vs human-verified

| Source | Meaning |
|---|---|
| `records` | Counts of stored rows; no judgement involved |
| `ai_estimate` | Produced by the analysis pipeline (`qa_score`, `resolution_status`, the flag). Not checked by a person |
| `human_verified` | Taken only from reviews in state `approved`. Approval requires an approver independent of the author and submitter, plus a playback attestation of the exact audio (STEP_24) |

The new optional `resolution_outcome` (`resolved` / `unresolved` / `escalated`) in a review's
correction payload is the only verified outcome source. It is not a CRM record. A review
without it does not count in verified denominators.

## Metrics

| id | Label | Source | Numerator | Denominator / note |
|---|---|---|---|---|
| `calls_total` | Calls in scope | records | Calls matching scope and filters, any status | — |
| `analysed_calls` | Analysed calls | records | Status completed or flagged_for_review | — |
| `failed_calls` | Failed analyses | records | Status failed | — |
| `duplicate_audio_calls` | Calls sharing audio with another call | records | Calls whose submitted audio SHA-256 (from `analysis_jobs`) matches another call in scope | Only calls submitted through the durable job API carry a hash; calls are never de-duplicated automatically |
| `ai_qa_coverage` | AI QA coverage | ai_estimate | Analysed calls with an AI QA score | Analysed calls |
| `ai_flag_rate` | AI review flag rate | ai_estimate | Calls flagged for review | Analysed calls |
| `human_review_coverage` | Human review coverage | human_verified | Analysed calls whose review is approved | Analysed calls |
| `reviews_in_progress` | Reviews in progress | records | Reviews in draft or submitted state | — |
| `reviewed_audio_minutes` | Reviewed audio minutes | human_verified | Σ audio duration (s) / 60 of approved reviews | The reviewer attested to playing this audio in full. It is **not** reviewer working time, which the system does not record |
| `review_turnaround` | Review turnaround | records | Hours from first `submit` event to latest `approve`/`reject` event | Decided reviews; reported as p50 and p95; elapsed time including queueing, not effort |
| `ai_resolution_rate` | AI-estimated resolution | ai_estimate | Analysed calls labelled `resolved` by the model | Analysed calls with any AI label (`resolved`, `unresolved`, `escalated`) |
| `ai_escalation_rate` | AI-estimated escalation | ai_estimate | Analysed calls labelled `escalated` | Same as above |
| `verified_resolution_rate` | Verified resolution | human_verified | Approved reviews with verified outcome `resolved` | Approved reviews with any verified outcome |
| `verified_escalation_rate` | Verified escalation | human_verified | Approved reviews with verified outcome `escalated` | Same as above |
| `ai_verified_agreement` | AI vs verified agreement | human_verified | Approved reviews where the AI label equals the verified outcome | Approved reviews having both |
| `ai_qa_mean` | Mean AI QA score (0–5) | ai_estimate | Mean of AI QA scores | Withheld (`null` with a note) when more than one model version (including "unknown") is in range; compare per version instead |
| `human_qa_mean` | Mean reviewer QA override (1–5) | human_verified | Mean of approved override scores | Approved reviews with an override |

**Empty denominators** return `null`, never `0`: "no data" is not "0%".

## Comparability across model versions

`calls.model_version_id` identifies the analysis model behind AI estimates. Each trend bucket
reports how many versions it contains, and `comparable=false` when there is more than one.
The dashboard marks those buckets and withholds the blended AI QA mean. The QA rubric weights
are versioned with the analysis model: a change to the rubric must ship as a new model
version, otherwise historic AI QA comparisons are invalid. Human-verified metrics do not depend
on the model version, but their coverage does.

## Reconciliation and auditability

* `reconciliation.calls_total` equals the sum of `by_status` and the sum of trend buckets. The
  API reports both checks.
* `GET /api/v1/analytics/calls?segment=…` lists the exact calls behind each population:

  | Segment | Population |
  |---|---|
  | `all` | Every call in scope |
  | `analysed` | Analysed calls |
  | `failed` | Failed analyses |
  | `ai_qa_scored` | Analysed calls with an AI QA score |
  | `flagged` | Calls flagged for review |
  | `reviewed` | Analysed calls with an approved review |
  | `ai_resolution_known` | Analysed calls with any AI resolution label |
  | `ai_resolved` | Analysed calls labelled `resolved` |
  | `ai_escalated` | Analysed calls labelled `escalated` |
  | `verified_known` | Approved reviews with any verified outcome |
  | `verified_resolved` | Approved reviews with verified outcome `resolved` |

  Its `total` equals the matching numerator or denominator (tested). With the same scope and
  dates, `all` equals the call list total.
* Verified values trace to immutable annotation events (append-only table, STEP_24).
* No transcript text appears in any analytics response.

## Known limitations

* Teams are current assignments, not history.
* No CRM outcome feed.
* Reviewer effort time is not captured.
* Re-uploads of the same audio through the legacy path have no hash.
* Calls are attributed to the uploading owner, which is not necessarily the agent on the
  call.
