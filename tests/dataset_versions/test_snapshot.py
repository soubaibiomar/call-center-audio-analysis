"""Snapshot rules on synthetic metadata: rights, split stability, leakage and revocation."""

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from ml.datasets.fixture import synthetic_records
from ml.datasets.snapshot import (
    Card,
    NoPermittedSamplesError,
    Snapshot,
    SnapshotNotUsableError,
    affected,
    assert_usable,
    build,
    card,
    key_digest,
    leakage,
)

TODAY = date(2026, 12, 16)


def made(records=None, **options):
    defaults = {"name": "demo", "as_of": TODAY, "seed": "s1"}
    return build(synthetic_records() if records is None else records, **(defaults | options))


def splits(snapshot):
    return {i.record.sample_id: i.split for i in snapshot.items}


def good(index):
    """A fully permitted record with its own recording, conversation and speaker."""
    base = synthetic_records(1)[0]
    return base.model_copy(
        update={
            "sample_id": f"good-{index:03d}",
            "audio_sha256": key_digest("test-audio", str(index)),
            "group_keys": (key_digest("speaker", f"good{index}"),),
        }
    )


def test_hash_is_reproducible_and_covers_every_field():
    first = made()
    assert first.sha256() == made(list(reversed(synthetic_records()))).sha256()
    changed = synthetic_records()
    changed[0] = changed[0].model_copy(update={"transcript_sha256": "f" * 64})
    assert made(changed).sha256() != first.sha256()
    assert Snapshot.model_validate_json(first.model_dump_json()).sha256() == first.sha256()


def test_only_permitted_verified_samples_enter_and_every_exclusion_is_counted():
    snapshot = made()
    assert snapshot.excluded == {
        "rights_not_approved": 3,
        "purpose_not_permitted": 2,
        "retention_expired": 2,
        "revoked": 0,
        "label_not_verified": 2,
        "held_out_group": 0,
        "removed_at_source": 0,
    }
    assert len(snapshot.items) == 51 and set(splits(snapshot).values()) == {
        "train",
        "validation",
        "test",
    }


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"rights_status": "pending"}, "rights_not_approved"),
        ({"rights_status": "denied"}, "rights_not_approved"),
        ({"rights_status": "revoked"}, "revoked"),
        ({"rights_basis": "unknown"}, "rights_not_approved"),
        ({"reviewed_on": TODAY + timedelta(days=1)}, "rights_not_approved"),
        ({"train": False}, "purpose_not_permitted"),
        ({"evaluate": False}, "purpose_not_permitted"),
        ({"retention_until": TODAY - timedelta(days=1)}, "retention_expired"),
        ({"label_status": "machine_only"}, "label_not_verified"),
        ({"label_evidence_ref": None}, "label_not_verified"),
    ],
)
def test_each_missing_right_excludes_the_sample(patch, reason):
    records = [good(i) for i in range(12)]
    records[4] = records[4].model_copy(update=patch)
    snapshot = made(records)
    assert "good-004" not in splits(snapshot) and snapshot.excluded[reason] == 1


def test_nothing_is_built_when_no_sample_is_permitted():
    records = [good(i).model_copy(update={"retention_until": date(2026, 11, 28)}) for i in range(5)]
    with pytest.raises(NoPermittedSamplesError) as caught:
        made(records)
    assert caught.value.excluded["retention_expired"] == 5


def test_shared_recordings_conversations_and_speakers_never_cross_splits():
    snapshot = made()
    assert leakage(snapshot.items) == 0
    # Force one half of a speaker pair into another split: the leak is counted and refused.
    by_key = {}
    for item in snapshot.items:
        for key in item.record.keys():
            by_key.setdefault(key, []).append(item)
    pair = next(items for items in by_key.values() if len(items) > 1)
    moved = [
        i.model_copy(update={"split": "test" if i.split != "test" else "train"})
        if i is pair[0]
        else i
        for i in snapshot.items
    ]
    assert leakage(moved) == 1
    with pytest.raises(ValidationError, match="crosses splits"):
        Snapshot.model_validate(dict(snapshot) | {"items": tuple(moved)})


