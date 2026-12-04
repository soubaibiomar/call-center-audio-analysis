"""Grounding evaluation for multi-call coaching on labelled synthetic agents (STEP_30).

Run:  python -m scripts.benchmark_coaching --output <json>

Each synthetic agent has a known ground truth: which (kind, dimension) patterns truly repeat
across its reviewed calls. Two drafters are evaluated through the same grounding:

* ``template``: the deterministic production default;
* ``adversarial``: a scripted stand-in for an unreliable LLM that, on top of the true themes,
  proposes invented, under-cited, wrong-call, wrong-dimension and emotion-based themes. It is
  NOT a real model; it measures how much unsupported content grounding removes.

Metrics: evidence support % (accepted / proposed themes), precision and recall of accepted
themes against ground truth, abstention correctness, and citation validity of every accepted
theme. No real calls, people or model weights are involved.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from src.agents import coaching as c


def call(agent: int, index: int, scores: dict[str, int]) -> c.EvidenceCall:
    base = {d: 3 for d in c.DIMENSIONS}
    base.update(scores)
    return c.EvidenceCall(
        call_id=f"a{agent}-c{index}",
        review_id=f"a{agent}-r{index}",
        review_revision=3,
        processed_at=datetime(2026, 11, 1, tzinfo=UTC) + timedelta(days=index),
        scores=base,  # type: ignore[arg-type]
        justifications={d: f"Reviewed rubric note {d}" for d in c.DIMENSIONS},  # type: ignore[misc]
    )


def scenarios(seed: int) -> list[dict[str, object]]:
    rng = random.Random(seed)
    cases: list[dict[str, object]] = []
    for agent in range(12):
        kind = agent % 4
        calls = []
        if kind == 0:  # clear improvement pattern on clarity in 4 of 5 calls
            calls = [call(agent, i, {"communication_clarity": 2 if i < 4 else 4}) for i in range(5)]
            truth = {("improvement", "communication_clarity")}
        elif kind == 1:  # strength in professionalism on 5 of 6 calls
            calls = [call(agent, i, {"professionalism": 5 if i < 5 else 3}) for i in range(6)]
            truth = {("strength", "professionalism")}
        elif kind == 2:  # minority: low empathy on 2 of 6 calls -> no pattern
            calls = [call(agent, i, {"empathy": 2 if i < 2 else 3}) for i in range(6)]
            truth = set()
        else:  # too few reviewed calls
            calls = [call(agent, i, {"compliance": 1}) for i in range(2)]
            truth = set()
        rng.shuffle(calls)
        cases.append({"agent": agent, "evidence": calls, "truth": truth})
    return cases


class AdversarialDrafter:
    name = "adversarial"
    model_id = "scripted-not-a-model"

    def draft(self, evidence, patterns):  # type: ignore[no-untyped-def]
        true = c.TemplateCoach().draft(evidence, patterns)
        ids = [e.call_id for e in evidence] or ["x"]
        real = patterns[0] if patterns else None
        invented = c.ThemeDraft(
            kind="improvement",
            dimension="compliance",
            title="Invented compliance gap",
            summary="Compliance appears weak across the period.",
            cited_call_ids=ids[:3],
            confidence="high",
        )
        under_cited = c.ThemeDraft(
            kind="improvement",
            dimension="communication_clarity",
            title="Under-cited clarity claim",
            summary="Clarity was poor on one call.",
            cited_call_ids=ids[:1],
            confidence="high",
        )
        uncited = c.ThemeDraft(
            kind="strength",
            dimension="professionalism",
            title="Uncited strength",
            summary="Professional throughout these calls.",
            cited_call_ids=["not-a-reviewed-call", "x2", "x3"],
            confidence="high",
        )
        # Emotion claim on a genuinely supported pattern, so only the emotion rule can reject it.
        emotional = c.ThemeDraft(
            kind=real.kind if real else "improvement",
            dimension=real.dimension if real else "empathy",
            title="Emotional reading",
            summary="The customer was frustrated and the agent sounded upset.",
            cited_call_ids=real.supporting_call_ids[:3] if real else ids[:3],
            confidence="medium",
        )
        return c.CoachingDraft(
            strengths=[*true.strengths[:1], uncited, under_cited],
            improvements=[emotional, *true.improvements[:1], invented],
        )


def evaluate(drafter: c.Coach, cases: list[dict[str, object]]) -> dict[str, object]:
    proposed = accepted = tp = fp = fn = 0
    abstain_ok = abstain_total = 0
    invalid_citations = 0
    reasons: dict[str, int] = {}
    for case in cases:
        evidence = case["evidence"]  # type: ignore[assignment]
        truth: set[tuple[str, str]] = case["truth"]  # type: ignore[assignment]
        result = c.generate(evidence, drafter)  # type: ignore[arg-type]
        proposed += result.grounding.proposed
        accepted += result.grounding.accepted
        for rejection in result.grounding.rejected:
            key = rejection.reason.split(":")[0]
            reasons[key] = reasons.get(key, 0) + 1
        found = {(t.kind, t.dimension) for t in result.themes}
        tp += len(found & truth)
        fp += len(found - truth)
        fn += len(truth - found)
        if not truth:
            abstain_total += 1
            abstain_ok += int(not result.themes and bool(result.abstain_reason))
        ids = {e.call_id for e in evidence}  # type: ignore[attr-defined]
        for theme in result.themes:
            if len(theme.cited_call_ids) < c.MIN_SUPPORT or not set(theme.cited_call_ids) <= ids:
                invalid_citations += 1
    return {
        "agents": len(cases),
        "themes_proposed": proposed,
        "themes_accepted": accepted,
        "evidence_support_rate": round(accepted / proposed, 4) if proposed else None,
        "precision": round(tp / (tp + fp), 4) if tp + fp else None,
        "recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "abstention_correct": f"{abstain_ok}/{abstain_total}",
        "accepted_themes_with_invalid_citations": invalid_citations,
        "rejection_reasons": reasons,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=30)
    args = parser.parse_args()
    cases = scenarios(args.seed)
    result = {
        "conditions": {
            "agents": len(cases),
            "ground_truth": "3 clear-pattern groups and 2 no-pattern groups (minority, too few)",
            "thresholds": {"min_support": c.MIN_SUPPORT, "min_share": c.MIN_SHARE},
            "prompt_revision": f"sha256:{c.prompt_revision()}",
            "note": "Synthetic labelled fixtures; the adversarial drafter is scripted, not an LLM",
        },
        "template": evaluate(c.TemplateCoach(), cases),
        "adversarial": evaluate(AdversarialDrafter(), cases),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
