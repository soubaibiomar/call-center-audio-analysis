"""ASR comparison rules: scoring, slices and the pre-registered decision."""

from pathlib import Path

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")

from ml.evaluation.evaluate_asr import SliceResult, compare, describe, plain, score  # noqa: E402
from ml.training.clips import Clip  # noqa: E402


def clip(text, name="test", language="fr"):
    return Clip(
        sample_id="x", slice=name, language=language, path=Path("x.wav"),
        audio_sha256="a" * 64, text=text, seconds=2.0,
    )  # fmt: skip


def result(name, errors, words=10):
    return SliceResult(
        slice=name, language="fr", clips=1, audio_seconds=1.0, reference_words=words,
        word_errors=errors, reference_chars=50, char_errors=errors,
        strict_word_errors=errors, strict_reference_words=words,
    )  # fmt: skip


def test_scores_count_words_and_characters_per_slice():
    rows = score(
        [
            (clip("Bonjour, le monde."), "bonjour le monde"),
            (clip("Un deux trois"), "un deux"),
            (clip("Hello", "other", "en"), "hello"),
        ]
    )
    test = next(r for r in rows if r.slice == "test")
    assert (test.clips, test.reference_words, test.word_errors) == (2, 6, 1)
    assert test.strict_word_errors == 3  # punctuation counts in the strict policy
    assert describe(rows)[1]["wer"] == round(1 / 6, 4)


def test_normalisation_keeps_french_accents_and_joins_marks():
    assert plain("L'Été, déjà !") == "l été déjà"
    assert plain("été") == "été"
    assert plain("مَرْحَبًا") == "مرحبا"


@pytest.mark.parametrize(
    ("test_errors", "replay_errors", "words", "verdict", "advice"),
    [
        (3, 0, 2000, "better_on_test", "eligible_for_review"),
        (3, 0, 20, "better_on_test", "do_not_promote"),  # too little evidence
        (3, 1, 2000, "better_on_test", "do_not_promote"),  # forgot something else
        (5, 0, 2000, "no_difference", "do_not_promote"),
        (6, 0, 2000, "worse_on_test", "do_not_promote"),
    ],
)
def test_a_candidate_never_wins_by_default(test_errors, replay_errors, words, verdict, advice):
    outcome = compare(
        [result("test", 5, words), result("replay", 0)],
        [result("test", test_errors, words), result("replay", replay_errors)],
        "test",
    )
    assert (outcome["verdict"], outcome["recommendation"]) == (verdict, advice)


def test_models_must_see_the_same_slices():
    with pytest.raises(ValueError, match="same slices"):
        compare([result("test", 1)], [result("other", 1)], "test")
