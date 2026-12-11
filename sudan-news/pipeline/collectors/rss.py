"""FR-02 RSS/Atom collector."""
from __future__ import annotations

from datetime import datetime, timezone

import feedparser

from ..steps.normalize import strip_html
from .base import RawItem, fetch


def _time(entry) -> datetime | None:  # type: ignore[no-untyped-def]
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


def _image(entry) -> str | None:  # type: ignore[no-untyped-def]
    for m in entry.get("media_content", []) + entry.get("media_thumbnail", []):
        if m.get("url"):
            return str(m["url"])
    for enc in entry.get("enclosures", []):
        if str(enc.get("type", "")).startswith("image") and enc.get("href"):
            return str(enc["href"])
    return None


def collect_rss(source: dict) -> list[RawItem]:
    data = fetch(source["feed_url"], conditional=True)
    if data is None:          # 304 Not Modified
        return []
    feed = feedparser.parse(data)
    items = []
    for e in feed.entries:
        content = ""
        if e.get("content"):
            content = max((c.get("value", "") for c in e["content"]), key=len)
        body = strip_html(content or e.get("summary", "") or e.get("description", ""))
        title = strip_html(e.get("title", ""))
        if not title or not e.get("link"):
            continue
        items.append(RawItem(source_id=source["id"], url=e["link"], title=title, body=body,
                             published_at=_time(e), author=e.get("author"), image_url=_image(e),
                             language=source.get("language"),
                             raw={"feed_id": e.get("id"), "tags": [t.get("term") for t in e.get("tags", [])]}))
    return items
