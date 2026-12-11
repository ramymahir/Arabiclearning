"""FR-14 edition publishing (spec §8.5): top 40 published, non-hidden stories first seen in the
last 24 h, ranked by rank = 0.4 breadth + 0.4 score + 0.2 recency. Edition date = Khartoum date."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from ..config import settings
from ..scoring.criteria import rank_value, weights


def edition_date(now: datetime) -> str:
    return now.astimezone(ZoneInfo(settings().tz_display)).date().isoformat()


def publish_edition(eng: Engine, now: datetime) -> tuple[str, list[int]]:
    r = weights()["ranking"]
    with eng.connect() as c:
        rows = c.execute(text("""
            SELECT id, independent_source_count, credibility_score, first_seen_at FROM stories
            WHERE published AND review_status <> 'hidden' AND credibility_score IS NOT NULL
              AND first_seen_at >= :since"""), {"since": now - timedelta(hours=r["edition_window_hours"])}).all()
    ranked = sorted(rows, key=lambda s: rank_value(s[1], float(s[2]), (now - s[3]).total_seconds() / 3600), reverse=True)
    ids = [s[0] for s in ranked[: r["edition_size"]]]
    day = edition_date(now)
    with eng.begin() as c:
        c.execute(text("""INSERT INTO editions (edition_date, published_at, story_ids) VALUES (:d, :t, :ids)
                          ON CONFLICT (edition_date) DO UPDATE SET published_at = EXCLUDED.published_at,
                                                                   story_ids = EXCLUDED.story_ids"""),
                  {"d": day, "t": now, "ids": ids})
    return day, ids
