"""Permission-checked dataset snapshots: which samples may train a model, and in which split.

A snapshot is metadata only. It names recordings and verified transcripts by SHA-256 and an
opaque reference; audio and transcript text stay in their restricted store. Deleting them
there is therefore enough to erase a person's data, while an old snapshot still shows which
models were trained on it.

Rules:

* a sample enters a snapshot only with approved, unexpired, unrevoked rights for both
  training and evaluation, and a human-verified transcript;
* samples sharing a recording, conversation or speaker always share a split;
* known samples never change split, and nothing new may join a held-out group, including
  groups whose samples were since removed;
* the dataset hash covers every field, so any change gives a different version.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Literal, get_args

from pydantic import ConfigDict, Field, model_validator

from src.datasets.manifest import Digest, Language, Manifest, StrictModel, Token
from src.datasets.split import Split, split_components

Exclusion = Literal[
    "rights_not_approved",
    "purpose_not_permitted",
    "retention_expired",
    "revoked",
    "label_not_verified",
    "held_out_group",
    "removed_at_source",
]
EXCLUSIONS: tuple[Exclusion, ...] = get_args(Exclusion)
SPLITS: tuple[Split, ...] = get_args(Split)


def digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def key_digest(kind: str, value: str) -> str:
    """Same scheme as the platform's partition keys, so both sources group together."""
    return hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()


class SourceRecord(StrictModel):
    """One candidate sample, whatever its origin. No text, names or file paths."""

    sample_id: Token
    origin: Literal["public", "platform"]
    source_id: Token
    source_version: Token
    audio_sha256: Digest
    transcript_sha256: Digest
    group_keys: tuple[Digest, ...] = Field(min_length=1, max_length=50)
    language: Language
    duration_seconds: float = Field(gt=0, allow_inf_nan=False)
    label_status: Literal["human_verified", "machine_only", "unreviewed"]
    label_evidence_ref: Token | None = None
    rights_status: Literal["approved", "pending", "denied", "revoked"]
    rights_basis: Literal["license", "consent", "unknown"]
    rights_evidence_ref: Token
    train: bool
    evaluate: bool
    reviewed_on: date
    retention_until: date

    def keys(self) -> set[str]:
        return {key_digest("audio", self.audio_sha256), *self.group_keys}


class SnapshotItem(StrictModel):
    record: SourceRecord
    split: Split


class Snapshot(StrictModel):
    schema_version: Literal["training-snapshot-v1"] = "training-snapshot-v1"
    name: Token
    parent_sha256: Digest | None = None
    as_of: date
    seed: Token
    items: tuple[SnapshotItem, ...]
    # Split of every group ever assigned, kept after removals so held-out people stay held out.
    group_splits: dict[Digest, Split]
    excluded: dict[Exclusion, int]
    candidates: int = Field(ge=1)
    candidates_by_language: dict[Language, int]

    @model_validator(mode="after")
    def consistent(self) -> Snapshot:
        ids = [i.record.sample_id for i in self.items]
        if ids != sorted(set(ids)):
            raise ValueError("samples must be unique and sorted")
        if leakage(self.items):
            raise ValueError("a recording, conversation or speaker crosses splits")
        if any(
            self.group_splits.get(key) != item.split
            for item in self.items
            for key in item.record.keys()
        ):
            raise ValueError("group ledger disagrees with the assigned splits")
        return self

    def sha256(self) -> str:
        return digest(self.model_dump(mode="json"))


def leakage(items: Iterable[SnapshotItem]) -> int:
    """Number of recordings, conversations or speakers present in more than one split."""
    seen: dict[str, set[Split]] = defaultdict(set)
    for item in items:
        for key in item.record.keys():
            seen[key].add(item.split)
    return sum(len(splits) > 1 for splits in seen.values())


def exclusion(record: SourceRecord, as_of: date, revoked: set[str]) -> Exclusion | None:
    """The first reason this sample may not be used on that day, or None."""
    if record.sample_id in revoked or record.rights_status == "revoked":
        return "revoked"
    if (
        record.rights_status != "approved"
        or record.rights_basis == "unknown"
        or record.reviewed_on > as_of
    ):
        return "rights_not_approved"
    if not (record.train and record.evaluate):
        return "purpose_not_permitted"
    if record.retention_until < as_of:
        return "retention_expired"
    if record.label_status != "human_verified" or not record.label_evidence_ref:
        return "label_not_verified"
    return None


