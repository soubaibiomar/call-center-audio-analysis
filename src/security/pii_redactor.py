from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class PIIDetection:
    pii_type: str
    original: str
    start: int
    end: int


@dataclass
class PIIRedactionResult:
    redacted_text: str
    pii_found: bool
    detections: list[PIIDetection] = field(default_factory=list)


PII_PATTERNS: list[tuple[str, str, str]] = [
    (r"\b\d{3}[-\s]\d{2}[-\s]\d{4}\b", "SSN", "[REDACTED_SSN]"),
    (r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b", "CREDIT_CARD", "[REDACTED_CREDIT_CARD]"),
    (r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", "EMAIL", "[REDACTED_EMAIL]"),
    (
        r"(?<![\d+])(?:(?:\+|00)(?:33|212)[ .\u00a0\u202f-]*"
        r"(?:\(0\)[ .\u00a0\u202f-]*)?|0)[1-9](?:[ .\u00a0\u202f-]?\d){8}(?!\d)",
        "PHONE",
        "[REDACTED_PHONE]",
    ),
    (
        r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}(?!\d)",
        "PHONE",
        "[REDACTED_PHONE]",
    ),
]


def redact_pii(text: str) -> PIIRedactionResult:
    # One character per digit keeps offsets aligned with the original text.
    searchable = (
        text
        if text.isascii()
        else "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)
    )
    all_matches: list[tuple[int, int, str, str]] = []

    for pattern, pii_type, replacement in PII_PATTERNS:
        for match in re.finditer(pattern, searchable):
            all_matches.append((match.start(), match.end(), pii_type, replacement))

    if not all_matches:
        return PIIRedactionResult(redacted_text=text, pii_found=False)

    # Merge overlaps so a shorter match cannot leave part of a longer secret exposed.
    all_matches.sort(key=lambda match: (match[0], -match[1]))
    filtered: list[tuple[int, int, str, str]] = []
    for start, end, pii_type, replacement in all_matches:
        if filtered and start < filtered[-1][1]:
            left, right, kind, mask = filtered[-1]
            filtered[-1] = (left, max(right, end), kind, mask)
        else:
            filtered.append((start, end, pii_type, replacement))

    detections: list[PIIDetection] = []
    redacted = text

    # Apply replacements from end to start to preserve positions
    for start, end, pii_type, replacement in reversed(filtered):
        detections.append(
            PIIDetection(pii_type=pii_type, original=text[start:end], start=start, end=end)
        )
        redacted = redacted[:start] + replacement + redacted[end:]

    # Reverse detections so they're in order of appearance
    detections.reverse()

    return PIIRedactionResult(
        redacted_text=redacted,
        pii_found=True,
        detections=detections,
    )
