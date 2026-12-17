"""Compare a fine-tuned ASR candidate with its baseline on a frozen test set (STEP_34).

python -m ml.evaluation.evaluate_asr --baseline DIR --candidate DIR --snapshot DIR \\
    --source records.json --audio DIR [--replay manifest.json] --out evaluation.json

Both models see the same clips with the same decoding. The report holds error counts per
slice, never reference text or predictions. It advises; it cannot promote a model (STEP_36).
"""

from __future__ import annotations

import argparse
import json
import time
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Literal

import torch
from pydantic import Field

from ml.training.clips import SAMPLE_RATE, Clip, permitted_snapshot, replay_clips, snapshot_clips
from ml.training.train_asr import MIB, file_sha256, load_checkpoint
from src.datasets.asr_benchmark import edit_distance, normalize
from src.datasets.manifest import StrictModel

# Fewer reference words than this cannot support a claim about quality, whatever the result.
MINIMUM_REFERENCE_WORDS = 1000


class SliceResult(StrictModel):
    slice: str
    language: str
    clips: int = Field(ge=1)
    audio_seconds: float = Field(gt=0)
    reference_words: int = Field(gt=0)
    word_errors: int = Field(ge=0)
    reference_chars: int = Field(gt=0)
    char_errors: int = Field(ge=0)
    strict_word_errors: int = Field(ge=0)
    strict_reference_words: int = Field(gt=0)

    @property
    def wer(self) -> float:
        return self.word_errors / self.reference_words


def plain(text: str) -> str:
    """Case and punctuation removed, accented letters kept: spoken words, not typography."""
    kept = []
    for char in unicodedata.normalize("NFKC", text).casefold():
        if char.isalnum():
            kept.append(char)
        elif not unicodedata.category(char).startswith("M"):  # Arabic vowel marks vanish
            kept.append(" ")
    return " ".join("".join(kept).split())


def score(pairs: list[tuple[Clip, str]]) -> list[SliceResult]:
    results = []
    for name in sorted({clip.slice for clip, _ in pairs}):
        group = [(clip, hypothesis) for clip, hypothesis in pairs if clip.slice == name]
        texts = [(plain(c.text), plain(h)) for c, h in group]
        strict = [(normalize(c.text).split(), normalize(h).split()) for c, h in group]
        results.append(
            SliceResult(
                slice=name,
                language=group[0][0].language,
                clips=len(group),
                audio_seconds=round(sum(c.seconds for c, _ in group), 3),
                reference_words=sum(len(r.split()) for r, _ in texts),
                word_errors=sum(edit_distance(r.split(), h.split()) for r, h in texts),
                reference_chars=sum(len(r) for r, _ in texts),
                char_errors=sum(edit_distance(list(r), list(h)) for r, h in texts),
                strict_reference_words=sum(len(r) for r, _ in strict),
                strict_word_errors=sum(edit_distance(r, h) for r, h in strict),
            )
        )
    return results


def transcribe(directory: Path, clips: list[Clip]) -> tuple[list[tuple[Clip, str]], dict[str, Any]]:
    """Greedy decoding with the known language. Greedy has no randomness to average over."""
    model, processor = load_checkpoint(directory, None)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda":
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
    model.to(device).eval()
    # The base checkpoint carries a forced Arabic prompt; the language is given per clip instead.
    model.config.forced_decoder_ids = None
    model.generation_config.forced_decoder_ids = None
    pairs, elapsed = [], 0.0
    for clip in clips:
        features = processor.feature_extractor(
            clip.audio(), sampling_rate=SAMPLE_RATE, return_tensors="pt"
        ).input_features.to(device)
        start = time.perf_counter()
        with torch.inference_mode():
            tokens = model.generate(
                features,
                language=clip.language,
                task="transcribe",
                num_beams=1,
                do_sample=False,
                max_new_tokens=200,
            )
        elapsed += time.perf_counter() - start
        pairs.append((clip, processor.batch_decode(tokens, skip_special_tokens=True)[0]))
    return pairs, {
        "weights_sha256": file_sha256(directory / "model.safetensors"),
        "inference_seconds": round(elapsed, 3),
        "peak_vram_mib": torch.cuda.max_memory_reserved() // MIB if device == "cuda" else None,
    }


Verdict = Literal["better_on_test", "no_difference", "worse_on_test"]


def compare(baseline: list[SliceResult], candidate: list[SliceResult], test: str) -> dict[str, Any]:
    """Pre-registered rule: fewer test word errors AND no slice with more errors."""
    old = {r.slice: r for r in baseline}
    new = {r.slice: r for r in candidate}
    if old.keys() != new.keys() or test not in old:
        raise ValueError("both models must be scored on the same slices")
    delta = new[test].word_errors - old[test].word_errors
    verdict: Verdict = (
        "no_difference" if delta == 0 else "better_on_test" if delta < 0 else "worse_on_test"
    )
    regressions = sorted(s for s in old if new[s].word_errors > old[s].word_errors)
    enough = old[test].reference_words >= MINIMUM_REFERENCE_WORDS
    return {
        "test_slice": test,
        "verdict": verdict,
        "test_word_error_change": delta,
        "regressed_slices": regressions,
        "sufficient_evidence": enough,
        "minimum_reference_words": MINIMUM_REFERENCE_WORDS,
        "recommendation": "eligible_for_review"
        if verdict == "better_on_test" and not regressions and enough
        else "do_not_promote",
    }


def describe(results: list[SliceResult]) -> list[dict[str, Any]]:
    return [
        r.model_dump(mode="json")
        | {"wer": round(r.wer, 4), "cer": round(r.char_errors / r.reference_chars, 4)}
        for r in results
    ]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for option in ("--baseline", "--candidate", "--snapshot", "--source", "--audio", "--out"):
        parser.add_argument(option, type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args(argv)
    if args.out.exists():
        raise SystemExit("Refused: the frozen test was already evaluated for this output")
    snapshot = permitted_snapshot(args.snapshot, args.source, date.today())
    clips = snapshot_clips(snapshot, "test", args.audio)
    test = clips[0].slice
    if args.replay:
        clips += replay_clips(args.replay)
    results, models = {}, {}
    for role in ("baseline", "candidate"):
        pairs, models[role] = transcribe(getattr(args, role), clips)
        results[role] = score(pairs)
    report = {
        "schema_version": "asr-evaluation-v1",
        "dataset_sha256": snapshot.sha256(),
        "evaluated_on": date.today().isoformat(),
        "decoding": "greedy, language given, 16 kHz mono, one clip at a time",
        "models": models,
        "baseline": describe(results["baseline"]),
        "candidate": describe(results["candidate"]),
        "comparison": compare(results["baseline"], results["candidate"], test),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