def build(
    records: Sequence[SourceRecord],
    *,
    name: str,
    as_of: date,
    seed: str,
    revoked: Iterable[str] = (),
    parent: Snapshot | None = None,
) -> Snapshot:
    """Filter by rights, then split. ``parent`` is the previous version of the same dataset."""
    if len({r.sample_id for r in records}) != len(records):
        raise ValueError("duplicate sample IDs")
    if parent and (parent.seed != seed or as_of < parent.as_of):
        raise ValueError("a new version keeps its parent's seed and cannot predate it")
    blocked = set(revoked)
    excluded: Counter[Exclusion] = Counter()
    ledger: dict[str, Split] = dict(parent.group_splits) if parent else {}
    previous = {i.record.sample_id: i for i in parent.items} if parent else {}
    kept: list[SourceRecord] = []
    for record in sorted(records, key=lambda r: r.sample_id):
        reason = exclusion(record, as_of, blocked)
        if reason is None:
            known = previous.get(record.sample_id)
            if known is None:
                if any(ledger.get(key, "train") != "train" for key in record.keys()):
                    reason = "held_out_group"
            elif known.record.keys() != record.keys():
                # Same id, different recording or speakers: never silently re-split.
                raise ValueError("a locked sample changed identity")
        if reason:
            excluded[reason] += 1
        else:
            kept.append(record)
    current = {r.sample_id for r in records}
    excluded["removed_at_source"] = len(set(previous) - current)
    if not kept:
        raise NoPermittedSamplesError(excluded)
    prior: dict[str, Split] = {
        r.sample_id: previous[r.sample_id].split for r in kept if r.sample_id in previous
    }
    assignments = split_components(
        {r.sample_id: sorted(r.keys()) for r in kept}, seed=seed, prior=prior or None
    )
    items = tuple(SnapshotItem(record=r, split=assignments[r.sample_id]) for r in kept)
    for item in items:
        for key in item.record.keys():
            if ledger.setdefault(key, item.split) != item.split:
                raise ValueError("new links bridge previously locked partitions")
    return Snapshot(
        name=name,
        parent_sha256=parent.sha256() if parent else None,
        as_of=as_of,
        seed=seed,
        items=items,
        group_splits=dict(sorted(ledger.items())),
        excluded={reason: excluded[reason] for reason in EXCLUSIONS},
        candidates=len(records),
        candidates_by_language=dict(sorted(Counter(r.language for r in records).items())),
    )


class NoPermittedSamplesError(ValueError):
    """Every candidate was excluded; carries counts only."""

    def __init__(self, excluded: Mapping[Exclusion, int]) -> None:
        self.excluded = {reason: excluded.get(reason, 0) for reason in EXCLUSIONS}
        super().__init__("no sample may be used for training on this date")


class SnapshotNotUsableError(ValueError):
    """Rights or content changed since the snapshot was frozen; carries counts only."""


def assert_usable(
    snapshot: Snapshot,
    *,
    today: date,
    revoked: Iterable[str] = (),
    current: Sequence[SourceRecord] | None = None,
) -> None:
    """Gate to call right before training, because rights can change after a snapshot.

    ``current`` is a fresh read of the source: every sample must still be there, unchanged and
    permitted. Without it only expiry and the revocation list can be checked.
    """
    blocked = set(revoked)
    latest = None if current is None else {r.sample_id: r for r in current}
    problems: Counter[str] = Counter()
    for item in snapshot.items:
        record = item.record
        if latest is not None:
            fresh = latest.get(record.sample_id)
            if fresh is None:
                problems["removed_at_source"] += 1
                continue
            # keys() covers the recording too: a corrected speaker link may mean leakage.
            if (fresh.keys(), fresh.transcript_sha256) != (record.keys(), record.transcript_sha256):
                problems["content_changed"] += 1
                continue
            record = fresh
        reason = exclusion(record, today, blocked)
        if reason:
            problems[reason] += 1
    if problems:
        raise SnapshotNotUsableError(f"snapshot may not be used for training: {dict(problems)}")


