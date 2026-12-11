"""FR-11 / FR-13 credibility scoring of stories; writes story_scores + stories.credibility_*."""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import Engine, text

from ..llm import LLM, BudgetExceeded, EnrichOut, RubricOut, rubric_input
from ..scoring import criteria as C
from ..scoring import rules

log = logging.getLogger(__name__)
REVIEW_QUEUE_ENABLED = False      # v2 (FR-13 queue)


def score_story(eng: Engine, story_id: int, enrich: EnrichOut, llm: LLM, now: datetime) -> C.ScoreResult:
    with eng.connect() as c:
        st = c.execute(text("SELECT independent_source_count FROM stories WHERE id = :s"), {"s": story_id}).scalar_one()
        arts = c.execute(text("""
            SELECT a.title, a.body_text, a.published_at, a.independent_group, s.tier, s.name
            FROM articles a JOIN sources s ON s.id = a.source_id WHERE a.story_id = :s"""), {"s": story_id}).mappings().all()
    first_by_group: dict[str, datetime | None] = {}
    for a in sorted(arts, key=lambda a: (a["published_at"] is None, a["published_at"] or now)):
        first_by_group.setdefault(a["independent_group"], a["published_at"])

    parts = [
        C.corroboration(st),
        C.source_reliability([a["tier"] for a in arts]),
        C.time_consistency([C.ReportTime(t) for t in first_by_group.values()]),
    ]
    rubric = None
    try:
        rubric = llm.run("rubric_score", rubric_input(
            enrich.headline_ar, enrich.summary_ar, [(a["name"], a["title"]) for a in arts], enrich.claims))
    except BudgetExceeded:
        rubric = None
    if isinstance(rubric, RubricOut):
        parts += [C.rubric("attribution", float(rubric.attribution.score), rubric.attribution.reason_ar),
                  C.rubric("language", float(rubric.language.score), rubric.language.reason_ar)]
    else:
        texts = [f"{a['title']} {(a['body_text'] or '')[:800]}" for a in arts]
        parts += [C.rubric("attribution", *rules.attribution_score(texts)),
                  C.rubric("language", *rules.language_score(texts))]

    result = C.aggregate(parts, independent=st, is_high_impact=enrich.is_high_impact,
                         review_queue_enabled=REVIEW_QUEUE_ENABLED)
    with eng.begin() as c:
        for p in result.breakdown:
            c.execute(text("""INSERT INTO story_scores (story_id, criterion, sub_score, weight, rationale, computed_at)
                              VALUES (:s, :c, :v, :w, :r, :t)
                              ON CONFLICT (story_id, criterion) DO UPDATE
                              SET sub_score = EXCLUDED.sub_score, weight = EXCLUDED.weight,
                                  rationale = EXCLUDED.rationale, computed_at = EXCLUDED.computed_at"""),
                      {"s": story_id, "c": p.criterion, "v": p.sub_score, "w": p.weight, "r": p.reason, "t": now})
        if result.capped:
            c.execute(text("""INSERT INTO story_scores (story_id, criterion, sub_score, weight, rationale, computed_at)
                              VALUES (:s, 'trust_cap', 0, 0, :r, :t)
                              ON CONFLICT (story_id, criterion) DO UPDATE SET rationale = EXCLUDED.rationale, computed_at = EXCLUDED.computed_at"""),
                      {"s": story_id, "r": "مصدر مستقل واحد فقط: الحد الأقصى للتقييم 59", "t": now})
        else:
            c.execute(text("DELETE FROM story_scores WHERE story_id = :s AND criterion = 'trust_cap'"), {"s": story_id})
        c.execute(text("""UPDATE stories SET credibility_score = :sc, credibility_label = CAST(:lb AS cred_label),
                          score_updated_at = :t, published = (headline_ar IS NOT NULL),
                          review_status = CASE WHEN :rev THEN 'pending'::review_status ELSE review_status END
                          WHERE id = :s"""),
                  {"sc": result.score, "lb": result.label, "t": now, "rev": result.needs_review, "s": story_id})
    return result
