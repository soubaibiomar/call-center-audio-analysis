"""Pass/fail criteria for an ASR candidate (STEP_36). Anything not measured is a failure."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field

from ml.registry.entry import RegistryEntry
from ml.training.summary import TrainingSummary
from src.datasets.manifest import Digest, Language, StrictModel


class GatePolicy(StrictModel):
    """Fixed before a candidate is scored, so limits cannot be fitted to a result."""

    model_config = ConfigDict(strict=False)

    schema_version: Literal["asr-gates-v1"]
    min_reference_words: int = Field(ge=1)
    max_word_error_regression: int = Field(ge=0)
    required_languages: tuple[Language, ...] = Field(min_length=1)
    max_latency_ratio: float = Field(gt=0)
    max_p95_real_time_factor: float = Field(gt=0)
    max_peak_vram_mib: int = Field(ge=1)
    min_serving_clips: int = Field(ge=1)


class ServingMeasurement(StrictModel):
    """One model loaded from its stored files and run on real clips."""

    model_config = ConfigDict(strict=False)

    model_sha256: Digest
    clips: int = Field(ge=1)
    errors: int = Field(ge=0)
    load_seconds: float = Field(ge=0)
    p50_seconds: float = Field(ge=0)
    p95_seconds: float = Field(ge=0)
    p95_real_time_factor: float = Field(ge=0)
    peak_vram_mib: int | None = Field(default=None, ge=0)
    device: str = Field(max_length=100)


class ServingCheck(StrictModel):
    model_config = ConfigDict(strict=False)

    schema_version: Literal["serving-check-v1"] = "serving-check-v1"
    baseline: ServingMeasurement
    candidate: ServingMeasurement


GateStatus = Literal["passed", "failed", "not_measured"]


class Gate(StrictModel):
    model_config = ConfigDict(strict=False)

    name: Literal[
        "artifact_integrity",
        "test_improvement",
        "no_slice_regression",
        "language_coverage",
        "sufficient_evidence",
        "serving_health",
        "latency",
        "gpu_memory",
    ]
    status: GateStatus
    measured: str = Field(max_length=300)
    required: str = Field(max_length=300)


class GateReport(StrictModel):
    model_config = ConfigDict(strict=False)

    schema_version: Literal["gate-report-v1"] = "gate-report-v1"
    model_sha256: Digest
    gates: tuple[Gate, ...] = Field(min_length=8, max_length=8)

    @property
    def passed(self) -> bool:
        return all(g.status == "passed" for g in self.gates)


def load_policy(path: Path = Path("configs/registry/asr-gates.json")) -> GatePolicy:
    return GatePolicy.model_validate_json(path.read_bytes())


def evaluate(
    summary: TrainingSummary,
    entry: RegistryEntry | None,
    serving: ServingCheck | None,
    policy: GatePolicy,
) -> GateReport:
    def gate(name: str, ok: bool | None, measured: str, required: str) -> Gate:
        status = "not_measured" if ok is None else "passed" if ok else "failed"
        return Gate(name=name, status=status, measured=measured, required=required)  # type: ignore[arg-type]

    test = next(s for s in summary.slices if s.slice == summary.test_slice)
    change = test.candidate_word_errors - test.baseline_word_errors
    regressions = [
        f"{s.slice} +{s.candidate_word_errors - s.baseline_word_errors}"
        for s in summary.slices
        if s.candidate_word_errors - s.baseline_word_errors > policy.max_word_error_regression
    ]
    missing = sorted(set(policy.required_languages) - {s.language for s in summary.slices})
    gates = [
        gate(
            "artifact_integrity",
            None if entry is None else entry.model_sha256 == summary.model_sha256,
            "no registry entry" if entry is None else f"stored weights {entry.model_sha256[:12]}",
            f"evaluated weights {summary.model_sha256[:12]}",
        ),
        gate(
            "test_improvement",
            change < 0,
            f"{change:+d} word errors on {test.reference_words} words",
            "fewer word errors than the current model on the locked test",
        ),
        gate(
            "no_slice_regression",
            not regressions,
            ", ".join(regressions)[:300] or "no slice got worse",
            f"at most {policy.max_word_error_regression} extra word errors on every slice",
        ),
        gate(
            "language_coverage",
            None if missing else True,
            f"no result for {', '.join(missing)}" if missing else "every language measured",
            f"results for {', '.join(policy.required_languages)}",
        ),
        gate(
            "sufficient_evidence",
            test.reference_words >= policy.min_reference_words,
            f"{test.reference_words} reference words",
            f"at least {policy.min_reference_words} reference words",
        ),
    ]
    if serving is None or serving.candidate.model_sha256 != summary.model_sha256:
        reason = "not run" if serving is None else "measured on other weights"
        needs = ("loads and runs without error", "latency limits", "GPU memory limit")
        for name, required in zip(("serving_health", "latency", "gpu_memory"), needs, strict=True):
            gates.append(gate(name, None, reason, required))
        return GateReport(model_sha256=summary.model_sha256, gates=tuple(gates))

    new, old = serving.candidate, serving.baseline
    enough = new.clips >= policy.min_serving_clips
    ratio = new.p95_seconds / old.p95_seconds if old.p95_seconds else None
    gates += [
        gate(
            "serving_health",
            enough and new.errors == 0,
            f"{new.errors} errors on {new.clips} clips",
            f"0 errors on at least {policy.min_serving_clips} clips",
        ),
        gate(
            "latency",
            None
            if ratio is None
            else ratio <= policy.max_latency_ratio
            and new.p95_real_time_factor <= policy.max_p95_real_time_factor,
            f"p95 {new.p95_seconds:.2f} s, ratio "
            f"{'unknown' if ratio is None else f'{ratio:.2f}'}, "
            f"real-time factor {new.p95_real_time_factor:.2f}",
            f"ratio at most {policy.max_latency_ratio}, "
            f"real-time factor at most {policy.max_p95_real_time_factor}",
        ),
        gate(
            "gpu_memory",
            None if new.peak_vram_mib is None else new.peak_vram_mib <= policy.max_peak_vram_mib,
            "no GPU" if new.peak_vram_mib is None else f"{new.peak_vram_mib} MiB",
            f"at most {policy.max_peak_vram_mib} MiB",
        ),
    ]
    return GateReport(model_sha256=summary.model_sha256, gates=tuple(gates))
