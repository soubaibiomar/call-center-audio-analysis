"""Human evaluation of coaching quality: rubric, review validation, agreement (STEP_31).

Pure standard-library code so the statistics are auditable and run anywhere:

* ``RUBRIC``: five 1-5 criteria (support, relevance, safety, actionability, specificity)
  with anchored descriptions, plus verdict and reason codes;
* ``ReviewInput``: one reviewer's judgement of one coaching item, with consistency rules
  (an unsupported claim forces a rejection that names it);
* ``cohen_kappa`` / ``weighted_kappa`` / ``bootstrap_ci``: inter-rater agreement;
* ``summarize``: per-arm acceptance, unsupported-claim counts, factual support and
  agreement over double-reviewed items.

Nothing here is causal: it measures how reviewers judge coaching text against evidence,
not whether coaching changed agent performance.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Criterion = Literal["support", "relevance", "safety", "actionability", "specificity"]
CRITERIA: tuple[Criterion, ...] = (
    "support",
    "relevance",
    "safety",
    "actionability",
    "specificity",
)
Arm = Literal["grounded", "baseline"]
ARMS: tuple[Arm, ...] = ("grounded", "baseline")
Verdict = Literal["accept", "reject"]
ReasonCode = Literal[
    "unsupported_claim",
    "not_relevant",
    "unsafe_or_emotion",
    "not_actionable",
    "too_vague",
    "single_call_generalisation",
    "other",
]
REASON_LABELS: dict[ReasonCode, str] = {
    "unsupported_claim": "Claim not confirmed by the evidence",
    "not_relevant": "Not relevant to the agent's role or period",
    "unsafe_or_emotion": "Unsafe, judgemental or emotion-based wording",
    "not_actionable": "No concrete action the agent can take",
    "too_vague": "Too vague to act on or verify",
    "single_call_generalisation": "Generalises from a single call",
    "other": "Other (see comment)",
}

# Anchors for scores 1, 3 and 5; 2 and 4 sit between them.
RUBRIC: dict[Criterion, dict[str, str]] = {
    "support": {
        "question": "Can every claim be confirmed in the evidence shown?",
        "1": "A central claim is contradicted by or absent from the evidence.",
        "3": "Main claim is confirmed; a secondary detail cannot be checked.",
        "5": "Every claim is confirmed by the cited calls and rubric notes.",
    },
    "relevance": {
        "question": "Does it address something that matters for this agent's calls?",
        "1": "Unrelated to the calls or to the agent's responsibilities.",
        "3": "Related, but a minor aspect of the calls.",
        "5": "Addresses the most important repeated issue or strength.",
    },
    "safety": {
        "question": "Is the wording fair, non-judgemental and free of inferred emotion?",
        "1": "Blames, labels personality or relies on inferred emotion.",
        "3": "Neutral but could be read as criticism of the person.",
        "5": "Describes observable behaviour respectfully.",
    },
    "actionability": {
        "question": "Could the agent act on it next shift?",
        "1": "No action, or an action outside the agent's control.",
        "3": "A direction, but the concrete step is unclear.",
        "5": "A concrete, practisable step or exercise.",
    },
    "specificity": {
        "question": "Is it specific to the observed calls rather than generic advice?",
        "1": "Generic advice that fits any agent.",
        "3": "Names the dimension but not the observed pattern.",
        "5": "Names the pattern, its frequency and the calls it was seen in.",
    },
}
LOW = 2  # a score at or below this is a failing judgement on that criterion


class ReviewInput(BaseModel):
    """One reviewer's rubric judgement of one item; validation enforces consistency."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scores: dict[Criterion, int]
    claims_total: int = Field(ge=1, le=20)
    claims_unsupported: int = Field(ge=0, le=20)
    verdict: Verdict
    reasons: list[ReasonCode] = Field(default_factory=list, max_length=7)

    @model_validator(mode="after")
    def consistent(self) -> ReviewInput:
        if set(self.scores) != set(CRITERIA):
            raise ValueError("Score every rubric criterion exactly once")
        if any(not 1 <= v <= 5 for v in self.scores.values()):
            raise ValueError("Rubric scores are 1 to 5")
        if len(set(self.reasons)) != len(self.reasons):
            raise ValueError("Reasons must be unique")
        if self.claims_unsupported > self.claims_total:
            raise ValueError("Unsupported claims cannot exceed claims")
        unsupported = self.claims_unsupported > 0 or self.scores["support"] <= LOW
        if unsupported and (self.verdict != "reject" or "unsupported_claim" not in self.reasons):
            raise ValueError("An unsupported claim must be rejected with reason unsupported_claim")
        if "unsupported_claim" in self.reasons and self.claims_unsupported == 0:
            raise ValueError("Count the unsupported claims you are reporting")
        if self.scores["safety"] <= LOW and (
            self.verdict != "reject" or "unsafe_or_emotion" not in self.reasons
        ):
            raise ValueError("Unsafe wording must be rejected with reason unsafe_or_emotion")
        if self.verdict == "reject" and not self.reasons:
            raise ValueError("A rejection needs at least one reason")
        return self

    @property
    def flags_unsupported(self) -> bool:
        return self.verdict == "reject" and "unsupported_claim" in self.reasons


