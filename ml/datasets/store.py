"""Private on-disk form of a snapshot: a Parquet table plus a small JSON header.

Both files go under the Git-ignored ``data/datasets`` tree and are versioned by DVC. The header
records the dataset hash; loading recomputes it, so an edited file is refused.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from ml.datasets.snapshot import Snapshot

TABLE = "samples.parquet"
HEADER = "snapshot.json"
_TEXT = (
    "sample_id origin source_id source_version audio_sha256 transcript_sha256 language "
    "label_status label_evidence_ref rights_status rights_basis rights_evidence_ref "
    "reviewed_on retention_until"
).split()
SCHEMA = pa.schema(
    [
        *(pa.field(name, pa.string(), nullable=name == "label_evidence_ref") for name in _TEXT),
        pa.field("group_keys", pa.list_(pa.string()), nullable=False),
        pa.field("duration_seconds", pa.float64(), nullable=False),
        pa.field("train", pa.bool_(), nullable=False),
        pa.field("evaluate", pa.bool_(), nullable=False),
        pa.field("split", pa.string(), nullable=False),
    ]
)


def save(snapshot: Snapshot, directory: Path) -> None:
    """Write a new version. Existing versions are never overwritten."""
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise FileExistsError("a snapshot version is immutable; choose a new directory")
    data: dict[str, Any] = snapshot.model_dump(mode="json")
    rows = [item["record"] | {"split": item["split"]} for item in data.pop("items")]
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), directory / TABLE, compression="zstd")
    header = {"dataset_sha256": snapshot.sha256(), **data}
    (directory / HEADER).write_text(
        json.dumps(header, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


def load(directory: Path) -> Snapshot:
    header = json.loads((directory / HEADER).read_text(encoding="utf-8"))
    expected = header.pop("dataset_sha256")
    table = pq.read_table(directory / TABLE)
    if not table.schema.equals(SCHEMA):
        raise ValueError("unexpected snapshot columns")
    rows = table.to_pylist()
    header["items"] = [{"split": row.pop("split"), "record": row} for row in rows]
    snapshot = Snapshot.model_validate_json(json.dumps(header))
    if snapshot.sha256() != expected:
        raise ValueError("dataset hash mismatch: the snapshot was modified")
    return snapshot
