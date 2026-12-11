"""FR-08 story enrichment (spec §9 enrich_story). Called for a new story, and again when its
source_count has grown by >= 2 since the last enrichment."""
from __future__ import annotations

import json
import logging
import re

from sqlalchemy import Engine, text

from ..cache import KV
from ..llm import LLM, BudgetExceeded, EnrichOut, enrich_input
from .normalize import contains_any

log = logging.getLogger(__name__)
TIER_ORDER = {"A": 0, "B": 1, "C": 2}
HIGH_IMPACT = ["قتلى", "مقتل", "قتل", "هجوم", "قصف", "مسيره", "اشتباكات", "مجزره", "ضحايا", "جرحى",
               "killed", "attack", "shelling", "drone", "massacre", "casualties", "wounded"]
CATEGORY_RULES = [
    ("security", ["هجوم", "قصف", "اشتباكات", "الدعم السريع", "الجيش", "مسيره", "attack", "RSF", "army", "drone"]),
    ("humanitarian", ["مساعدات", "نازحين", "لاجئين", "مجاعه", "اغاثه", "aid", "displaced", "refugees", "famine"]),
    ("health", ["الكوليرا", "مستشفى", "مستشفيات", "وباء", "وزاره الصحه", "cholera", "hospital", "outbreak"]),
    ("economy", ["الجنيه", "اسعار", "الوقود", "الذهب", "اقتصاد", "pound", "prices", "fuel", "gold", "economy"]),
    ("politics", ["حكومه", "وزير", "مجلس السياده", "مفاوضات", "government", "minister", "talks"]),
    ("international", ["مجلس الامن", "الامم المتحده", "واشنطن", "Security Council", "United Nations"]),
]


def story_articles(eng: Engine, story_id: int) -> list[dict]:
    """One article per independent group, best tier first, then earliest."""
    with eng.connect() as c:
        rows = c.execute(text("""
            SELECT a.id, a.title, a.body_text, a.published_at, a.independent_group, a.raw, s.name AS source_name, s.tier
            FROM articles a JOIN sources s ON s.id = a.source_id
            WHERE a.story_id = :s ORDER BY a.published_at NULLS LAST"""), {"s": story_id}).mappings().all()
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: TIER_ORDER.get(r["tier"], 3)):
        if r["independent_group"] in seen:
            continue
        seen.add(r["independent_group"])
        d = dict(r)
        d["published_at"] = r["published_at"].isoformat() if r["published_at"] else None
        out.append(d)
    return out


def fallback_enrich(arts: list[dict]) -> EnrichOut:
    lead = next((a for a in arts if re.search(r"[؀-ۿ]", a["title"])), arts[0])
    body = lead.get("body_text") or ""
    sentences = re.split(r"(?<=[.!؟?])\s+", body)
    joined = " ".join(f"{a['title']} {a.get('body_text', '')[:500]}" for a in arts)
    category = next((cat for cat, kws in CATEGORY_RULES if contains_any(joined, kws)), "other")
    return EnrichOut(headline_ar=lead["title"], summary_ar=" ".join(sentences[:2])[:400] or lead["title"],
                     category=category, entities=[], is_high_impact=contains_any(joined, HIGH_IMPACT),  # type: ignore[arg-type]
                     claims=[lead["title"]])


def enrich_stories(eng: Engine, story_ids: set[int], llm: LLM) -> dict[int, EnrichOut]:
    state = KV("enrich")
    results: dict[int, EnrichOut] = {}
    with eng.connect() as c:
        rows = c.execute(text("SELECT id, source_count, headline_ar FROM stories WHERE id = ANY(:ids)"),
                         {"ids": list(story_ids)}).all()
    for sid, source_count, headline in rows:
        last = state.get(f"story:{sid}")
        if headline and last and source_count < last["source_count"] + 2:
            results[sid] = EnrichOut.model_validate(last["out"])
            continue
        arts = story_articles(eng, sid)
        if not arts:
            continue
        out = None
        try:
            out = llm.run("enrich_story", enrich_input(arts))
        except BudgetExceeded:
            out = None
        enrich = out if isinstance(out, EnrichOut) else fallback_enrich(arts)
        with eng.begin() as c:
            c.execute(text("""UPDATE stories SET headline_ar = :h, summary_ar = :s,
                              headline_en = NULLIF(:he, ''), summary_en = NULLIF(:se, ''),
                              category = :cat, entities = CAST(:ent AS jsonb), is_high_impact = :hi
                              WHERE id = :id"""),
                      {"h": enrich.headline_ar, "s": enrich.summary_ar, "he": enrich.headline_en, "se": enrich.summary_en,
                       "cat": enrich.category, "hi": enrich.is_high_impact, "id": sid,
                       "ent": json.dumps([e.model_dump() for e in enrich.entities], ensure_ascii=False)})
        state.set(f"story:{sid}", {"source_count": source_count, "out": enrich.model_dump(), "llm": out is not None})
        results[sid] = enrich
    return results
