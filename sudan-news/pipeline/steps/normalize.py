"""Spec §8.2 normalization: norm_text is used for matching only (never displayed).

Removes tashkeel and tatweel; unifies alef forms (أ إ آ ٱ -> ا), ى/ئ -> ي, ؤ -> و, ة -> ه;
Arabic-Indic digits -> Latin; lowercases Latin."""
from __future__ import annotations

import re
import unicodedata

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")
_TAGS = re.compile(r"<[^>]+>")

_AR_MAP = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})

STOPWORDS = {
    # Arabic (normalized forms)
    "في", "من", "علي", "الي", "عن", "مع", "ان", "او", "ثم", "قد", "لا", "ما", "هذا", "هذه",
    "ذلك", "تلك", "التي", "الذي", "الذين", "كان", "كانت", "بعد", "قبل", "خلال", "حول", "بين",
    "عند", "منذ", "حتي", "اليوم", "امس", "وفي", "ومن", "او", "كما", "ايضا", "اكثر", "عبر",
    "يوم", "قال", "قالت", "وقال", "اعلن", "اعلنت", "تقرير", "عاجل", "فيديو", "صور",
    # English
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "is", "are", "was", "were",
    "with", "by", "at", "from", "as", "after", "says", "said", "over", "amid", "new", "its",
}

_PREFIXES = ("وال", "بال", "فال", "كال", "لل", "ال")

HEDGE_TERMS = [
    "غير مؤكد", "غير مؤكده", "شائعه", "شائعات", "انباء عن", "مصادر لم تسمها", "مصادر مطلعه",
    "يزعم", "مزاعم", "لم يتسن التحقق", "unconfirmed", "rumor", "rumour", "alleged",
    "reportedly", "could not be verified", "anonymous source",
]
COPY_TERMS = ["نقلا عن", "نقلا من", "المصدر:", "via ", "republished from"]
INTL_CITE_TERMS = [
    "رويترز", "لرويترز", "الجزيره", "للجزيره", "فرانس برس", "اسوشيتد برس", "بي بي سي",
    "reuters", "al jazeera", "afp", "associated press", "bbc",
]


def strip_html(text: str) -> str:
    return _SPACES.sub(" ", _TAGS.sub(" ", text or "")).strip()


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = _DIACRITICS.sub("", text)
    text = text.translate(_AR_MAP).lower()
    text = _NON_WORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def _stem(tok: str) -> str:
    if len(tok) > 4:
        for p in _PREFIXES:
            if tok.startswith(p) and len(tok) - len(p) >= 3:
                return tok[len(p):]
    if len(tok) > 4 and tok.startswith("و"):
        return tok[1:]
    return tok


def tokens(text: str) -> set[str]:
    return {_stem(t) for t in normalize(text).split() if t not in STOPWORDS and len(t) > 1}


def char_ngrams(text: str, n: int = 4) -> set[str]:
    s = normalize(text).replace(" ", "_")
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def containment(a: set[str], b: set[str]) -> float:
    """Overlap relative to the smaller set - robust when one headline is much longer."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def count_terms(text: str, terms: list[str]) -> int:
    n = f" {normalize(text)} "
    return sum(1 for t in terms if f" {normalize(t)} " in n)


def contains_any(text: str, terms: list[str]) -> bool:
    return count_terms(text, terms) > 0


def norm_text(title: str, body: str = "") -> str:
    return normalize(f"{title} {body}")


def content_hash(norm: str) -> str:
    import hashlib
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()
