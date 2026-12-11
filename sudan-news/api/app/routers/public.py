"""Public, anonymous, cacheable reads (spec §10)."""
from __future__ import annotations

import base64
import json
import os
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import text

from ..db import engine

router = APIRouter(prefix="/v1", tags=["public"])
CACHE = "public, max-age=60, s-maxage=300"
CATEGORIES = {"politics", "security", "humanitarian", "economy", "health", "regions", "international", "other"}
TZ = ZoneInfo(os.environ.get("TZ_DISPLAY", "Africa/Khartoum"))

CARD_SQL = """
SELECT s.id, s.headline_ar, s.headline_en, s.summary_ar, s.summary_en, s.category, s.first_seen_at,
       s.last_updated_at, s.lead_image_url, s.source_count, s.independent_source_count,
       s.credibility_score, s.credibility_label,
       (SELECT count(*) FROM user_actions ua WHERE ua.story_id = s.id AND ua.action = 'like') AS likes
FROM stories s
"""


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if d else None


def card(r: Any, rank: int | None = None) -> dict:
    return {
        "id": r.id, "rank": rank,
        "headline": {"ar": r.headline_ar, "en": r.headline_en},
        "summary": {"ar": r.summary_ar, "en": r.summary_en},
        "category": r.category or "other",
        "first_seen_at": _iso(r.first_seen_at), "last_updated_at": _iso(r.last_updated_at),
        "lead_image": {"url": r.lead_image_url, "check": None} if r.lead_image_url else None,
        "sources": {"total": r.source_count, "independent": r.independent_source_count},
        "credibility": {"score": float(r.credibility_score), "label": r.credibility_label},
        "counts": {"likes": r.likes},
    }


def _edition(day: date) -> dict:
    with engine().connect() as c:
        ed = c.execute(text("SELECT edition_date, published_at, story_ids FROM editions WHERE edition_date = :d"), {"d": day}).first()
        if not ed:
            raise HTTPException(404, f"No edition for {day.isoformat()}")
        rows = c.execute(text(CARD_SQL + " WHERE s.id = ANY(:ids) AND s.review_status <> 'hidden'"),
                         {"ids": list(ed.story_ids)}).all()
    by_id = {r.id: r for r in rows}
    stories = [card(by_id[i], rank) for rank, i in enumerate((i for i in ed.story_ids if i in by_id), 1)]
    return {"date": ed.edition_date.isoformat(), "published_at": _iso(ed.published_at), "stories": stories}


@router.get("/editions/today")
def edition_today(response: Response) -> dict:
    response.headers["Cache-Control"] = CACHE
    return _edition(datetime.now(TZ).date())


@router.get("/editions/{day}")
def edition_by_date(day: date, response: Response) -> dict:
    response.headers["Cache-Control"] = CACHE
    return _edition(day)


def _encode_cursor(ts: datetime, sid: int) -> str:
    return base64.urlsafe_b64encode(json.dumps([ts.isoformat(), sid]).encode()).decode().rstrip("=")


def _decode_cursor(cur: str) -> tuple[datetime, int]:
    try:
        ts, sid = json.loads(base64.urlsafe_b64decode(cur + "=" * (-len(cur) % 4)))
        return datetime.fromisoformat(ts), int(sid)
    except Exception as e:
        raise HTTPException(400, "Invalid cursor") from e


@router.get("/stories")
def list_stories(response: Response, category: str | None = None,
                 min_score: float | None = Query(None, ge=0, le=100), since: datetime | None = None,
                 q: str | None = None, cursor: str | None = None, limit: int = Query(20, ge=1, le=50)) -> dict:
    if q:
        raise HTTPException(501, "Search (q) arrives in v2")
    if category and category not in CATEGORIES:
        raise HTTPException(400, f"Unknown category: {category}")
    where, params = ["s.published", "s.review_status <> 'hidden'"], {"lim": limit + 1}
    if category:
        where.append("s.category = :cat"); params["cat"] = category
    if min_score is not None:
        where.append("s.credibility_score >= :ms"); params["ms"] = min_score
    if since:
        where.append("s.first_seen_at >= :since"); params["since"] = since
    if cursor:
        ts, sid = _decode_cursor(cursor)
        where.append("(s.first_seen_at, s.id) < (:cts, :cid)"); params.update(cts=ts, cid=sid)
    sql = CARD_SQL + " WHERE " + " AND ".join(where) + " ORDER BY s.first_seen_at DESC, s.id DESC LIMIT :lim"
    with engine().connect() as c:
        rows = c.execute(text(sql), params).all()
    more = len(rows) > limit
    rows = rows[:limit]
    response.headers["Cache-Control"] = CACHE
    return {"items": [card(r) for r in rows],
            "next_cursor": _encode_cursor(rows[-1].first_seen_at, rows[-1].id) if more else None}


@router.get("/stories/{story_id}")
def story_detail(story_id: int, response: Response) -> dict:
    with engine().connect() as c:
        s = c.execute(text("""
            SELECT s.*, fs.name AS first_source_name,
                   (SELECT count(*) FROM user_actions ua WHERE ua.story_id = s.id AND ua.action = 'like') AS likes
            FROM stories s LEFT JOIN sources fs ON fs.id = s.first_source_id
            WHERE s.id = :id AND s.published AND s.review_status <> 'hidden'"""), {"id": story_id}).first()
        if not s:
            raise HTTPException(404, f"Story {story_id} not found")
        items = c.execute(text("""
            SELECT src.name, src.type, src.tier, a.url, a.title, a.published_at
            FROM articles a JOIN sources src ON src.id = a.source_id
            WHERE a.story_id = :id ORDER BY a.published_at NULLS LAST"""), {"id": story_id}).all()
        scores = c.execute(text("SELECT criterion, weight, sub_score, rationale, computed_at FROM story_scores "
                                "WHERE story_id = :id ORDER BY weight DESC, criterion"), {"id": story_id}).all()
    capped = any(r.criterion == "trust_cap" for r in scores)
    response.headers["Cache-Control"] = CACHE
    return {
        "id": s.id,
        "headline": {"ar": s.headline_ar, "en": s.headline_en},
        "summary": {"ar": s.summary_ar, "en": s.summary_en},
        "category": s.category or "other",
        "first_seen_at": _iso(s.first_seen_at),
        "first_source": {"id": s.first_source_id, "name": s.first_source_name} if s.first_source_id else None,
        "lead_image": {"url": s.lead_image_url, "check": None} if s.lead_image_url else None,
        "sources": {"total": s.source_count, "independent": s.independent_source_count, "items": [
            {"source": i.name, "type": i.type, "tier": i.tier, "url": i.url, "title": i.title,
             "published_at": _iso(i.published_at)} for i in items]},
        "credibility": {
            "score": float(s.credibility_score), "label": s.credibility_label, "review_status": s.review_status,
            "capped": capped,
            "breakdown": [{"criterion": r.criterion, "weight": float(r.weight), "sub_score": float(r.sub_score),
                           "reason": r.rationale} for r in scores if r.criterion != "trust_cap"],
            "updated_at": _iso(s.score_updated_at)},
        "viewer": None,
        "counts": {"likes": s.likes},
    }
