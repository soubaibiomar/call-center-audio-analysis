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
    ),  # IBAN (STEP_38): country code, check digits, then 11 to 30 letters or digits.
    (
        r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b",
        "IBAN",
        "[REDACTED_IBAN]",
    ),
    # National identity card number (STEP_38), only when the words around it say so: alone,
    # "AB123456" looks like an order or product code. Only the named group is redacted.
    (
        r"(?i:\bCIN\b|carte\s+(?:nationale|d['’]identit[ée])|بطاقة\s+التعريف)"
        r"[^\w\n]{0,3}(?:\w+[^\w\n]{1,3}){0,4}?(?P<pii>[A-Z]{1,2}\s?\d{5,6})\b",
        "NATIONAL_ID",
        "[REDACTED_NATIONAL_ID]",
    ),
]

_LIVE_NUMBER_RUN = re.compile(r"(?<![\w+])(?:\+\s*)?\(?\d(?:[\d\s.,،()-]*\d)?\)?(?!\w)")
_LIVE_EDGE_SPACE = " \t\r\n\u00a0\u2009\u202f"


def _matches(text: str) -> list[tuple[int, int, str, str]]:
    # One character per digit keeps offsets aligned with the original text.
    searchable = (
        text
        if text.isascii()
        else "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)
    )
    all_matches: list[tuple[int, int, str, str]] = []

    for pattern, pii_type, replacement in PII_PATTERNS:
        for match in re.finditer(pattern, searchable):
            # A named group "pii" marks the part to hide; the rest is context.
            start, end = match.span("pii") if "pii" in match.re.groupindex else match.span()
            all_matches.append((start, end, pii_type, replacement))
    return all_matches


def _redact_matches(text: str, all_matches: list[tuple[int, int, str, str]]) -> PIIRedactionResult:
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
    parts: list[str] = []
    cursor = 0
    for start, end, pii_type, replacement in filtered:
        detections.append(
            PIIDetection(pii_type=pii_type, original=text[start:end], start=start, end=end)
        )
        parts.extend((text[cursor:start], replacement))
        cursor = end
    parts.append(text[cursor:])

    return PIIRedactionResult(
        redacted_text="".join(parts),
        pii_found=True,
        detections=detections,
    )


def redact_pii(text: str) -> PIIRedactionResult:
    return _redact_matches(text, _matches(text))


def redact_live_transcript(text: str) -> str:
    """Mask boundary digits before later revisions can reveal what they belong to."""
    spans = _matches(text)
    first = len(text) - len(text.lstrip(_LIVE_EDGE_SPACE + "'\"«“"))
    last = len(text.rstrip(_LIVE_EDGE_SPACE + ".!?,:;…،؛؟\"'”»)]-"))
    for match in _LIVE_NUMBER_RUN.finditer(text):
        if match.start() == first or match.end() >= last:
            spans.append((match.start(), match.end(), "PHONE", "[REDACTED_PHONE]"))
    return _redact_matches(text, spans).redacted_text


def redact_pii_rows(rows: list[str]) -> tuple[str, list[str]]:
    """Redact the joined transcript and preserve the original row boundaries."""
    joined = " ".join(rows)
    spans = _matches(joined)
    offset = 0
    for row in rows:
        # A cross-row match can consume the start of an independent row match.
        spans.extend((a + offset, b + offset, kind, mask) for a, b, kind, mask in _matches(row))
        offset += len(row) + 1
    result = _redact_matches(joined, spans)
    matches = iter(result.detections)
    match = next(matches, None)
    if match is None:
        return joined, rows
    offset = 0
    redacted = []
    for row in rows:
        end = offset + len(row)
        cursor = offset
        parts = []
        while match is not None and cursor < end and match.start < end:
            parts.append(row[cursor - offset : max(cursor, match.start) - offset])
            parts.append(f"[REDACTED_{match.pii_type}]")
            cursor = min(end, match.end)
            if match.end <= end:
                match = next(matches, None)
        parts.append(row[cursor - offset :])
        redacted.append("".join(parts))
        offset = end + 1
    return result.redacted_text, redacted
