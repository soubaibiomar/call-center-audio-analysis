"""Build, check and trace dataset snapshots. Prints hashes and counts, never sample details.

python -m ml.datasets fixture --out records.json
python -m ml.datasets build --source records.json --name demo --seed s1 --as-of 2026-12-16 \\
    --out <private dir> --card <aggregate json> [--parent <dir>] [--revoked ids.txt]
python -m ml.datasets verify <dir> --today 2026-12-16 [--revoked ids.txt] [--source records.json]
python -m ml.datasets impact --revoked ids.txt <dir> [<dir> ...]
python -m ml.datasets import-public --manifest m.json --index source-index.json --out records.json
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from ml.datasets.fixture import synthetic_records
from ml.datasets.snapshot import (
    NoPermittedSamplesError,
    SourceRecord,
    affected,
    assert_usable,
    build,
    card,
    from_manifest,
)
from src.datasets.manifest import Manifest

RECORDS = TypeAdapter(list[SourceRecord])


def _ids(path: Path | None) -> list[str]:
    return path.read_text(encoding="utf-8").split() if path else []


def _records(path: Path) -> list[SourceRecord]:
    """A plain list, or the platform's ``GET /training-records`` response."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if data.get("truncated") is not False:
            raise ValueError("the platform export is incomplete")
        data = data.get("records")
    return RECORDS.validate_json(json.dumps(data))


def _write(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw.rstrip(b"\n") + b"\n")


def run(args: argparse.Namespace) -> None:
    from ml.datasets import store  # needs PyArrow, which only the dataset image installs

    if args.command == "build":
        records = _records(args.source)
        snapshot = build(
            records,
            name=args.name,
            as_of=args.as_of,
            seed=args.seed,
            revoked=_ids(args.revoked),
            parent=store.load(args.parent) if args.parent else None,
        )
        store.save(snapshot, args.out)
        summary = card(snapshot)
        _write(args.card, summary.model_dump_json(indent=2).encode())
        print(f"dataset_sha256={summary.dataset_sha256} included={summary.included}")
    elif args.command == "verify":
        snapshot = store.load(args.snapshot)
        assert_usable(
            snapshot,
            today=args.today,
            revoked=_ids(args.revoked),
            current=_records(args.source) if args.source else None,
        )
        print(f"usable dataset_sha256={snapshot.sha256()}")
    else:
        result = affected([store.load(d) for d in args.snapshots], _ids(args.revoked))
        print(json.dumps(result, sort_keys=True))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    fixture = commands.add_parser("fixture")
    fixture.add_argument("--out", type=Path, required=True)
    public = commands.add_parser("import-public")
    public.add_argument("--manifest", type=Path, required=True)
    public.add_argument("--index", type=Path, required=True)
    public.add_argument("--out", type=Path, required=True)
    make = commands.add_parser("build")
    make.add_argument("--source", type=Path, required=True)
    make.add_argument("--name", required=True)
    make.add_argument("--seed", required=True)
    make.add_argument("--as-of", type=date.fromisoformat, required=True)
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--card", type=Path, required=True)
    make.add_argument("--parent", type=Path)
    make.add_argument("--revoked", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("snapshot", type=Path)
    verify.add_argument("--today", type=date.fromisoformat, required=True)
    verify.add_argument("--revoked", type=Path)
    verify.add_argument("--source", type=Path)
    impact = commands.add_parser("impact")
    impact.add_argument("--revoked", type=Path, required=True)
    impact.add_argument("snapshots", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.command == "fixture":
            _write(args.out, RECORDS.dump_json(synthetic_records(), indent=2))
        elif args.command == "import-public":
            manifest = Manifest.model_validate_json(args.manifest.read_bytes())
            texts = {
                row["sample_id"]: row["reference_text"]
                for row in json.loads(args.index.read_text(encoding="utf-8"))
            }
            _write(args.out, RECORDS.dump_json(from_manifest(manifest, texts), indent=2))
        else:
            run(args)
    except NoPermittedSamplesError as exc:
        raise SystemExit(f"Refused: {exc}; excluded={json.dumps(exc.excluded)}") from None
    except ValidationError:
        # Pydantic messages can echo rejected, potentially sensitive input values.
        raise SystemExit("Refused: invalid records; inspect the private inputs.") from None
    except KeyError:
        raise SystemExit("Refused: a manifest sample has no transcript.") from None
    except (ValueError, FileExistsError) as exc:
        raise SystemExit(f"Refused: {exc}") from None


if __name__ == "__main__":
    main()
