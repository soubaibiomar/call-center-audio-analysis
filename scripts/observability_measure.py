"""Run the real analysis graph on local clips and report content-free stage timings (STEP_39).

Every clip runs inside its own correlation ID. The output lists per-stage and per-node
percentiles, the share of runs that failed, GPU readings sampled during the run, and a check
that no transcript text from the results appears in the exported spans.
"""

from __future__ import annotations

import argparse
import json
import platform
from datetime import datetime
from pathlib import Path
from typing import Any

from services.observability.tracing import STORE, correlation, span
from services.streaming.telemetry import GpuSampler, nearest_rank


def summarize(values: list[float]) -> dict[str, Any]:
    return {
        "count": len(values),
        "p50_ms": round(nearest_rank(values, 50) or 0, 1) if values else None,
        "p95_ms": round(nearest_rank(values, 95) or 0, 1) if values else None,
        "max_ms": round(max(values), 1) if values else None,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips", type=Path, nargs="+", required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    from src.graph.state import AudioInput
    from src.graph.workflow import compile_workflow
    from src.utils.config import load_config

    workflow = compile_workflow(load_config())
    outcomes: list[str] = []
    texts: list[str] = []
    with GpuSampler(interval=0.25) as gpu:
        for _ in range(args.repeat):
            for clip in args.clips:
                data = clip.read_bytes()
                with correlation(), span("request", "measure") as extra:
                    result = workflow.invoke(
                        {"audio_input": AudioInput(audio_data=data, filename=clip.name,
                                                   timestamp=datetime.now())}
                    )  # fmt: skip
                    status = str(result.get("status", "unknown"))
                    extra["outcome"] = status
                outcomes.append(status)
                transcription = result.get("transcription")
                for segment in getattr(transcription, "segments", None) or []:
                    if len(segment.text.strip()) >= 6:
                        texts.append(segment.text.strip())
    spans = STORE.spans()
    exported = json.dumps([s.__dict__ for s in spans], default=str)
    by_stage: dict[str, list[float]] = {}
    by_node: dict[str, list[float]] = {}
    node_errors: dict[str, int] = {}
    for item in spans:
        by_stage.setdefault(item.stage, []).append(item.duration_ms)
        if item.name != "measure":
            by_node.setdefault(item.name, []).append(item.duration_ms)
            node_errors[item.name] = node_errors.get(item.name, 0) + (item.status == "error")
    report = {
        "clips": [c.name for c in args.clips],
        "runs": len(outcomes),
        "outcomes": {o: outcomes.count(o) for o in sorted(set(outcomes))},
        "failed_share": round(outcomes.count("failed") / len(outcomes), 4) if outcomes else None,
        "run_ms": summarize([s.duration_ms for s in spans if s.name == "measure"]),
        "stages": {k: summarize(v) for k, v in sorted(by_stage.items())},
        "nodes": {k: summarize(v) | {"errors": node_errors[k]} for k, v in sorted(by_node.items())},
        "gpu": gpu.summary(),
        "traces": len({s.correlation_id for s in spans}),
        "transcript_segments_checked": len(texts),
        "transcript_text_in_spans": sum(1 for t in texts if t in exported),
        "python": platform.python_version(),
    }
    STORE.export_jsonl(args.output.with_suffix(".spans.jsonl"))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