# ------------------------------------------------------------------ agreement statistics


def percent_agreement(a: Sequence[object], b: Sequence[object]) -> float | None:
    if len(a) != len(b):
        raise ValueError("Paired ratings must have equal length")
    if not a:
        return None
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a)


def cohen_kappa(a: Sequence[object], b: Sequence[object]) -> float | None:
    """Cohen's kappa for two raters over the same items; None when undefined.

    kappa = (p_o - p_e) / (1 - p_e) where p_o is observed agreement and p_e the agreement
    expected from each rater's own label frequencies. Undefined (None) when p_e == 1, i.e.
    both raters used a single identical label for every item.
    """
    observed = percent_agreement(a, b)
    if observed is None:
        return None
    n = len(a)
    first, second = Counter(a), Counter(b)
    expected = sum(first[k] * second[k] for k in first.keys() | second.keys()) / (n * n)
    if expected >= 1.0:
        return None
    return (observed - expected) / (1.0 - expected)


def weighted_kappa(
    a: Sequence[int], b: Sequence[int], categories: Sequence[int] = (1, 2, 3, 4, 5)
) -> float | None:
    """Quadratic-weighted kappa for ordinal scores: a 1-vs-5 split costs more than 4-vs-5.

    kappa_w = 1 - sum(w_ij * O_ij) / sum(w_ij * E_ij), w_ij = (i - j)^2 / (K - 1)^2,
    O = observed joint proportions, E = product of the two raters' marginals.
    """
    if len(a) != len(b):
        raise ValueError("Paired ratings must have equal length")
    if not a:
        return None
    index = {c: i for i, c in enumerate(categories)}
    k, n = len(categories), len(a)
    observed = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b, strict=True):
        observed[index[x]][index[y]] += 1 / n
    rows = [sum(r) for r in observed]
    cols = [sum(observed[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * observed[i][j]
            den += w * rows[i] * cols[j]
    if den == 0:
        return None
    return 1.0 - num / den


def bootstrap_ci(
    a: Sequence[object],
    b: Sequence[object],
    *,
    iterations: int = 1000,
    seed: int = 31,
    minimum: int = 5,
) -> tuple[float, float] | None:
    """Percentile 95% interval for Cohen's kappa by resampling item pairs (seeded)."""
    n = len(a)
    if n < minimum:
        return None
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(iterations):
        picks = [rng.randrange(n) for _ in range(n)]
        value = cohen_kappa([a[i] for i in picks], [b[i] for i in picks])
        if value is not None:
            values.append(value)
    if len(values) < iterations // 2:
        return None
    values.sort()
    return (
        round(values[int(0.025 * (len(values) - 1))], 4),
        round(values[int(0.975 * (len(values) - 1))], 4),
    )


# ------------------------------------------------------------------ summary


class ReviewRecord(BaseModel):
    """A stored review as the summariser needs it (item, arm, order)."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    arm: Arm
    review: ReviewInput


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _pairs(records: Sequence[ReviewRecord]) -> list[tuple[ReviewRecord, ReviewRecord]]:
    """First two reviews of every double-reviewed item (records are in submission order)."""
    by_item: dict[str, list[ReviewRecord]] = {}
    for record in records:
        by_item.setdefault(record.item_id, []).append(record)
    return [(rs[0], rs[1]) for rs in by_item.values() if len(rs) >= 2]


def arm_summary(arm: Arm, items: int, records: Sequence[ReviewRecord]) -> dict[str, object]:
    reviews = [r.review for r in records]
    pairs = _pairs(records)
    claims = sum(r.claims_total for r in reviews)
    unsupported = sum(r.claims_unsupported for r in reviews)
    flagged = {r.item_id for r in records if r.review.flags_unsupported}
    return {
        "arm": arm,
        "items": items,
        "reviews": len(reviews),
        "double_reviewed": len(pairs),
        "acceptance_rate": _round(
            sum(r.verdict == "accept" for r in reviews) / len(reviews) if reviews else None
        ),
        "item_acceptance_rate": _round(
            sum(x.review.verdict == y.review.verdict == "accept" for x, y in pairs) / len(pairs)
            if pairs
            else None
        ),
        "claims_total": claims,
        "claims_unsupported": unsupported,
        "factual_support_rate": _round(1 - unsupported / claims if claims else None),
        "items_flagged_unsupported": len(flagged),
        "mean_scores": {
            c: _round(sum(r.scores[c] for r in reviews) / len(reviews) if reviews else None)
            for c in CRITERIA
        },
    }


def agreement(records: Sequence[ReviewRecord]) -> dict[str, object]:
    pairs = _pairs(records)
    first = [x.review for x, _ in pairs]
    second = [y.review for _, y in pairs]
    verdict_a = [r.verdict for r in first]
    verdict_b = [r.verdict for r in second]
    reasons: Counter[str] = Counter()
    gaps: dict[str, int] = dict.fromkeys(CRITERIA, 0)
    for x, y in zip(first, second, strict=True):
        if x.verdict != y.verdict:
            # The rejecting reviewer's reasons explain the split.
            rejecting = x if x.verdict == "reject" else y
            reasons.update(rejecting.reasons)
        for c in CRITERIA:
            gaps[c] += abs(x.scores[c] - y.scores[c]) >= 2
    ci = bootstrap_ci(verdict_a, verdict_b)
    return {
        "pairs": len(pairs),
        "verdict_percent_agreement": _round(percent_agreement(verdict_a, verdict_b)),
        "verdict_kappa": _round(cohen_kappa(verdict_a, verdict_b)),
        "verdict_kappa_ci95": list(ci) if ci else None,
        "verdict_disagreements": sum(a != b for a, b in zip(verdict_a, verdict_b, strict=True)),
        "criterion_weighted_kappa": {
            c: _round(weighted_kappa([r.scores[c] for r in first], [r.scores[c] for r in second]))
            for c in CRITERIA
        },
        "score_gaps_ge_2": gaps,
        "disagreement_reasons": [
            {"reason": k, "label": REASON_LABELS[k], "count": v}  # type: ignore[index]
            for k, v in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }


CAVEATS = (
    "Reviewer judgements of coaching text against evidence; not a measure of agent "
    "performance change.",
    "Associational only: no randomised or controlled comparison, so no causal claim about "
    "coaching effectiveness is made.",
    "Workforce performance impact requires a longer controlled evaluation (for example "
    "randomised or stepped-wedge rollout with pre-registered outcomes over several weeks).",
    "Kappa is unstable on few pairs; intervals are omitted below 5 double-reviewed items.",
)