def test_revocation_removes_samples_and_keeps_every_other_split():
    first = made()
    revoked = ["synthetic-001", "synthetic-002", "synthetic-010"]
    second = made(parent=first, revoked=revoked, as_of=TODAY + timedelta(days=1))
    before, after = splits(first), splits(second)
    assert set(before) - set(after) == set(revoked) and second.excluded["revoked"] == 3
    assert all(before[k] == v for k, v in after.items())
    assert second.parent_sha256 == first.sha256() != second.sha256()
    assert affected([first, second], revoked) == {first.sha256(): 3}


def test_held_out_groups_stay_held_out_even_after_removal():
    records = [good(i) for i in range(20)]
    first = made(records)
    held = next(i.record for i in first.items if i.split == "test")
    remaining = [r for r in records if r.sample_id != held.sample_id]
    newcomer = good(99).model_copy(update={"group_keys": held.group_keys})
    try:
        second = made([*remaining, newcomer], parent=first)
    except ValueError as error:  # one test component only: refusing is also safe
        assert "train, validation, and test" in str(error)
        first = made(records := [good(i) for i in range(40)])
        held = next(i.record for i in first.items if i.split == "test")
        newcomer = good(99).model_copy(update={"group_keys": held.group_keys})
        remaining = [r for r in records if r.sample_id != held.sample_id]
        second = made([*remaining, newcomer], parent=first)
    assert "good-099" not in splits(second)
    assert second.excluded["held_out_group"] == 1 and second.excluded["removed_at_source"] == 1
    unrelated = made([*records, good(100)], parent=first)
    assert splits(unrelated)["good-100"] == "train"


def test_lineage_rules():
    first = made()
    with pytest.raises(ValueError, match="parent's seed"):
        made(parent=first, seed="other")
    with pytest.raises(ValueError, match="predate"):
        made(parent=first, as_of=TODAY - timedelta(days=1))
    changed = synthetic_records()
    changed[0] = changed[0].model_copy(update={"audio_sha256": "e" * 64})
    with pytest.raises(ValueError, match="changed identity"):
        made(changed, parent=first)
    with pytest.raises(ValueError, match="duplicate sample"):
        made([good(1), good(1)])


def test_training_gate_rechecks_rights_on_the_day():
    records = synthetic_records()
    snapshot = made(records)
    assert_usable(snapshot, today=TODAY, current=records)
    with pytest.raises(SnapshotNotUsableError, match="'revoked': 1"):
        assert_usable(snapshot, today=TODAY, revoked=["synthetic-000"])
    with pytest.raises(SnapshotNotUsableError, match="retention_expired"):
        assert_usable(snapshot, today=date(2028, 1, 1))
    with pytest.raises(SnapshotNotUsableError, match="'removed_at_source': 1"):
        assert_usable(snapshot, today=TODAY, current=records[1:])
    for change in (
        {"transcript_sha256": "d" * 64},
        {"audio_sha256": "d" * 64},
        {"group_keys": (*records[0].group_keys, "d" * 64)},  # a newly found speaker link
    ):
        edited = [records[0].model_copy(update=change), *records[1:]]
        with pytest.raises(SnapshotNotUsableError, match="'content_changed': 1"):
            assert_usable(snapshot, today=TODAY, current=edited)


def test_card_is_aggregate_only_and_must_add_up():
    snapshot = made()
    public = card(snapshot)
    raw = public.model_dump_json()
    for item in snapshot.items:
        assert item.record.sample_id not in raw and item.record.audio_sha256 not in raw
    assert public.included == sum(c.samples for c in public.counts) == 51
    assert public.candidates_by_language == {"ar-MA": 12, "en": 24, "fr": 24}
    with pytest.raises(ValidationError, match="inconsistent"):
        Card.model_validate_json(raw.replace('"included":51', '"included":52'))
