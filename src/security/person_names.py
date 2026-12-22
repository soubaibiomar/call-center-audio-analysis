"""Find person names without a downloaded model, behind an interface a real NER can replace.

The default detector uses context: an introduction ("je m'appelle", "smiti", "اسمي"), a title
("Madame", "السيد") or a common Moroccan first name followed by a surname. It cannot see a name
that nothing announces, so its recall is limited; docs/security/THREAT_MODEL.md has the measured
figures. ``set_person_name_detector`` installs another detector for the whole process.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Protocol


class PersonNameDetector(Protocol):
    def spans(self, text: str) -> list[tuple[int, int]]:
        """Half-open character ranges of person names in ``text``."""
        ...


# Common first names. Names that are also everyday words (Amal, Nour, Said) are left out.
_FIRST = frozenset(
    """
    abdelaziz abdelhak abdelilah abdelkader abdellah abderrahim abderrahman abdessamad achraf
    adil ahmed aicha aïcha ali amina amine anas anass asma asmae ayoub aziz badr bilal bouchra
    brahim chaimae driss fadwa farid fatiha fatima fatimazahra fouad ghita hafsa hajar hakim
    halima hamid hamza hanane hassan hayat hicham hind houda houria hussein ibrahim ikram ilham
    imane ismail jalal jamal jamila kamal karim karima kenza khadija khalid laila lamia latifa
    leila loubna mariam marouane maryam mehdi mohamed mohammed mourad mouna mounir mustapha
    mustafa nabil nadia naima najat najib nawal nezha noureddine omar othmane oussama rachid
    rachida rania reda redouane rim sabrina saida salah salma samir samira sanaa sara sarah siham
    sofia soufiane soukaina tarik tariq wafaa wahiba walid widad yasmine yassine youness younes
    youssef zakaria zhor zineb
    """.split()
)
_FIRST_AR = frozenset(
    """
    أحمد احمد محمد يوسف خديجة فاطمة عائشة عمر علي حسن حسين إبراهيم ابراهيم خالد رشيد مريم زينب
    سارة هشام طارق نادية نعيمة لطيفة حميد مصطفى عبدالله إدريس ادريس سكينة سلمى ياسين أيوب ايوب
    حمزة بلال أسماء اسماء هند ليلى سميرة جميلة رشيدة فؤاد نبيل منير مراد زكرياء عثمان وليد وفاء
    """.split()
)
# Capitalised words that follow a title or a first name without being part of a name.
_NOT_NAMES = frozenset(
    """
    a ah allô alors après attendez au aujourd'hui avec avez bien bon bonjour bonsoir c'est ça ce
    cela ces cette comment d'accord dans de demain depuis des désolé donc du elle elles en est
    est-ce et eux excusez exactement il ils j'ai j'aimerais j'appelle je l'agence la laissez le
    les leur maintenant mais merci mon nous non notre on ou oui où par parce pardon parfait pas
    patientez pour pourquoi pouvez pouvons quand que quel quelle qui quoi rappelez sa salam
    salut sans ses si son sur tout très un une voici voilà votre vos vous y
    and are but can could did do does for good have hello hi how i i'm if is it let may my no not
    of ok okay on please so sorry sure thank thanks that the there this wait we well what when where
    which who why will would yes you your
    assistance banque client clientèle company conseiller directeur directrice docteur internet
    madame mademoiselle maroc monsieur responsable sarl service sir société telecom transport
    transports voyages
    """.split()
)
_NOT_NAMES_AR = frozenset(
    """
    مكتوب مكتوبة موجود موجودة هو هي في على من عند ديال اللي لي كان كانت غير صحيح خطأ المدير المديرة
    الرئيس الزبون الزبونة المسؤول هنا هذا هذه باش حيت ولكن شكرا نعم لا ما راه واش
    """.split()
)
_PARTICLE = r"(?:el|al|ben|bent|ibn|ait|aït|ould|bou|de|du|El|Al|Ben|Bent|Ibn|Ait|Aït|Ould|Bou)"
_WORD = r"[^\W\d_]+(?:['’-][^\W\d_]+)*"
_GAP = r"[ \t\u00a0]+"
_SEQUENCE = re.compile(rf"{_WORD}(?:{_GAP}{_WORD}){{0,4}}")
_ROMAN = re.compile(r"[IVX]+$")

# After these, any capitalised word is taken as the name.
_STRONG = re.compile(
    rf"(?i:\b(?:je{_GAP}m['’]appelle|mon{_GAP}nom(?:{_GAP}(?:est|c['’]est))|"
    rf"my{_GAP}name(?:['’]s|{_GAP}is)|(?:ana{_GAP})?(?:smi[yt]*ti|smi[yi]*ti|ismi)|"
    rf"monsieur|madame|mademoiselle|mme|mlle|mrs|mr|ms|miss|docteur|dr|ma[iî]tre|lalla|moulay)\b"
    rf"\.?|\bM\.){_GAP}"
)
# These also introduce other things ("je suis Marocain"), so a known first name must follow.
_WEAK = re.compile(
    rf"(?i:\b(?:je{_GAP}suis|moi{_GAP}c['’]est|c['’]est|this{_GAP}is|i['’]m|i{_GAP}am|m3ak|ana|"
    rf"si|sidi|hajja?|au{_GAP}nom{_GAP}de))\b{_GAP}"
)
_AR = r"[\u0621-\u064A][\u0621-\u0652]+"
_STRONG_AR = re.compile(
    r"\b(?:[إا]سمي|سمي[ّ]?تي|(?:ال|لل)سيدة?|الأستاذة?|الاستاذة?|لالة|مولاي)[ \u00a0]+"
    r"(?:هو[ \u00a0]+)?"
)
_WEAK_AR = re.compile(r"\b(?:معاك|معك|معاكم|أنا|انا|سيدي|الحاجة?)[ \u00a0]+")
_SEQUENCE_AR = re.compile(rf"{_AR}(?:[ \u00a0]+{_AR}){{0,2}}")
_VERB_AR = re.compile(r"(?:كن|كي|كت|بغ|غا|غن|و|ف|ب|ل(?!ل))")
_FIRST_AR_FULL = re.compile(
    rf"\b(?:{'|'.join(sorted(_FIRST_AR, key=len, reverse=True))})[ \u00a0]+(?:بن|آيت|ايت|ولد)"
    r"[ \u00a0]?[\u0621-\u0652]+"
)


def _is_first(word: str) -> bool:
    return word.lower().replace("-", "") in _FIRST or word.lower().split("-")[0] in _FIRST


def _latin_end(text: str, start: int, *, known_first: bool) -> int | None:
    """End of the name that starts at ``start``, or None."""
    sequence = _SEQUENCE.match(text, start)
    if sequence is None:
        return None
    end: int | None = None
    count = 0
    for token in re.finditer(_WORD, sequence.group()):
        word = token.group()
        if count == 0:
            # A known first name counts in lower case too: speech output is not always capitalised.
            if not (_is_first(word) or not known_first and word[0].isupper()):
                return None
        elif re.fullmatch(_PARTICLE, word):
            continue  # kept only if a capitalised word follows
        elif not word[0].isupper():
            break
        if word.lower() in _NOT_NAMES or _ROMAN.match(word):
            break
        end = start + token.end()
        count += 1
    return end


def _arabic_end(text: str, start: int, *, known_first: bool) -> int | None:
    sequence = _SEQUENCE_AR.match(text, start)
    if sequence is None:
        return None
    tokens = list(re.finditer(_AR, sequence.group()))
    first = tokens[0].group()
    compound = first == "عبد" and len(tokens) > 1
    if first in _NOT_NAMES_AR or known_first and not (first in _FIRST_AR or compound):
        return None
    end = tokens[0].end()
    for index, token in enumerate(tokens[1:], 1):
        word = token.group()
        if compound and index == 1:
            end = token.end()
            continue
        if word in _NOT_NAMES_AR or _VERB_AR.match(word) and not word.startswith("بن"):
            break
        end = token.end()
        break  # one surname; more words are usually the rest of the sentence
    return start + end


class ContextualNameDetector:
    """The default: context words and a short name list. No model, no network, no state."""

    def spans(self, text: str) -> list[tuple[int, int]]:
        return list(self._spans(text))

    def _spans(self, text: str) -> Iterator[tuple[int, int]]:
        for pattern, weak in ((_STRONG, False), (_WEAK, True)):
            for cue in pattern.finditer(text):
                end = _latin_end(text, cue.end(), known_first=weak)
                if end is not None:
                    yield cue.end(), end
        # A first name counts on its own only when a capitalised surname follows.
        for match in re.finditer(_WORD, text):
            word = match.group()
            if word[0].isupper() and _is_first(word):
                end = _latin_end(text, match.start(), known_first=True)
                if end is not None and end > match.end():
                    yield match.start(), end
        if text.isascii():
            return
        for pattern, weak in ((_STRONG_AR, False), (_WEAK_AR, True)):
            for cue in pattern.finditer(text):
                end = _arabic_end(text, cue.end(), known_first=weak)
                if end is not None:
                    yield cue.end(), end
        for match in _FIRST_AR_FULL.finditer(text):
            yield match.span()


_detector: PersonNameDetector = ContextualNameDetector()


def person_name_detector() -> PersonNameDetector:
    return _detector


def set_person_name_detector(detector: PersonNameDetector) -> None:
    """Install a local NER adapter. It must run on this machine: it sees raw transcripts."""
    global _detector
    _detector = detector
