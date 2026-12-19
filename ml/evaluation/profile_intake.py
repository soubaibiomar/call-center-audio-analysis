"""Where does intake spend its 1.2-1.6 s per clip? (STEP_43)

python -m ml.evaluation.profile_intake --clip a.wav [--clip b.wav] --repeats 5 --out profile.json

Runs the real ``run_intake`` on synthetic clips, times every call and records the functions
with the most cumulative time (cProfile). Only timings and function names are written.
"""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import pstats
import time
from pathlib import Path
from typing import Any

from src.agents.intake import run_intake
from src.graph.state import AudioInput


def nearest_rank(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, -(-int(q * len(ordered) * 100) // 100) - 1))]


def profile(clips: list[Path], repeats: int, top: int = 12) -> dict[str, Any]:
    timings: dict[str, list[float]] = {}
    profiler = cProfile.Profile()
    for clip in clips:
        data = clip.read_bytes()
        audio = AudioInput(audio_data=data, filename=clip.name)
        run_intake(audio)  # warm-up: imports and first-use caches are not intake work
        for _ in range(repeats):
            started = time.perf_counter()
            profiler.enable()
            result = run_intake(audio)
            profiler.disable()
            timings.setdefault(clip.name, []).append((time.perf_counter() - started) * 1000)
            if not result.validation_passed:
                raise SystemExit(f"{clip.name}: intake refused the clip")
    stats = pstats.Stats(profiler)
    rows = []
    for (file, line, name), (_, calls, _total, cumulative, _) in stats.stats.items():  # type: ignore[attr-defined]
        rows.append(
            {
                "function": f"{Path(file).name}:{line}:{name}",
                "calls": calls,
                "cumulative_ms": round(cumulative * 1000, 1),
            }
        )
    rows.sort(key=lambda r: -r["cumulative_ms"])
    calls_total = repeats * len(clips)
    return {
        "clips": {
            name: {
                "sha256": hashlib.sha256(
                    Path(next(c for c in clips if c.name == name)).read_bytes()
                ).hexdigest(),
                "runs": len(values),
                "p50_ms": round(nearest_rank(values, 0.5), 1),
                "p95_ms": round(nearest_rank(values, 0.95), 1),
                "max_ms": round(max(values), 1),
            }
            for name, values in timings.items()
        },
        "profiled_calls": calls_total,
        "top_cumulative": [
            r | {"per_call_ms": round(r["cumulative_ms"] / calls_total, 1)} for r in rows[:top]
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clip", type=Path, action="append", required=True)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = profile(args.clip, args.repeats)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(json.dumps(report, indent=2).encode())
    print(json.dumps(report["clips"]), "\n", json.dumps(report["top_cumulative"][:8], indent=1))


if __name__ == "__main__":
    main()
