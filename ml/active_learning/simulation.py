"""Synthetic pool with known ground truth to compare random sampling and active learning.

Everything here is generated. Each synthetic call has:

* a reference transcript and a primary ASR hypothesis with a known number of word errors;
* an independent second hypothesis;
* per-segment confidences;
* a language, an owner, duplicate links and restrictions.

The ground truth lets the benchmark count how many real ASR errors a selection would put in
front of reviewers per reviewer hour. It does not train a model, so it cannot measure WER
gain after fine-tuning.

Two scenarios:

* ``informative``: confidence tracks the true error rate, as it partly does for Whisper.
* ``uninformative``: confidence and the second hypothesis are unrelated to errors, the case
  where uncertainty and disagreement sampling should lose their advantage.
"""

from __future__ import annotations

import random
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ml.active_learning.selection import (
    Candidate,
    LabelledContext,
    Restriction,
    SegmentSignal,
    SelectionConfig,
    random_selection,
    review_minutes,
    select,
    uncertainty,
)

Scenario = Literal["informative", "uninformative"]
LANGUAGES = (("en", 0.70, 0.12), ("fr", 0.20, 0.22), ("ar", 0.10, 0.35))  # code, share, base WER
TOPICS = 8
OWNERS = 12


@dataclass(frozen=True)
class Truth:
    word_errors: int
    content: str  # duplicate-content group: copies of one conversation share it
    language: str
    owner: str
    restricted: bool


def _words(rng: random.Random, topic: int, n: int) -> list[str]:
    common = [f"w{i}" for i in range(400)]
    topical = [f"t{topic}_{i}" for i in range(150)]
    return [rng.choice(topical if rng.random() < 0.4 else common) for _ in range(n)]


def _corrupt(rng: random.Random, words: Sequence[str], rate: float) -> tuple[list[str], int]:
    out, errors = [], 0
    for word in words:
        if rng.random() < rate:
            out.append(f"x{rng.randrange(10_000)}")
            errors += 1
        else:
            out.append(word)
    return out, errors


