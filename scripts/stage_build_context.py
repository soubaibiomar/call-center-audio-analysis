"""Copy the build inputs to a plain folder so Docker can read them (STEP_41).

Files in a OneDrive-synced folder carry a reparse-point attribute that Docker BuildKit on
Windows sometimes refuses ("invalid file request"). This copies exactly the files git tracks
or would track (``git ls-files --cached --others --exclude-standard``), which also keeps
ignored local data, keys and models out of the build. Then build with
``PROJECT28_BUILD_CONTEXT=<folder> docker compose build``.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path


def stage(target: Path) -> int:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    if target.exists():
        shutil.rmtree(target)
    count = 0
    for name in filter(None, listed.split("\0")):
        source = Path(name)
        if not source.is_file():  # deleted in the working tree
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())  # plain file, no reparse attribute
        count += 1
    return count


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    args = parser.parse_args(argv)
    print(f"staged {stage(args.target)} files in {args.target}")


if __name__ == "__main__":
    main()
