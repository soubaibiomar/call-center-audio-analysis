"""Explainable active-learning prioritisation of calls for transcript annotation (STEP_32).

Ranks permitted, unlabelled calls by four signals and picks a queue that fits a reviewer-hour
budget:

* uncertainty: how unsure the ASR was (least confidence or binary entropy, weighted by audio
  time);
* disagreement: word-level difference between two ASR hypotheses of the same audio;
* language coverage: how little labelled audio already exists in the call's language;
* novelty: how unlike the call is to labelled and already-queued transcripts.

Guards:

* Calls with any restriction (no training permission, revoked permission, legal hold,
  evaluation partition, expired retention) are excluded before scoring.
* Exact duplicates (shared audio or conversation key) collapse to one representative, and
  near-duplicate transcripts are skipped.
* No single owner (agent) may dominate the queue. The owner key is used only for this cap and
  is never a scoring feature. Caller id, department, speaker identity and emotion are not
  inputs at all, so protected or demographic proxies cannot raise a call's priority.

Low confidence prioritises review. It is never treated as a label.
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.datasets.asr_benchmark import edit_distance, normalize

Signal = Literal["uncertainty", "disagreement", "language", "novelty"]
SIGNALS: tuple[Signal, ...] = ("uncertainty", "disagreement", "language", "novelty")
Restriction = Literal[
    "no_training_permission",
    "permission_revoked",
    "legal_hold",
    "evaluation_partition",
    "retention_expired",
]
RESTRICTIONS: tuple[Restriction, ...] = (
    "no_training_permission",
    "permission_revoked",
    "legal_hold",
    "evaluation_partition",
    "retention_expired",
)
Method = Literal["least_confidence", "entropy"]
UNKNOWN_LANGUAGE = "unknown"
DIMENSIONS = 1 << 16  # hashed feature space for novelty
DEFAULT_WEIGHTS: dict[Signal, float] = {
    "uncertainty": 0.35,
    "disagreement": 0.25,
    "language": 0.2,
    "novelty": 0.2,
}


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SegmentSignal(Frozen):
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    seconds: float = Field(gt=0, allow_inf_nan=False)


class Candidate(Frozen):
    sample_id: str = Field(min_length=1, max_length=64)
    # Opaque digests (audio checksum, conversation key): shared key means same recording.
    group_keys: tuple[str, ...] = ()
    # Opaque owner digest, used only for the concentration cap, never as a feature.
    owner_key: str = Field(min_length=1, max_length=64)
    language: str | None = Field(default=None, max_length=30)
    duration_seconds: float = Field(gt=0, le=4 * 3600, allow_inf_nan=False)
    segments: tuple[SegmentSignal, ...] = Field(min_length=1, max_length=2000)
    primary_text: str = Field(max_length=200_000)
    secondary_text: str | None = Field(default=None, max_length=200_000)
    restrictions: tuple[Restriction, ...] = ()


class LabelledContext(Frozen):
    """What is already labelled: minutes per language and transcripts (for novelty)."""

    minutes_by_language: dict[str, float] = Field(default_factory=dict)
    texts: tuple[str, ...] = ()


class SelectionConfig(Frozen):
    budget_hours: float = Field(gt=0, le=200, allow_inf_nan=False)
    # ASSUMPTION, not a measurement: minutes of reviewer time per minute of audio for a full
    # timestamped transcript correction. Replace with measured review time when available.
    review_minutes_per_audio_minute: float = Field(default=4.0, gt=0, le=30)
    weights: dict[Signal, float] = Field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    method: Method = "least_confidence"
    low_confidence: float = Field(default=0.6, gt=0, lt=1)
    near_duplicate: float = Field(default=0.75, gt=0, le=1)
    max_owner_share: float = Field(default=0.34, gt=0, le=1)
    # Coverage favours rare languages; this cap stops it from replacing one imbalance by another.
    max_language_share: float = Field(default=0.5, gt=0, le=1)
    language_target_minutes: float = Field(default=60.0, gt=0)
    max_items: int = Field(default=200, ge=1, le=1000)
    seed: str = Field(default="step32", min_length=1, max_length=64)

    @model_validator(mode="after")
    def complete_weights(self) -> SelectionConfig:
        if set(self.weights) != set(SIGNALS):
            raise ValueError("Give a weight for every signal")
        if any(w < 0 or not math.isfinite(w) for w in self.weights.values()):
            raise ValueError("Weights must be finite and non-negative")
        if sum(self.weights.values()) <= 0:
            raise ValueError("At least one weight must be positive")
        return self

    def digest(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]


class Ranked(Frozen):
    rank: int
    sample_id: str
    score: float
    signals: dict[Signal, float | None]
    reasons: tuple[str, ...]
    chips: tuple[Signal, ...]
    uncertain: bool
    low_confidence_share: float
    language: str | None
    review_minutes: float


class Selection(Frozen):
    items: tuple[Ranked, ...]
    pool: int
    eligible: int
    excluded: dict[Restriction, int]
    duplicates_skipped: int
    near_duplicates_skipped: int
    over_budget_skipped: int
    budget_minutes: float
    used_minutes: float
    caps_relaxed: bool
    config_digest: str


# ----------------------------------------------------------------------------- signals


def binary_entropy(p: float) -> float:
    """Entropy in bits of a yes/no outcome with probability p: 0 when sure, 1 at p = 0.5."""
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def uncertainty(segments: Sequence[SegmentSignal], method: Method = "least_confidence") -> float:
    """Audio-time-weighted uncertainty in [0, 1].

    least_confidence: mean of (1 - confidence), monotone (a 0.2 segment is more uncertain than
    a 0.5 one). entropy: mean binary entropy, highest at 0.5, so a confidently-low segment
    counts as less uncertain.
    """
    total = sum(s.seconds for s in segments)
    if method == "entropy":
        value = sum(binary_entropy(s.confidence) * s.seconds for s in segments)
    else:
        value = sum((1.0 - s.confidence) * s.seconds for s in segments)
    return value / total


def low_confidence_share(segments: Sequence[SegmentSignal], threshold: float) -> float:
    total = sum(s.seconds for s in segments)
    return sum(s.seconds for s in segments if s.confidence < threshold) / total


def disagreement(primary: str, secondary: str | None) -> float | None:
    """Word edit distance between two hypotheses divided by the longer one; None if absent."""
    if secondary is None:
        return None
    a, b = normalize(primary).split(), normalize(secondary).split()
    longest = max(len(a), len(b))
    if longest == 0:
        return 0.0
    return min(1.0, edit_distance(a, b) / longest)


def language_gain(minutes: float, target: float) -> float:
    """1.0 for a language with no labelled audio, 0.5 once it reaches the target minutes."""
    return 1.0 / (1.0 + max(0.0, minutes) / target)


def features(text: str) -> dict[int, float]:
    """L2-normalised hashed unigrams and bigrams (deterministic blake2b, not Python hash)."""
    words = normalize(text).split()
    grams = words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]
    counts: dict[int, float] = defaultdict(float)
    for gram in grams:
        bucket = int.from_bytes(hashlib.blake2b(gram.encode(), digest_size=4).digest(), "big")
        counts[bucket % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(v * v for v in counts.values()))
    return {k: v / norm for k, v in counts.items()} if norm else {}


def cosine(a: dict[int, float], b: dict[int, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())


def max_similarity(vector: dict[int, float], references: Iterable[dict[int, float]]) -> float:
    return max((cosine(vector, ref) for ref in references), default=0.0)


def _order(seed: str, sample_id: str) -> str:
    return hashlib.sha256(f"{seed}:{sample_id}".encode()).hexdigest()


def _language(candidate: Candidate) -> str:
    return (candidate.language or UNKNOWN_LANGUAGE).lower()


def review_minutes(candidate: Candidate, config: SelectionConfig) -> float:
    return candidate.duration_seconds / 60.0 * config.review_minutes_per_audio_minute


# ---------------------------------------------------------------------------- selection


def _duplicate_groups(candidates: Sequence[Candidate]) -> list[list[Candidate]]:
    """Union-find over shared group keys: calls sharing audio or conversation are one group."""
    parent = list(range(len(candidates)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[str, int] = {}
    for index, candidate in enumerate(candidates):
        for key in candidate.group_keys:
            if key in owner:
                parent[find(index)] = find(owner[key])
            else:
                owner[key] = index
    groups: dict[int, list[Candidate]] = defaultdict(list)
    for index, candidate in enumerate(candidates):
        groups[find(index)].append(candidate)
    return list(groups.values())


def _reasons(
    candidate: Candidate,
    signals: dict[Signal, float | None],
    weights: dict[Signal, float],
    share: float,
    minutes: float,
    config: SelectionConfig,
) -> tuple[tuple[str, ...], tuple[Signal, ...]]:
    found: list[tuple[float, Signal, str]] = []
    u, d, g, n = (signals[s] for s in SIGNALS)
    if u is not None and (u >= 0.3 or share >= 0.25):
        found.append(
            (
                weights["uncertainty"] * u,
                "uncertainty",
                f"Low ASR confidence: {share:.0%} of the audio below {config.low_confidence:.2f}",
            )
        )
    if d is not None and d >= 0.15:
        found.append(
            (
                weights["disagreement"] * d,
                "disagreement",
                f"ASR hypotheses differ on {d:.0%} of words",
            )
        )
    if g is not None and g >= 0.5:
        found.append(
            (
                weights["language"] * g,
                "language",
                f"Under-covered language: {_language(candidate)}"
                f" ({minutes:.0f} min labelled or queued)",
            )
        )
    if n is not None and n >= 0.5:
        found.append(
            (
                weights["novelty"] * n,
                "novelty",
                f"Unlike labelled and queued calls (closest similarity {1 - n:.2f})",
            )
        )
    found.sort(key=lambda item: (-item[0], SIGNALS.index(item[1])))
    if not found:
        return ("No strong signal: fills remaining budget",), ()
    return tuple(text for _, _, text in found), tuple(signal for _, signal, _ in found)


def select(
    candidates: Sequence[Candidate],
    context: LabelledContext,
    config: SelectionConfig,
) -> Selection:
    """Greedy, deterministic selection under a reviewer-hour budget.

    Each round re-scores the remaining calls, because language coverage and novelty depend on
    what has already been queued, then takes the best call that fits the budget and the owner
    and language caps. Ties are broken by a seeded SHA-256 order, never by input order.
    """
    excluded: dict[Restriction, int] = {r: 0 for r in RESTRICTIONS}
    eligible: list[Candidate] = []
    for candidate in candidates:
        if candidate.restrictions:
            for restriction in set(candidate.restrictions):
                excluded[restriction] += 1
        else:
            eligible.append(candidate)

    fixed: dict[str, tuple[float, float | None, float]] = {}
    for candidate in eligible:
        fixed[candidate.sample_id] = (
            uncertainty(candidate.segments, config.method),
            disagreement(candidate.primary_text, candidate.secondary_text),
            low_confidence_share(candidate.segments, config.low_confidence),
        )

    def static(candidate: Candidate) -> tuple[float, str]:
        u, d, _ = fixed[candidate.sample_id]
        return (u + (d or 0.0), _order(config.seed, candidate.sample_id))

    # One representative per exact-duplicate group: the most uncertain/disagreeing recording.
    remaining: list[Candidate] = []
    duplicates = 0
    for group in _duplicate_groups(eligible):
        group.sort(key=static, reverse=True)
        remaining.append(group[0])
        duplicates += len(group) - 1

    vectors = {c.sample_id: features(c.primary_text) for c in remaining}
    labelled = [features(text) for text in context.texts]
    # Closest similarity to anything labelled or queued, updated incrementally per pick.
    closest = {key: max_similarity(vector, labelled) for key, vector in vectors.items()}
    language_minutes = {k.lower(): v for k, v in context.minutes_by_language.items()}
    budget = config.budget_hours * 60.0
    used = 0.0
    chosen: list[Ranked] = []
    owners: dict[str, int] = defaultdict(int)
    languages: dict[str, int] = defaultdict(int)
    near = over = 0
    relaxed = False

    while remaining and len(chosen) < config.max_items:
        scored: list[tuple[float, str, Candidate, dict[Signal, float | None]]] = []
        for candidate in list(remaining):
            cost = review_minutes(candidate, config)
            if used + cost > budget + 1e-9:
                remaining.remove(candidate)
                over += 1
                continue
            similarity = closest[candidate.sample_id]
            if similarity >= config.near_duplicate:
                remaining.remove(candidate)
                near += 1
                continue
            u, d, _ = fixed[candidate.sample_id]
            signals: dict[Signal, float | None] = {
                "uncertainty": u,
                "disagreement": d,
                "language": language_gain(
                    language_minutes.get(_language(candidate), 0.0),
                    config.language_target_minutes,
                ),
                "novelty": 1.0 - similarity,
            }
            active = {s: w for s, w in config.weights.items() if signals[s] is not None and w > 0}
            total = sum(active.values())
            score = (
                sum(w * (signals[s] or 0.0) for s, w in active.items()) / total if total else 0.0
            )
            scored.append((score, _order(config.seed, candidate.sample_id), candidate, signals))
        if not scored:
            break
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        # Floor keeps every share at or below its cap once the queue has a few items.
        owner_limit = max(1, math.floor(config.max_owner_share * (len(chosen) + 1)))
        language_limit = max(1, math.floor(config.max_language_share * (len(chosen) + 1)))
        pick = next(
            (
                s
                for s in scored
                if owners[s[2].owner_key] < owner_limit
                and languages[_language(s[2])] < language_limit
            ),
            None,
        )
        if pick is None:
            # Every remaining call comes from an owner or language already at its cap: keep
            # filling, but say so, because the pool itself lacks diversity.
            relaxed = True
            pick = scored[0]
        score, _, candidate, signals = pick
        language = _language(candidate)
        cost = review_minutes(candidate, config)
        share = fixed[candidate.sample_id][2]
        reasons, chips = _reasons(
            candidate, signals, config.weights, share, language_minutes.get(language, 0.0), config
        )
        chosen.append(
            Ranked(
                rank=len(chosen) + 1,
                sample_id=candidate.sample_id,
                score=round(score, 4),
                signals={k: None if v is None else round(v, 4) for k, v in signals.items()},
                reasons=reasons,
                chips=chips,
                uncertain=share >= 0.25 or (signals["uncertainty"] or 0.0) >= 0.35,
                low_confidence_share=round(share, 4),
                language=candidate.language,
                review_minutes=round(cost, 2),
            )
        )
        remaining.remove(candidate)
        picked = vectors[candidate.sample_id]
        for other in remaining:
            closest[other.sample_id] = max(
                closest[other.sample_id], cosine(vectors[other.sample_id], picked)
            )
        owners[candidate.owner_key] += 1
        languages[language] += 1
        used += cost
        language_minutes[language] = language_minutes.get(language, 0.0) + (
            candidate.duration_seconds / 60.0
        )

    return Selection(
        items=tuple(chosen),
        pool=len(candidates),
        eligible=len(eligible),
        excluded=excluded,
        duplicates_skipped=duplicates,
        near_duplicates_skipped=near,
        over_budget_skipped=over,
        budget_minutes=round(budget, 2),
        used_minutes=round(used, 2),
        caps_relaxed=relaxed,
        config_digest=config.digest(),
    )


def random_selection(
    candidates: Sequence[Candidate], config: SelectionConfig, seed: str
) -> list[Candidate]:
    """Baseline: uniform random order over *permitted* calls, filled to the same budget.

    Restrictions are still enforced, because training permission is not optional; there is no
    de-duplication, cap or scoring.
    """
    pool = sorted(
        (c for c in candidates if not c.restrictions), key=lambda c: _order(seed, c.sample_id)
    )
    budget = config.budget_hours * 60.0
    used = 0.0
    picked: list[Candidate] = []
    for candidate in pool:
        cost = review_minutes(candidate, config)
        if used + cost <= budget + 1e-9 and len(picked) < config.max_items:
            picked.append(candidate)
            used += cost
    return picked
