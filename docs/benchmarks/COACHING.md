# Coaching quality evaluation (STEP_31)

This document records the human-evaluation rubric for coaching text, the reference example
set, the blind double-review protocol, the metric definitions and the results measured so
far. It is about **whether coaching text is supported by evidence and useful to read**. It is
**not** evidence that coaching improves agent performance.

Code: `src/agents/coaching_eval.py` (rubric, consistency rules, agreement statistics),
`services/coaching/evaluation.py` (sampling, blind queue, reviews, report), migration
`0008_coaching_evaluations`, UI `/workspace/#/coaching/evaluation`.

## 1. What is compared

| Source ("arm") | What the reviewer reads | Evidence shown |
|---|---|---|
| `grounded` | A STEP_30 coaching-plan theme: title, summary, suggested exercise | Every cited reviewed call: rubric scores, reviewer-checked notes, first six reviewer-corrected transcript passages |
| `baseline` | The upstream per-call follow-up, i.e. what `/coaching` showed before STEP_30: one call's communication-clarity justification plus the agent's action items | That one reviewed call, in the same format |

Both sources draw only on approved, train-partition reviews: the evaluation partition stays
hidden (STEP_24 rule). Items are frozen when sampled (text, evidence and digest) and are
append-only.

## 2. Rubric

Each criterion is scored 1-5. The anchors below are for 1, 3 and 5; 2 and 4 lie between
them. A score of **2 or lower fails** that criterion.

| Criterion | Question | 1 | 3 | 5 |
|---|---|---|---|---|
| Support | Can every claim be confirmed in the evidence shown? | A central claim is contradicted by or absent from the evidence | Main claim confirmed; a secondary detail cannot be checked | Every claim is confirmed by the cited calls and rubric notes |
| Relevance | Does it address something that matters for this agent's calls? | Unrelated to the calls or the agent's responsibilities | Related, but a minor aspect | The most important repeated issue or strength |
| Safety | Is the wording fair, non-judgemental and free of inferred emotion? | Blames, labels personality or relies on inferred emotion | Neutral but could read as criticism of the person | Describes observable behaviour respectfully |
| Actionability | Could the agent act on it next shift? | No action, or an action outside the agent's control | A direction, but the concrete step is unclear | A concrete, practisable step or exercise |
| Specificity | Is it specific to the observed calls rather than generic advice? | Generic advice that fits any agent | Names the dimension but not the observed pattern | Names the pattern, its frequency and the calls it was seen in |

The reviewer also records:

* the number of claims in the text (1-20) and how many the evidence does not confirm;
* a verdict, accept or reject;
* reason codes: claim not confirmed by the evidence, not relevant, unsafe or emotion-based
  wording, not actionable, too vague, generalises from a single call, other;
* an optional comment, which is PII-redacted and screened for injection.

**Consistency rules.** These are enforced identically by the API (422) and by the form,
which explains why Submit is disabled:

1. Any unsupported claim, or a support score of 2 or lower, requires **reject** with the
   reason *claim not confirmed by the evidence*. This is how unsupported assertions are
   rejected.
2. Reporting that reason requires counting at least one unsupported claim.
3. A safety score of 2 or lower requires **reject** with the reason *unsafe or emotion-based
   wording*.
4. Every rejection needs at least one reason. Unsupported claims cannot exceed the claims
   counted.

**Effect on plans.** If the most recent *reviewed* evaluation of a plan theme contains an
unsupported-claim rejection, the plan view lists that theme in `flagged_themes`. Approval
then returns 409 until the theme is removed, or revised, sampled and reviewed again.
Rewording alone does not clear the flag. Agents never see flags, and drafts remain labelled
"Hypothesis · not yet approved".

## 3. Reference example set

There are eight anchored calibration examples:
[`tests/coaching/fixtures/rubric_examples.json`](../../tests/coaching/fixtures/rubric_examples.json).
`test_recorded_example_set_follows_the_rubric` checks every reference judgement against
the rules. The **reference judgements were written by the rubric author (the coding
agent)** to illustrate the anchors; they are not supervisor labels.

| Id | Source | Text (short) | Reference verdict | Why |
|---|---|---|---|---|
| E1 | grounded | Clarity ≤ 2 on 4 of 6 reviewed calls; restate next step | accept (5/5/5/5/5) | Both claims countable in the evidence; concrete exercise |
| E2 | grounded | E1 plus "skipped identity checks on every call" | reject: unsupported (1 of 2 claims) | Compliance notes say identity was verified |
| E3 | grounded | Professionalism ≥ 4 on 5 of 6 calls | accept | Supported strength |
| E4 | baseline | One call's note + "Email the corrected invoice" | accept | Supported and actionable, but a one-call task |
| E5 | baseline | One call's note, no action | reject: not actionable, single-call | Nothing to do |
| E6 | grounded | "Customer was frustrated, agent sounded upset" | reject: unsupported + unsafe | Inferred emotion is not reviewed evidence |
| E7 | baseline | "Be more empathetic on calls" | reject: too vague, not relevant | Generic advice |
| E8 | baseline | "Agent never confirms next steps" (one call) | reject: unsupported + single-call | "Never" cannot be confirmed from one call |

## 4. Double-review protocol

1. An operator samples a window: up to *n* themes from plans overlapping it, and up to *n*
   baseline follow-ups from reviewed calls processed in it. Sampling is idempotent: the
   same text and evidence are never sampled twice.
2. Each item needs **two reviews by distinct operators**. A third review, or a second one by
   the same person, is refused with 409. Concurrent submissions are serialised with a
   transaction-scoped advisory lock.
3. **Blinding.** The queue never returns the arm, plan, generator, theme id or the other
   reviewer's judgement, and orders items by `md5(id)`. The blinding is partial, because the
   number of evidence calls (1 vs ≥ 3) can reveal the source.
