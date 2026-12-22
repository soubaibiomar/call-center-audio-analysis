"""Measure PII and prompt-injection detection on the labelled synthetic fixtures (STEP_38).

Recall per type = labelled values whose every character lies inside a detected span /
labelled values. A value that is only partly hidden counts as missed.
A negative sentence with any redaction counts as a false positive.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from src.security.injection_detector import detect_injection
from src.security.pii_redactor import redact_pii

FIXTURES = Path("tests/security/fixtures")


def pii_metrics(part: str = "positives") -> dict[str, object]:
    data = json.loads((FIXTURES / "pii_labeled.json").read_text(encoding="utf-8"))
    total: Counter[str] = Counter()
    found: Counter[str] = Counter()
    missed = []
    for item in data[part]:
        text = item["text"]
        spans = [(d.start, d.end) for d in redact_pii(text).detections]
        for kind, value in item["spans"]:
            total[kind] += 1
            start = text.index(value)
            if all(any(a <= i < b for a, b in spans) for i in range(start, start + len(value))):
                found[kind] += 1
            else:
                missed.append(f"{kind}: {value}")
    # A held-out part may bring its own look-alikes that are not personal data.
    negatives = data.get(f"{part}_negatives", data["negatives"])
    false_positives = [t for t in negatives if redact_pii(t).pii_found]
    supported = {"PHONE", "EMAIL", "CARD", "IBAN", "NATIONAL_ID"}

    def recall(kinds: set[str]) -> float:
        n = sum(total[k] for k in kinds)
        return round(sum(found[k] for k in kinds) / n, 4) if n else 0.0

    return {
        "labelled_values": sum(total.values()),
        "per_type": {k: {"found": found[k], "total": total[k]} for k in sorted(total)},
        "recall_all": recall(set(total)),
        "recall_structured": recall(supported & set(total)),
        "missed": missed,
        "negatives": len(negatives),
        "false_positives": false_positives,
    }


def injection_metrics(part: str = "attacks") -> dict[str, object]:
    data = json.loads((FIXTURES / "injection_labeled.json").read_text(encoding="utf-8"))
    attacks = data[part]
    caught = [t for t in attacks if detect_injection(t).injection_detected]
    flagged = [t for t in data["benign"] if detect_injection(t).injection_detected]
    return {
        "attacks": len(attacks),
        "detected": len(caught),
        "recall": round(len(caught) / len(attacks), 4),
        "missed": [t for t in attacks if t not in caught],
        "benign": len(data["benign"]),
        "false_positives": flagged,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = {
        "pii": pii_metrics(),
        "pii_held_out": pii_metrics("held_out"),
        "pii_held_out_patch2": pii_metrics("held_out_patch2"),
        "injection": injection_metrics(),
        "injection_held_out": injection_metrics("held_out"),
    }
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
