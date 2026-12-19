"""Time the start-up of the isolated audio decoder process (STEP_43).

python -m scripts.measure_decoder_startup > docs/reports/benchmarks/intake-startup.json
"""

import json
import subprocess
import sys
import time


def startup(code: str, runs: int = 7) -> dict[str, float | int]:
    """Wall-clock milliseconds to start Python, run ``code`` and exit."""
    times = []
    for _ in range(runs):
        started = time.perf_counter()
        subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
        times.append((time.perf_counter() - started) * 1000)
    times.sort()
    return {"p50_ms": round(times[runs // 2], 1), "max_ms": round(times[-1], 1), "runs": runs}


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "python_empty": startup("pass"),
                "python_import_probe_module": startup("import src.utils.audio_probe"),
                "python_import_av": startup("import av"),
            }
        )
    )