def synthetic_pool(
    seed: int = 32, size: int = 400, scenario: Scenario = "informative"
) -> tuple[list[Candidate], dict[str, Truth]]:
    rng = random.Random(seed)
    owner_weights = [6.0] + [1.0] * (OWNERS - 1)  # one owner has about a third of the calls
    candidates: list[Candidate] = []
    truth: dict[str, Truth] = {}
    originals: list[tuple[str, list[str], list[str], str, float, str]] = []
    for index in range(size):
        sample_id = f"s{index:04d}"
        roll = rng.random()
        if originals and roll < 0.15:
            # A copy of an earlier conversation. Below 0.10: the same recording uploaded again
            # (shares the audio key). Otherwise: a re-encoded recording with a new audio key.
            # ASR output of the same audio is nearly the same, so the copy reuses the earlier
            # hypothesis with a little extra noise.
            src_id, words, base_primary, language, wer, audio = rng.choice(originals)
            if roll >= 0.10:
                audio = f"audio-{sample_id}"
            content, group_keys = src_id, (audio,)
            primary, _ = _corrupt(rng, base_primary, 0.03)
            errors = sum(a != b for a, b in zip(primary, words, strict=True))
        else:
            language = rng.choices([c for c, _, _ in LANGUAGES], [s for _, s, _ in LANGUAGES])[0]
            base = next(b for c, _, b in LANGUAGES if c == language)
            topic = rng.randrange(TOPICS)
            difficulty = 0.6 + 0.15 * (topic % 4)
            wer = min(0.8, max(0.01, rng.gauss(base * difficulty, 0.05)))
            words = _words(rng, topic, rng.randint(200, 600))
            audio = f"audio-{sample_id}"
            content, group_keys = sample_id, (audio,)
            primary, errors = _corrupt(rng, words, wer)
            originals.append((sample_id, words, primary, language, wer, audio))
        if scenario == "informative":
            # An independent second system: where the two differ, at least one is wrong.
            second_rate = min(0.9, max(0.0, wer * 0.8 + rng.gauss(0, 0.03)))
            secondary, _ = _corrupt(rng, words, second_rate)
        else:
            # A second system that copies the first one's mistakes and adds unrelated noise:
            # disagreement then says nothing about the true error rate.
            secondary, _ = _corrupt(rng, primary, rng.uniform(0.05, 0.3))
        n_segments = max(1, len(words) // 20)
        seconds = rng.uniform(120.0, 480.0) / n_segments  # calls last 2 to 8 minutes
        segments = []
        for _ in range(n_segments):
            if scenario == "informative":
                conf = min(0.99, max(0.05, 1.0 - 1.6 * wer + rng.gauss(0, 0.08)))
            else:
                conf = rng.uniform(0.55, 0.97)
            segments.append(SegmentSignal(confidence=conf, seconds=seconds))
        restrictions: list[Restriction] = []
        r = rng.random()
        if r < 0.15:
            restrictions.append("no_training_permission")
        elif r < 0.18:
            restrictions.append("evaluation_partition")
        elif r < 0.20:
            restrictions.append("legal_hold")
        owner = f"owner-{rng.choices(range(OWNERS), owner_weights)[0]}"
        candidates.append(
            Candidate(
                sample_id=sample_id,
                group_keys=group_keys,
                owner_key=owner,
                language=language,
                duration_seconds=sum(s.seconds for s in segments),
                segments=tuple(segments),
                primary_text=" ".join(primary),
                secondary_text=" ".join(secondary),
                restrictions=tuple(restrictions),
            )
        )
        truth[sample_id] = Truth(errors, content, language, owner, bool(restrictions))
    return candidates, truth


def starting_context(seed: int = 7) -> LabelledContext:
    """A small existing labelled set: English only, two topics."""
    rng = random.Random(seed)
    texts = tuple(" ".join(_words(rng, rng.choice((0, 1)), 100)) for _ in range(12))
    return LabelledContext(minutes_by_language={"en": 120.0, "fr": 10.0}, texts=texts)


def evaluate(
    picked: Sequence[Candidate], truth: dict[str, Truth], config: SelectionConfig
) -> dict[str, float]:
    """Outcome metrics of one selection against the synthetic ground truth.

    errors_exposed counts word errors once per distinct conversation: labelling a copy of a
    conversation already in the queue teaches nothing new. duplicate_fraction is the share of
    queued calls whose conversation is already in the queue (exact or near duplicate).
    """
    minutes = sum(review_minutes(c, config) for c in picked)
    hours = minutes / 60.0
    seen: set[str] = set()
    exposed = duplicates = 0
    for candidate in picked:
        t = truth[candidate.sample_id]
        if t.content in seen:
            duplicates += 1
        else:
            seen.add(t.content)
            exposed += t.word_errors
    languages = Counter(truth[c.sample_id].language for c in picked)
    owners = Counter(truth[c.sample_id].owner for c in picked)
    n = len(picked)
    return {
        "items": float(n),
        "reviewer_hours": round(hours, 3),
        "errors_exposed": float(exposed),
        "errors_per_reviewer_hour": round(exposed / hours, 2) if hours else 0.0,
        "duplicate_fraction": round(duplicates / n, 4) if n else 0.0,
        "languages_covered": float(len(languages)),
        "non_english_share": round(1 - languages.get("en", 0) / n, 4) if n else 0.0,
        "max_owner_share": round(max(owners.values()) / n, 4) if n else 0.0,
        "restricted_selected": float(sum(truth[c.sample_id].restricted for c in picked)),
    }


def _summary(values: Sequence[float]) -> dict[str, float]:
    ordered = sorted(values)
    k = len(ordered)
    return {
        "mean": round(statistics.fmean(ordered), 4),
        "p2_5": round(ordered[int(0.025 * (k - 1))], 4),
        "p97_5": round(ordered[int(0.975 * (k - 1))], 4),
    }


def compare(
    scenario: Scenario,
    budget_hours: float = 8.0,
    random_runs: int = 200,
    seed: int = 32,
    size: int = 400,
) -> dict[str, object]:
    """Proposed selection vs uncertainty-only vs random (mean and 95% range over seeds)."""
    candidates, truth = synthetic_pool(seed=seed, size=size, scenario=scenario)
    context = starting_context()
    config = SelectionConfig(budget_hours=budget_hours)
    by_id = {c.sample_id: c for c in candidates}

    proposed = select(candidates, context, config)
    proposed_picked = [by_id[r.sample_id] for r in proposed.items]
    # Ablation: the same selection without the language-coverage signal, to show how much of
    # the gain comes from choosing rarer languages (which the generator makes harder).
    no_language = select(
        candidates,
        context,
        config.model_copy(update={"weights": config.weights | {"language": 0.0}}),
    )

    permitted = sorted(
        (c for c in candidates if not c.restrictions),
        key=lambda c: (-uncertainty(c.segments), c.sample_id),
    )
    naive: list[Candidate] = []
    used = 0.0
    for candidate in permitted:  # top-uncertainty only: no diversity, de-duplication or caps
        cost = review_minutes(candidate, config)
        if used + cost <= budget_hours * 60:
            naive.append(candidate)
            used += cost

    runs = [
        evaluate(random_selection(candidates, config, seed=f"random-{i}"), truth, config)
        for i in range(random_runs)
    ]
    metrics = runs[0].keys()
    return {
        "scenario": scenario,
        "pool": len(candidates),
        "permitted": sum(not c.restrictions for c in candidates),
        "budget_hours": budget_hours,
        "review_minutes_per_audio_minute": config.review_minutes_per_audio_minute,
        "proposed": evaluate(proposed_picked, truth, config)
        | {
            "duplicates_skipped": float(proposed.duplicates_skipped),
            "near_duplicates_skipped": float(proposed.near_duplicates_skipped),
            "caps_relaxed": float(proposed.caps_relaxed),
        },
        "proposed_without_language": evaluate(
            [by_id[r.sample_id] for r in no_language.items], truth, config
        ),
        "uncertainty_only": evaluate(naive, truth, config),
        "random": {m: _summary([run[m] for run in runs]) for m in metrics},
        "random_runs": random_runs,
        "config": config.model_dump(mode="json"),
    }
