"""Pure tests of active-learning prioritisation (no database, synthetic text only)."""

import pytest
from pydantic import ValidationError

from ml.active_learning.selection import (
    Candidate,
    LabelledContext,
    SegmentSignal,
    SelectionConfig,
    binary_entropy,
    cosine,
    disagreement,
    features,
    language_gain,
    random_selection,
    select,
    uncertainty,
)
from ml.active_learning.simulation import compare, synthetic_pool


def call(
    sample_id,
    confidence=0.9,
    text=None,
    secondary=None,
    language="en",
    owner="o1",
    keys=None,
    minutes=2.0,
    restrictions=(),
):
    return Candidate(
        sample_id=sample_id,
        group_keys=tuple(keys or (f"audio-{sample_id}",)),
        owner_key=owner,
        language=language,
        duration_seconds=minutes * 60,
        segments=(SegmentSignal(confidence=confidence, seconds=minutes * 60),),
        primary_text=text or " ".join(f"{sample_id}w{i}" for i in range(20)),
        secondary_text=secondary,
        restrictions=tuple(restrictions),
    )  # fmt: skip


CONFIG = SelectionConfig(budget_hours=10)


def test_uncertainty_measures():
    assert binary_entropy(0.5) == pytest.approx(1.0)
    assert binary_entropy(0.0) == binary_entropy(1.0) == 0.0
    assert binary_entropy(0.9) == pytest.approx(0.469, abs=1e-3)
    segments = (
        SegmentSignal(confidence=0.2, seconds=30),
        SegmentSignal(confidence=1.0, seconds=90),
    )
    # Least confidence is audio-time weighted: (0.8*30 + 0*90) / 120.
    assert uncertainty(segments) == pytest.approx(0.2)
    # Entropy treats a confidently low segment as less uncertain than a 50/50 one.
    assert uncertainty((SegmentSignal(confidence=0.2, seconds=1),), "entropy") < uncertainty(
        (SegmentSignal(confidence=0.5, seconds=1),), "entropy"
    )


def test_disagreement_language_and_novelty():
    assert disagreement("the cat sat", None) is None
    assert disagreement("The  cat sat", "the cat sat") == 0.0
    assert disagreement("the cat sat on mats", "the dog sat") == pytest.approx(3 / 5)
    assert language_gain(0, 60) == 1.0 and language_gain(60, 60) == 0.5
    a, b = features("refund the invoice today"), features("refund the invoice today")
    assert cosine(a, b) == pytest.approx(1.0)
    assert cosine(a, features("password reset for the router")) < 0.3
    assert features("") == {}


def test_queue_is_deterministic_and_explained():
    pool = [
        call("a", confidence=0.4),
        call("b", confidence=0.95),
        call("c", confidence=0.7, secondary="completely different words here"),
        call("d", confidence=0.9, language="fr"),
    ]
    first = select(pool, LabelledContext(minutes_by_language={"en": 600}), CONFIG)
    again = select(list(reversed(pool)), LabelledContext(minutes_by_language={"en": 600}), CONFIG)
    assert first == again  # input order never changes the queue
    ranked = [item.sample_id for item in first.items]
    assert ranked[0] in {"a", "d"} and ranked[-1] == "b"
    top = {item.sample_id: item for item in first.items}
    assert top["a"].uncertain and top["a"].chips[0] == "uncertainty"
    assert any("Low ASR confidence: 100% of the audio below 0.60" == r for r in top["a"].reasons)
    assert any(r.startswith("Under-covered language: fr") for r in top["d"].reasons)
    assert any(r.startswith("ASR hypotheses differ on") for r in top["c"].reasons)
    assert top["a"].signals["disagreement"] is None  # unavailable, not zero
    assert first.config_digest == CONFIG.digest()


def test_restricted_calls_are_excluded_and_counted():
    pool = [
        call("ok"),
        call("no", restrictions=["no_training_permission"]),
        call("rev", restrictions=["permission_revoked"]),
        call("hold", restrictions=["legal_hold", "evaluation_partition"]),
    ]
    result = select(pool, LabelledContext(), CONFIG)
    assert [i.sample_id for i in result.items] == ["ok"]
    assert result.eligible == 1 and result.pool == 4
    assert result.excluded == {
        "no_training_permission": 1,
        "permission_revoked": 1,
        "legal_hold": 1,
        "evaluation_partition": 1,
        "retention_expired": 0,
    }
    assert all(not c.restrictions for c in random_selection(pool, CONFIG, seed="x"))


