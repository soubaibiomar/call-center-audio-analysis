from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from src.security.person_names import person_name_detector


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

# RFC 4122 identifiers are never personal data here, and an all-digit one looks like a card.
UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}\b"
)
_UUID_FILLER = "\ue000"  # private use: no pattern below matches it

# A Moroccan identity card number on its own, unless the words before it name something else.
MOROCCAN_CIN_RE = re.compile(r"(?<![\w-])[A-Z]{1,2}\d{5,6}(?![\w-])")
_NOT_A_CIN = re.compile(
    r"(?i)(?:\b(?:commandes?|r[ée]f(?:[ée]rences?)?|dossiers?|tickets?|factures?|produits?|articles?|"
    r"colis|contrats?|mod[èe]les?|s[ée]rie|codes?|versions?|orders?|references?|invoices?|products?|"
    r"items?|parcels?|models?|serial|sku|cases?|errors?|erreurs?)\b|طلب|فاتور|مرجع|ملف|منتوج|منتج)"
    r"[^\n]{0,4}(?:[^\W\d_]+[^\w\n]{1,3}){0,2}$"
)

_NUMBER_WORDS = """
    zéro zero un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze
    seize vingt trente quarante cinquante soixante
    sifr sfer wahed wahd wa7ed wa7d jouj juj zouj joj tnin tlata tlata reb3a rb3a arb3a arba3a rab3a
    khamsa khemsa khmsa setta stta sta seb3a sb3a sab3a tmenya tmnya tmania tmanya tes3oud ts3oud
    tes3ud tes3a ts3a 3echra 3achra 3chra 3echrin 3achrin 3chrin tlatin reb3in rb3in arb3in khamsin
    khemsin settin sttin seb3in sb3in tmanin tes3in ts3in
    صفر واحد جوج زوج اثنان إثنان اثنين تنين ثلاثة تلاتة ثلاث تلات أربعة اربعة ربعة أربع خمسة خمس ستة
    ست سبعة سبع ثمانية تمانية تمنية ثمنية تسعة تسعود تسع عشرة عشرين ثلاثين تلاتين أربعين اربعين
    ربعين خمسين ستين سبعين ثمانين تمانين تسعين
""".split()
_NUMBER_WORD = "(?:" + "|".join(sorted(set(_NUMBER_WORDS), key=len, reverse=True)) + ")"
# "w", "o" and "و" are "and" in Darija; Arabic writes it attached to the next word.
_NUMBER_GAP = r"(?:[\s,.،-]+(?:(?:w|o|et)\s+)?و?)"
# Five words in a row: a price or a quantity is shorter, a phone or card number is longer.
_SPELLED_NUMBER = re.compile(rf"(?i)\b{_NUMBER_WORD}(?:{_NUMBER_GAP}{_NUMBER_WORD}){{4,}}\b")
_LIVE_SPELLED_RUN = re.compile(rf"(?i)\b{_NUMBER_WORD}(?:{_NUMBER_GAP}{_NUMBER_WORD}){{2,}}\b")

_STREET = (
    r"(?i:rue|avenue|av\.?|boulevard|blvd\.?|bd\.?|hay|derb|quartier|lotissement|r[ée]sidence|"
    r"impasse|zan[k9]at)"
)
_LINK = r"(?:(?i:des|de|du|la|le|les|el|al|ibn|ben)\s+|(?i:l|d)['’])"
_PLACE = r"(?:[A-ZÀ-ÖØ-Þ][^\W\d_]*(?:['’-][^\W\d_]+)*)"
ADDRESS_PATTERNS: list[str] = [
    # "12 rue des Orangers", "avenue Hassan II", "Hay Mohammadi". A capitalised name is required.
    rf"(?<![\w-])(?:\d{{1,4}}\s*(?i:bis|ter)?\s*,?\s+)?\b{_STREET}\s+{_LINK}{{0,2}}{_PLACE}"
    rf"(?:\s+{_LINK}{{0,2}}{_PLACE}){{0,3}}",
    # With a house number the name may be in lower case, as speech recognition often writes it.
    rf"(?<![\w-])\d{{1,4}}\s*(?i:bis|ter)?\s*,?\s+{_STREET}\s+{_LINK}{{0,2}}[^\W\d_]{{3,}}",
    r"\b(?i:rue|derb|zan[k9]at)\s+(?i:n[°o]\s*)?\d{1,4}\b",
    r"\b(?i:appt\.?|appartement)\s+(?i:n[°o]\s*)?\d{1,4}\b(?!\s*(?i:pi[èe]ces?|chambres?|m[²2]))",
    r"\b(?:شارع|زنقة|حي|درب|تجزئة|إقامة)\s+(?!(?:كبير|كبيرة|صغير|صغيرة|مزدحم|هادئ|هادئة|جديد|جديدة|قريب|بعيد)\b)"
    r"(?:(?:محمد|الحسن|مولاي|سيدي|ابن|بن|عبد|علال|يوسف)\s+)?[\u0621-\u064A]{3,}"
    r"(?:\s+رقم\s+\d{1,4})?",
]

_COMPILED: list[tuple[re.Pattern[str], str]] = [
    *((re.compile(pattern), kind) for pattern, kind, _ in PII_PATTERNS),
    (_SPELLED_NUMBER, "SPELLED_NUMBER"),
    *((re.compile(pattern), "ADDRESS") for pattern in ADDRESS_PATTERNS),
]

_LIVE_NUMBER_RUN = re.compile(r"(?<![\w+])(?:\+\s*)?\(?\d(?:[\d\s.,،()-]*\d)?\)?(?!\w)")
_LIVE_EDGE_SPACE = " \t\r\n\u00a0\u2009\u202f"


def _searchable(text: str) -> str:
    """The text to search: one character per original character, so offsets stay valid."""
    if not text.isascii():
        text = "".join(
            str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text
        )
    # Identifiers are blanked in this copy only, so the original comes back verbatim.
    return UUID_RE.sub(lambda match: _UUID_FILLER * len(match.group()), text)


def _matches(text: str) -> list[tuple[int, int, str, str]]:
    searchable = _searchable(text)
    found: list[tuple[int, int, str]] = []
    for pattern, kind in _COMPILED:
        for match in pattern.finditer(searchable):
            # A named group "pii" marks the part to hide; the rest is context.
            start, end = match.span("pii") if "pii" in pattern.groupindex else match.span()
            found.append((start, end, kind))
    for match in MOROCCAN_CIN_RE.finditer(searchable):
        if not _NOT_A_CIN.search(searchable, max(0, match.start() - 60), match.start()):
            found.append((*match.span(), "NATIONAL_ID"))
    found.extend((*span, "NAME") for span in person_name_detector().spans(searchable))
    return [(start, end, kind, f"[REDACTED_{kind}]") for start, end, kind in found]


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
    searchable = _searchable(text)
    for pattern, kind in (
        (_LIVE_NUMBER_RUN, "PHONE"),
        (_LIVE_SPELLED_RUN, "SPELLED_NUMBER"),
    ):
        for match in pattern.finditer(searchable):
            if match.start() == first or match.end() >= last:
                spans.append((match.start(), match.end(), kind, f"[REDACTED_{kind}]"))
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
