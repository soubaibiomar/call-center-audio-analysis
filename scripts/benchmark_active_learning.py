"""Active learning vs random sampling on a synthetic, labelled call pool (STEP_32).

Run:  python -m scripts.benchmark_active_learning --output <json> [--random-runs 200]

Every synthetic call has a known number of ASR word errors, so a selection can be scored by
how many distinct errors a reviewer would correct per reviewer hour (errors exposed / hour).
That is a PROXY for "WER gain per labelled hour": no model is fine-tuned here, so no WER gain
is measured. Two scenarios bound the result:

* ``informative``: ASR confidence tracks the true error rate and a second ASR hypothesis is
  independent, the favourable case;
* ``uninformative``: confidence is unrelated to errors and the second hypothesis is derived
  from the first, the case where uncertainty sampling should not beat random.

Selections compared at the same reviewer-hour budget: the proposed ranking, the proposed
ranking without the language signal (ablation), top-uncertainty only (no diversity,
de-duplication or caps), and random sampling over permitted calls (mean and 2.5-97.5
percentile over seeded runs). No real calls, people or model weights are involved.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import UTC, datetime
from pathlib import Path

from ml.active_learning.simulation import compare


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--budget-hours", type=float, default=8.0)
    parser.add_argument("--random-runs", type=int, default=200)
    parser.add_argument("--size", type=int, default=400)
    parser.add_argument("--seed", type=int, default=32)
    args = parser.parse_args()
    started = time.perf_counter()
    results = {
        scenario: compare(
            scenario,
            budget_hours=args.budget_hours,
            random_runs=args.random_runs,
            seed=args.seed,
            size=args.size,
        )
        for scenario in ("informative", "uninformative")
    }
    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "elapsed_seconds": round(time.perf_counter() - started, 2),
        "metric_note": (
            "errors_per_reviewer_hour is a proxy for WER gain per labelled hour; "
            "reviewer time is an assumption (review minutes per audio minute)"
        ),
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for scenario, result in results.items():
        proposed, rand = result["proposed"], result["random"]
        print(
            f"{scenario}: proposed {proposed['errors_per_reviewer_hour']:.1f} err/h, "
            f"random {rand['errors_per_reviewer_hour']['mean']:.1f} "
            f"[{rand['errors_per_reviewer_hour']['p2_5']:.1f}, "
            f"{rand['errors_per_reviewer_hour']['p97_5']:.1f}], "
            f"uncertainty-only {result['uncertainty_only']['errors_per_reviewer_hour']:.1f}"
        )


if __name__ == "__main__":
    main()