def affected(snapshots: Iterable[Snapshot], revoked: Iterable[str]) -> dict[str, int]:
    """Dataset hash -> number of since-revoked samples it contains (models needing review)."""
    blocked = set(revoked)
    counts = {s.sha256(): sum(i.record.sample_id in blocked for i in s.items) for s in snapshots}
    return {sha: count for sha, count in counts.items() if count}


class SplitCount(StrictModel):
    language: Language
    split: Split
    samples: int = Field(ge=0)
    seconds: float = Field(ge=0)


class Card(StrictModel):
    """Aggregate description that is safe to commit and show: no sample or group identifiers."""

    # FastAPI validates parsed JSON, where dates are strings; extra fields stay forbidden.
    model_config = ConfigDict(strict=False)

    schema_version: Literal["dataset-card-v1"] = "dataset-card-v1"
    name: Token
    dataset_sha256: Digest
    parent_sha256: Digest | None
    as_of: date
    valid_until: date
    origins: dict[Literal["public", "platform"], int]
    rights_bases: dict[Literal["license", "consent", "unknown"], int]
    candidates: int = Field(ge=1)
    candidates_by_language: dict[Language, int]
    included: int = Field(ge=1)
    excluded: dict[Exclusion, int]
    counts: tuple[SplitCount, ...]
    leakage_count: int = Field(ge=0)

    @model_validator(mode="after")
    def adds_up(self) -> Card:
        source_excluded = sum(n for k, n in self.excluded.items() if k != "removed_at_source")
        if (
            self.included + source_excluded != self.candidates
            or sum(c.samples for c in self.counts) != self.included
            or sum(self.origins.values()) != self.included
            or sum(self.rights_bases.values()) != self.included
            or sum(self.candidates_by_language.values()) != self.candidates
        ):
            raise ValueError("dataset card counts are inconsistent")
        return self


def card(snapshot: Snapshot) -> Card:
    groups: dict[tuple[str, Split], list[float]] = defaultdict(list)
    for item in snapshot.items:
        groups[(item.record.language, item.split)].append(item.record.duration_seconds)
    return Card(
        name=snapshot.name,
        dataset_sha256=snapshot.sha256(),
        parent_sha256=snapshot.parent_sha256,
        as_of=snapshot.as_of,
        valid_until=min(i.record.retention_until for i in snapshot.items),
        origins=dict(sorted(Counter(i.record.origin for i in snapshot.items).items())),
        rights_bases=dict(sorted(Counter(i.record.rights_basis for i in snapshot.items).items())),
        candidates=snapshot.candidates,
        candidates_by_language=snapshot.candidates_by_language,
        included=len(snapshot.items),
        excluded=snapshot.excluded,
        counts=tuple(
            SplitCount(
                language=language, split=split, samples=len(seconds), seconds=round(sum(seconds), 3)
            )
            for (language, split), seconds in sorted(groups.items())
        ),
        leakage_count=leakage(snapshot.items),
    )


def from_manifest(manifest: Manifest, transcripts: Mapping[str, str]) -> list[SourceRecord]:
    """Adapt a reviewed public-corpus manifest (STEP_12). ``transcripts``: sample id -> text."""
    return [
        SourceRecord(
            sample_id=r.sample_id,
            origin="public",
            source_id=r.source_id,
            source_version=r.source_version,
            audio_sha256=r.audio_sha256,
            transcript_sha256=hashlib.sha256(transcripts[r.sample_id].encode()).hexdigest(),
            group_keys=tuple(
                sorted(
                    {
                        key_digest("conversation", r.conversation_id),
                        *(key_digest("speaker", s) for s in r.speaker_ids),
                    }
                )
            ),
            language=r.languages[0],
            duration_seconds=r.duration_seconds,
            label_status=r.label_status,
            label_evidence_ref=r.label_evidence_ref,
            rights_status=r.rights.status,
            rights_basis=r.rights.basis,
            rights_evidence_ref=r.rights.evidence_ref,
            train=r.rights.train,
            evaluate=r.rights.evaluate,
            reviewed_on=r.rights.reviewed_on,
            retention_until=r.rights.retention_until,
        )
        for r in manifest.records
    ]
