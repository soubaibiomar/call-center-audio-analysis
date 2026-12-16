"""Synthetic dataset metadata for the DVC pipeline and tests. No audio, text or people."""

from __future__ import annotations

import hashlib
from datetime import date

from ml.datasets.snapshot import SourceRecord, key_digest

LANGUAGES = ("fr", "fr", "en", "en", "ar-MA")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def synthetic_records(size: int = 60) -> list[SourceRecord]:
    """Deterministic records: every third pair shares a speaker; some lack usable rights."""
    records = []
    for i in range(size):
        speaker = f"speaker{i - 1 if i % 3 == 1 else i}"
        problem = {7: "pending", 13: "purpose", 19: "expired", 23: "machine"}.get(i % 25)
        records.append(
            SourceRecord(
                sample_id=f"synthetic-{i:03d}",
                origin="platform" if i % 2 else "public",
                source_id="synthetic-fixture",
                source_version="v1",
                audio_sha256=_sha(f"synthetic-audio-{i}"),
                transcript_sha256=_sha(f"synthetic-transcript-{i}"),
                group_keys=tuple(
                    sorted({key_digest("conversation", f"call{i}"), key_digest("speaker", speaker)})
                ),
                language=LANGUAGES[i % len(LANGUAGES)],
                duration_seconds=5.0 + i % 7,
                label_status="machine_only" if problem == "machine" else "human_verified",
                label_evidence_ref=f"synthetic-label-{i}",
                rights_status="pending" if problem == "pending" else "approved",
                rights_basis="consent" if i % 2 else "license",
                rights_evidence_ref=f"synthetic-rights-{i}",
                train=problem != "purpose",
                evaluate=True,
                reviewed_on=date(2026, 1, 1),
                retention_until=date(2026, 6, 1) if problem == "expired" else date(2027, 12, 31),
            )
        )
    return records