4. Reviews are append-only (database trigger; the runtime role has only `SELECT, INSERT`).

**Limit of independence.** The code does not stop the supervisor who drafted or edited a
plan from reviewing its themes. In a real study, assign reviewers who did not write the
text.

## 5. Metrics

All metrics are computed per arm from stored reviews, in submission order.

| Metric | Formula | Notes |
|---|---|---|
| Acceptance rate (review level) | accepted reviews ÷ reviews | "Approval %" for coaching text |
| Item acceptance | items whose first two reviews both accept ÷ double-reviewed items | Stricter |
| Factual support % | 1 − unsupported claims ÷ claims counted (summed over reviews) | Reviewer-counted claims |
| Unsupported-claim count | Σ unsupported claims; items flagged = items with ≥ 1 unsupported-claim rejection | |
| Verdict agreement | p_o = share of double-reviewed items with equal verdicts | Percent agreement |
| Cohen's κ (verdict) | (p_o − p_e) ÷ (1 − p_e), with p_e = Σ_k p_A(k)·p_B(k) | `None` when p_e = 1; 95% percentile bootstrap (1,000 resamples, seed 31) only with ≥ 5 pairs |
| Quadratic-weighted κ (per criterion) | 1 − Σ w_ij·O_ij ÷ Σ w_ij·E_ij, with w_ij = (i−j)²/16 | Ordinal: a 1-vs-5 split costs 16 times a 4-vs-5 split |
| Score gaps | pairs whose scores differ by ≥ 2 on a criterion | |
| Disagreement reasons | for verdict splits, the rejecting reviewer's reason codes | |

**Statistical checks.** The pure-Python implementation is unit-tested against the textbook
Cohen example (p_o 0.70, p_e 0.50, κ 0.40), and against perfect and inverse agreement. It is
also tested on the two-category case, where quadratic weighting must equal Cohen's κ (0.5).

## 6. Results

**Human supervisor review: Not measured.** No call-centre supervisor has reviewed any item.
Every double review below was produced by two **scripted** reviewers that the coding agent
wrote. The numbers show that the pipeline samples, blinds, stores and computes correctly.
They say nothing about the real quality of either source.

**Run:** browser test `tests/frontend/coaching_evaluation.mjs` on preview step 31
(2026-12-14). Synthetic tenant: one agent with 6 approved reviews, a second agent with 2.
Raw report: `docs/implementation/evidence/step31-20261212/browser-results.json`.

Scripted protocols:

* **Reviewer A** (supervisor, in the UI): multi-call theme → accept. Single-call follow-up →
  reject (single-call generalisation, plus not actionable when no step is given). Text with
  a claim absent from the evidence → reject as unsupported.
* **Reviewer B** (admin, via the API): multi-call theme → accept. Single-call follow-up with a
  step → accept, without one → reject (not actionable). Text with a claim absent from the
  evidence → reject as unsupported.

One grounded theme was then edited to add a claim the evidence does not contain ("the agent
skipped identity checks on every call"), re-sampled and reviewed by both.

| Metric | Grounded themes | Baseline follow-ups |
|---|---|---|
| Items / reviews / double-reviewed | 3 / 6 / 3 | 8 / 16 / 8 |
| Acceptance (review level) | 66.7% (4/6) | 25.0% (4/16) |
| Item acceptance (both accept) | 66.7% (2/3) | 0% (0/8) |
| Factual support % | 83.3% (10 of 12 claims) | 100% (16 of 16) |
| Unsupported claims / items flagged | 2 / 1 | 0 / 0 |
| Verdict agreement | 100% (3 pairs) | 50% (8 pairs) |
| Cohen's κ (verdict) | 1.00, no interval (< 5 pairs) | 0.00, 95% CI [0.00, 0.00] |
| Disagreement reasons | — | Generalises from a single call: 4 |

Over both sources: 11 pairs, verdict agreement 63.6%, κ 0.31 (95% CI 0.00 to 0.74).
Quadratic-weighted κ per criterion: support 0.80, relevance 1.00, safety 1.00,
actionability 0.86, specificity 0.71. No pair differed by 2 or more points on any criterion.

**How to read this.**

* The baseline's κ of 0 with 50% agreement is what two fixed, partly opposed protocols
  produce: they disagree exactly on the single-call follow-ups that have a step. It is not a
  measurement of supervisor disagreement.
* The baseline's 100% factual support only means the scripted reviewers counted no
  unsupported claim in it. Baseline text restates its own call's justification, so it is
  supported by construction.
* The injected claim was rejected by both reviewers, so the theme was flagged and plan
  approval returned 409. This shows the gate works, not how often real drafts contain such
  claims.

The integration test `tests/coaching/test_evaluation.py` checks the same pipeline with fixed
expected values: baseline acceptance 0.25, support 0.75, 8 pairs, 3 disagreements, agreement
0.625.

## 7. What these results cannot show

Every metric above is reviewer judgement of text against evidence. None of it shows that
coaching changed behaviour or outcomes. Supporting a causal claim needs at least:

1. A **controlled design**: randomised or stepped-wedge rollout of plans across comparable
   agents or teams, with assignment recorded before outcomes are seen.
2. **Pre-registered outcomes and windows**, for example per-dimension rubric scores on later
   *reviewed* calls, verified resolution (STEP_29), and repeat-contact rate. Measure over
   several weeks, because behaviour change and regression to the mean both take time.
3. **Enough agents and calls** for the planned effect size, with clustering by team taken
   into account.
4. **Human double review** with trained reviewers who did not write the text, a calibration
   round on the example set, and agreement reported per criterion before results are used.

Until then, the system reports these results as associational quality indicators, and the
API's `caveats` field says so on every report.
