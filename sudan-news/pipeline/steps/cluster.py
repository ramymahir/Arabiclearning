"""FR-05 exact dedup + FR-06 clustering into stories (spec §8.3).

for article in new_articles (ordered by published_at):
    if canonical_url or content_hash exists: skip
    emb = embed(title + first 500 chars of body)
    candidates = top 5 stories by cosine(emb, story.centroid), first_seen_at within 48 h
    if sim(best) >= join and shares >= 1 entity (place or actor): join best
    elif no entity on either side and sim(best) >= no_entity_join: join best      (v1 addition)
    elif tiebreak_low <= sim(best) < join: LLM tie-break (v2) -> new story in v1
    else: new story
    update story centroid (mean), source_count, independent_source_count
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from sqlalchemy import Connection, Engine, text

from ..config import settings
from ..scoring.criteria import weights
from . import entities
from .embed import cosine, embed, embedding_input

log = logging.getLogger(__name__)


def _thresholds() -> dict:
    cfg = weights()["clustering"]
    return {**cfg, **cfg[settings().embedding_provider]}


def _story_tags(c: Connection, story_id: int) -> set[str]:
    rows = c.execute(text("SELECT title, left(body_text, 500) AS b FROM articles WHERE story_id = :s"), {"s": story_id}).all()
    tags: set[str] = set()
    for t, b in rows:
        tags |= entities.tag(f"{t} {b or ''}")
    return tags


def _independent_group(c: Connection, story_id: int, art: dict, emb: list[float], syn: float) -> str:
    """Same text as an earlier article from another outlet in the story -> syndicated copy."""
    rows = c.execute(text("SELECT source_id, independent_group, embedding FROM articles "
                          "WHERE story_id = :s AND source_id <> :src ORDER BY published_at NULLS LAST"),
                     {"s": story_id, "src": art["source_id"]}).all()
    for _sid, group, other in rows:
        if other is not None and cosine(emb, other.to_list() if hasattr(other, "to_list") else list(other)) >= syn:
            return str(group)
    return f"src:{art['source_id']}"


def refresh_story_aggregates(c: Connection, story_id: int) -> None:
    c.execute(text("""
        UPDATE stories s SET
          centroid = a.centroid,
          source_count = a.n_sources,
          independent_source_count = a.n_indep,
          first_seen_at = a.first_seen,
          last_updated_at = GREATEST(s.last_updated_at, a.last_seen),
          first_source_id = a.first_source,
          lead_image_url = COALESCE(s.lead_image_url, a.image)
        FROM (
          SELECT story_id,
                 AVG(embedding) AS centroid,
                 COUNT(DISTINCT source_id) AS n_sources,
                 COUNT(DISTINCT independent_group) AS n_indep,
                 MIN(COALESCE(published_at, fetched_at)) AS first_seen,
                 MAX(COALESCE(published_at, fetched_at)) AS last_seen,
                 (ARRAY_AGG(source_id ORDER BY COALESCE(published_at, fetched_at)))[1] AS first_source,
                 (ARRAY_AGG(image_url ORDER BY COALESCE(published_at, fetched_at)) FILTER (WHERE image_url IS NOT NULL))[1] AS image
          FROM articles WHERE story_id = :s GROUP BY story_id) a
        WHERE s.id = a.story_id"""), {"s": story_id})


def cluster_new(eng: Engine, articles: list[dict]) -> set[int]:
    """Insert new articles and attach each to a story. Returns ids of stories created or changed."""
    th = _thresholds()
    touched: set[int] = set()
    articles = sorted(articles, key=lambda a: a["published_at"] or a["fetched_at"])
    vecs = embed([embedding_input(a["title"], a["body_text"]) for a in articles]) if articles else []
    stats = {"new": 0, "dup": 0, "joined": 0, "tiebreak_zone": 0}
    with eng.begin() as c:
        for art, emb in zip(articles, vecs):
            dup = c.execute(text("SELECT 1 FROM articles WHERE canonical_url = :u OR content_hash = :h LIMIT 1"),
                            {"u": art["canonical_url"], "h": art["content_hash"]}).first()
            if dup:
                stats["dup"] += 1
                continue
            t = art["published_at"] or art["fetched_at"]
            window = timedelta(hours=th["window_hours"])
            cands = c.execute(text("""
                SELECT id, 1 - (centroid <=> CAST(:e AS vector)) AS sim FROM stories
                WHERE centroid IS NOT NULL AND first_seen_at BETWEEN :lo AND :hi
                ORDER BY centroid <=> CAST(:e AS vector) LIMIT :k"""),
                {"e": str(emb), "lo": t - window, "hi": t + window, "k": th["candidates"]}).all()
            story_id = None
            if cands:
                best_id, best_sim = cands[0]
                art_tags = entities.tag(f"{art['title']} {art['body_text'][:500]}")
                story_tags = _story_tags(c, best_id)
                if best_sim >= th["join"] and art_tags & story_tags:
                    story_id = best_id
                elif best_sim >= th["no_entity_join"] and (not art_tags or not story_tags):
                    story_id = best_id
                elif best_sim >= th["tiebreak_low"]:
                    stats["tiebreak_zone"] += 1          # v2: same_event LLM tie-break
            if story_id is None:
                story_id = c.execute(text("""
                    INSERT INTO stories (first_seen_at, first_source_id, last_updated_at, centroid)
                    VALUES (:t, :src, :t, CAST(:e AS vector)) RETURNING id"""),
                    {"t": t, "src": art["source_id"], "e": str(emb)}).scalar_one()
                group = f"src:{art['source_id']}"
                stats["new"] += 1
            else:
                group = _independent_group(c, story_id, art, emb, th["syndication_similarity"])
                stats["joined"] += 1
            c.execute(text("""
                INSERT INTO articles (source_id, story_id, url, canonical_url, title, body_text, norm_text, author,
                                      published_at, fetched_at, language, image_url, content_hash, independent_group,
                                      embedding, raw)
                VALUES (:source_id, :story_id, :url, :canonical_url, :title, :body_text, :norm_text, :author,
                        :published_at, :fetched_at, :language, :image_url, :content_hash, :grp,
                        CAST(:emb AS vector), CAST(:raw AS jsonb))
                ON CONFLICT (canonical_url) DO NOTHING"""),
                {**{k: art[k] for k in ("source_id", "url", "canonical_url", "title", "body_text", "norm_text", "author",
                                        "published_at", "fetched_at", "language", "image_url", "content_hash")},
                 "story_id": story_id, "grp": group, "emb": str(emb), "raw": json.dumps(art["raw"], ensure_ascii=False)})
            refresh_story_aggregates(c, story_id)
            touched.add(story_id)
    log.info("cluster: %s", stats)
    return touched
