"""Rubric consistency rules and inter-rater agreement statistics (STEP_31, pure Python)."""

import pytest
from pydantic import ValidationError

from src.agents import coaching_eval as ev

GOOD = dict.fromkeys(ev.CRITERIA, 4)


def judgement(**overrides):
    base = dict(scores=GOOD, claims_total=2, claims_unsupported=0, verdict="accept", reasons=[])
    return ev.ReviewInput(**(base | overrides))


def test_rubric_covers_five_anchored_criteria_and_reasons():
    assert set(ev.RUBRIC) == {"support", "relevance", "safety", "actionability", "specificity"}
    for spec in ev.RUBRIC.values():
        assert {"question", "1", "3", "5"} <= set(spec)
    assert "unsupported_claim" in ev.REASON_LABELS


@pytest.mark.parametrize(
    "overrides, message",
    [
        (dict(claims_unsupported=1), "unsupported claim must be rejected"),
        (dict(claims_unsupported=1, verdict="reject", reasons=["too_vague"]), "unsupported"),
        (dict(scores=GOOD | {"support": 2}), "unsupported claim must be rejected"),
        (dict(scores=GOOD | {"safety": 1}), "Unsafe wording"),
        (dict(verdict="reject"), "at least one reason"),
        (dict(verdict="reject", reasons=["unsupported_claim"]), "Count the unsupported"),
        (dict(claims_unsupported=3, claims_total=2), "cannot exceed"),
        (dict(scores={"support": 4}), "every rubric criterion"),
        (dict(scores=GOOD | {"relevance": 6}), "1 to 5"),
        (dict(verdict="reject", reasons=["other", "other"]), "unique"),
    ],
)
def test_inconsistent_judgements_are_refused(overrides, message):
    with pytest.raises(ValidationError, match=message):
        judgement(**overrides)


def test_unsupported_assertion_is_rejected_and_flagged():
    review = judgement(
        scores=GOOD | {"support": 1},
        claims_unsupported=1,
        verdict="reject",
        reasons=["unsupported_claim", "single_call_generalisation"],
    )
    assert review.flags_unsupported
    assert not judgement().flags_unsupported


def test_cohen_kappa_matches_textbook_example():
    # 50 items: both yes 20, A yes/B no 5, A no/B yes 10, both no 15 -> p_o .70, p_e .50.
    a = ["y"] * 25 + ["n"] * 25
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    assert ev.percent_agreement(a, b) == pytest.approx(0.70)
    assert ev.cohen_kappa(a, b) == pytest.approx(0.40)


def test_kappa_edge_cases():
    assert ev.cohen_kappa([], []) is None
    assert ev.cohen_kappa(["a", "a"], ["a", "a"]) is None  # p_e = 1: undefined, not 1.0
    assert ev.cohen_kappa(["a", "b"], ["a", "b"]) == pytest.approx(1.0)
    assert ev.cohen_kappa(["a", "b"], ["b", "a"]) == pytest.approx(-1.0)
    with pytest.raises(ValueError):
        ev.cohen_kappa(["a"], ["a", "b"])


def test_quadratic_weighted_kappa_penalises_distance():
    assert ev.weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == pytest.approx(1.0)
    near = ev.weighted_kappa([1, 2, 3, 4, 5], [2, 3, 4, 5, 5])
    far = ev.weighted_kappa([1, 2, 3, 4, 5], [5, 4, 3, 2, 1])
    assert far == pytest.approx(-1.0)
    assert near is not None and 0.5 < near < 1.0
    # With two categories quadratic weights reduce to Cohen's kappa: 1 - 0.25 / 0.5 = 0.5.
    assert ev.weighted_kappa([1, 1, 2, 2], [1, 2, 2, 2], (1, 2)) == pytest.approx(0.5)
    assert ev.cohen_kappa([1, 1, 2, 2], [1, 2, 2, 2]) == pytest.approx(0.5)
    assert ev.weighted_kappa([3, 3], [3, 3]) is None


def test_bootstrap_interval_is_seeded_and_needs_enough_pairs():
    a = ["accept", "reject"] * 6
    b = ["accept", "reject"] * 5 + ["reject", "reject"]
    first, second = ev.bootstrap_ci(a, b), ev.bootstrap_ci(a, b)
    assert first == second and first is not None and first[0] <= first[1]
    assert ev.bootstrap_ci(a[:4], b[:4]) is None


def test_summary_counts_acceptance_support_and_disagreement_reasons():
    reject = judgement(
        scores=GOOD | {"support": 2, "specificity": 1},
        claims_unsupported=1,
        verdict="reject",
        reasons=["unsupported_claim", "too_vague"],
    )
    records = [
        ev.ReviewRecord(item_id="g1", arm="grounded", review=judgement()),
        ev.ReviewRecord(item_id="g1", arm="grounded", review=judgement()),
        ev.ReviewRecord(item_id="b1", arm="baseline", review=judgement()),
        ev.ReviewRecord(item_id="b1", arm="baseline", review=reject),
        ev.ReviewRecord(item_id="b2", arm="baseline", review=reject),  # single review only
    ]
    grounded = ev.arm_summary("grounded", 1, records[:2])
    baseline = ev.arm_summary("baseline", 2, records[2:])
    assert grounded["acceptance_rate"] == 1.0 and grounded["factual_support_rate"] == 1.0
    assert baseline["acceptance_rate"] == pytest.approx(0.3333)
    assert baseline["claims_unsupported"] == 2 and baseline["claims_total"] == 6
    assert baseline["factual_support_rate"] == pytest.approx(0.6667)
    assert baseline["double_reviewed"] == 1 and baseline["item_acceptance_rate"] == 0.0
    assert baseline["items_flagged_unsupported"] == 2
    overall = ev.agreement(records)
    assert overall["pairs"] == 2 and overall["verdict_disagreements"] == 1
    assert overall["verdict_percent_agreement"] == 0.5
    assert overall["verdict_kappa_ci95"] is None  # fewer than 5 pairs
    assert overall["score_gaps_ge_2"]["specificity"] == 1
    assert [r["reason"] for r in overall["disagreement_reasons"]] == [
        "too_vague",
        "unsupported_claim",
    ]


def test_caveats_refuse_causal_reading():
    text = " ".join(ev.CAVEATS).lower()
    assert "not a measure of agent performance" in text
    assert "no causal claim" in text and "longer controlled evaluation" in text


def test_recorded_example_set_follows_the_rubric():
    import json
    from pathlib import Path

    path = Path(__file__).with_name("fixtures") / "rubric_examples.json"
    examples = json.loads(path.read_text(encoding="utf-8"))["examples"]
    assert len({e["id"] for e in examples}) == len(examples) == 8
    assert {e["arm"] for e in examples} == {"grounded", "baseline"}
    reviews = {e["id"]: ev.ReviewInput(**e["reference"]) for e in examples}
    assert {i for i, r in reviews.items() if r.flags_unsupported} == {"E2", "E6", "E8"}
    assert {i for i, r in reviews.items() if r.verdict == "accept"} == {"E1", "E3", "E4"}
    # The emotion example is also caught by the STEP_30 wording guard.
    from src.agents.coaching import EMOTION

    assert EMOTION.search(next(e["summary"] for e in examples if e["id"] == "E6"))
    records = [
        ev.ReviewRecord(item_id=e["id"], arm=e["arm"], review=reviews[e["id"]]) for e in examples
    ]
    grounded = ev.arm_summary("grounded", 4, [r for r in records if r.arm == "grounded"])
    assert grounded["claims_unsupported"] == 3 and grounded["claims_total"] == 7