def test_duplicates_and_near_duplicates_are_not_overselected():
    text = "the customer asked for a refund on the duplicated invoice " * 5
    pool = [
        call("orig", confidence=0.5, keys=["audio-1", "conversation-1"]),
        call("same-audio", confidence=0.3, keys=["audio-1"]),
        call("same-conversation", confidence=0.4, keys=["audio-3", "conversation-1"]),
        call("text-1", confidence=0.5, text=text),
        call("text-2", confidence=0.5, text=text + " thanks", keys=["audio-9"]),
    ]
    result = select(pool, LabelledContext(), CONFIG)
    ids = [i.sample_id for i in result.items]
    # One representative of the audio/conversation group: the most uncertain recording.
    assert sum(i in ids for i in ("orig", "same-audio", "same-conversation")) == 1
    assert "same-audio" in ids
    assert result.duplicates_skipped == 2
    assert sum(i in ids for i in ("text-1", "text-2")) == 1
    assert result.near_duplicates_skipped == 1


def test_owner_and_language_caps_and_budget():
    languages = ("en", "fr", "ar")
    pool = [
        call(f"x{i}", confidence=0.3, owner="busy", language=languages[i % 3]) for i in range(6)
    ] + [call(f"y{i}", confidence=0.8, owner=f"o{i}", language=languages[i % 3]) for i in range(6)]
    # Each call: 2 audio minutes x 4 review minutes = 8 minutes; 72 minutes fit 9 calls.
    result = select(pool, LabelledContext(), SelectionConfig(budget_hours=1.2))
    by_id = {c.sample_id: c for c in pool}
    picked = [by_id[i.sample_id] for i in result.items]
    assert len(picked) == 9 and result.used_minutes == 72.0 <= result.budget_minutes
    assert result.over_budget_skipped == 3
    # The busy owner has the most uncertain calls but cannot exceed the cap.
    assert sum(c.owner_key == "busy" for c in picked) / len(picked) <= 0.34
    assert max(sum(c.language == lang for c in picked) for lang in languages) / 9 <= 0.5
    assert not result.caps_relaxed
    homogeneous = [call(f"h{i}", owner="only") for i in range(3)]
    relaxed = select(homogeneous, LabelledContext(), CONFIG)
    assert len(relaxed.items) == 3 and relaxed.caps_relaxed


def test_no_protected_proxy_is_an_input():
    # The candidate schema has no caller, department, speaker, accent or emotion field.
    for field in ("caller_id", "department", "speaker_ids", "accent", "emotion", "gender"):
        assert field not in Candidate.model_fields
    with pytest.raises(ValidationError):
        Candidate.model_validate(call("p").model_dump() | {"caller_id": "+212600000000"})
    # Owner is used only for the cap: two calls identical except owner score the same.
    a, b = call("a1", owner="agent-1"), call("a2", owner="agent-2")
    # Scored on their own, the two calls get exactly the same priority and reasons.
    first, second = (select([c], LabelledContext(), CONFIG).items[0] for c in (a, b))
    assert (first.score, first.reasons) == (second.score, second.reasons)


@pytest.mark.parametrize(
    "overrides",
    [
        {"weights": {"uncertainty": 1.0}},
        {"weights": {"uncertainty": -1, "disagreement": 1, "language": 1, "novelty": 1}},
        {"weights": {"uncertainty": 0, "disagreement": 0, "language": 0, "novelty": 0}},
        {"budget_hours": 0},
    ],
)
def test_invalid_configuration_is_refused(overrides):
    with pytest.raises(ValidationError):
        SelectionConfig.model_validate({"budget_hours": 1} | overrides)


def test_simulation_compares_against_random_baseline():
    pool, truth = synthetic_pool(size=120)
    assert len(pool) == 120 and set(truth) == {c.sample_id for c in pool}
    result = compare("informative", budget_hours=4, random_runs=20, size=160)
    proposed, random = result["proposed"], result["random"]
    assert proposed["restricted_selected"] == 0 and random["restricted_selected"]["mean"] == 0
    assert proposed["duplicate_fraction"] <= result["uncertainty_only"]["duplicate_fraction"]
    assert proposed["errors_per_reviewer_hour"] > random["errors_per_reviewer_hour"]["p97_5"]
    assert result["random_runs"] == 20
