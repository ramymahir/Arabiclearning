"""Rule-based fallbacks for the LLM rubric (attribution, language) and for enrichment fields.
Used when the LLM is disabled, over budget, or returns invalid output (spec §9)."""
from __future__ import annotations

from ..steps.normalize import count_terms

NAMED_ATTRIBUTION = [
    "قال", "قالت", "اعلن", "اعلنت", "صرح", "صرحت", "اكد", "اكدت", "بيان", "في بيان", "وفق بيان",
    "المتحدث باسم", "الناطق باسم", "في مؤتمر صحفي", "said", "announced", "statement", "spokesperson",
    "told", "press conference",
]
VAGUE_ATTRIBUTION = [
    "مصادر", "مصادر مطلعه", "مصادر لم تسمها", "مصدر", "شهود", "ناشطون", "تقارير", "انباء", "يقال",
    "sources", "reportedly", "witnesses", "activists", "reports",
]
EMOTIVE = ["عاجل", "صادم", "كارثه", "فضيحه", "شاهد", "مرعب", "breaking", "shocking", "horrific", "scandal"]
INCITEMENT = ["خونه", "عملاء", "ابادوهم", "اسحقوا", "مرتزقه", "كلاب", "traitors", "exterminate"]

ATTR_REASON = {1.0: "مصدر مسمى أو بيان موثق", 0.5: "إسناد مبهم إلى مصادر غير مسماة", 0.0: "لا يوجد إسناد"}
LANG_REASON = {1.0: "لغة محايدة", 0.5: "لغة انفعالية أو مثيرة", 0.0: "تحريض أو عناوين مضللة"}


def attribution_score(texts: list[str]) -> tuple[float, str]:
    joined = " ".join(texts)
    if count_terms(joined, NAMED_ATTRIBUTION):
        s = 1.0
    elif count_terms(joined, VAGUE_ATTRIBUTION):
        s = 0.5
    else:
        s = 0.0
    return s, ATTR_REASON[s] + " (تقييم آلي)"


def language_score(texts: list[str]) -> tuple[float, str]:
    joined = " ".join(texts)
    if count_terms(joined, INCITEMENT):
        s = 0.0
    elif count_terms(joined, EMOTIVE) or joined.count("!") >= 2:
        s = 0.5
    else:
        s = 1.0
    return s, LANG_REASON[s] + " (تقييم آلي)"
