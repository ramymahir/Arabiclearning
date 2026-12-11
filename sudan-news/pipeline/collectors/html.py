"""FR-03 HTML collector driven by per-source CSS selectors stored in sources.selectors:
{list_item, title, body, time, image}. `list_item` selects article links on the listing page;
the other selectors apply to each article page. Playwright fallback (method='playwright') is a
v1 flag reserved for JS-rendered sites and is not implemented yet."""
from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..steps.extract import parse_time
from .base import RawItem, fetch

MAX_LINKS = 30


def collect_html(source: dict) -> list[RawItem]:
    sel = source.get("selectors") or {}
    listing_url = source.get("feed_url") or f"https://{source['domain']}/"
    soup = BeautifulSoup(fetch(listing_url) or b"", "html.parser")
    links: list[str] = []
    for a in soup.select(sel.get("list_item", "article a[href]")):
        href = a.get("href")
        if href:
            u = urljoin(listing_url, str(href))
            if u not in links:
                links.append(u)
    items = []
    for url in links[:MAX_LINKS]:
        try:
            page = BeautifulSoup(fetch(url) or b"", "html.parser")
        except Exception:
            continue
        title_el = page.select_one(sel.get("title", "h1"))
        if not title_el:
            continue
        body_el = page.select_one(sel["body"]) if sel.get("body") else None
        time_el = page.select_one(sel["time"]) if sel.get("time") else None
        img_el = page.select_one(sel["image"]) if sel.get("image") else None
        meta_time = page.find("meta", attrs={"property": "article:published_time"})
        time_text = (meta_time.get("content") if meta_time else None) or (
            (time_el.get("datetime") or time_el.get_text(" ", strip=True)) if time_el else None)
        items.append(RawItem(
            source_id=source["id"], url=url, title=title_el.get_text(" ", strip=True),
            body=body_el.get_text(" ", strip=True) if body_el else "",
            published_at=parse_time(str(time_text)) if time_text else None,
            image_url=urljoin(url, str(img_el.get("src"))) if img_el and img_el.get("src") else None,
            language=source.get("language"), raw={"html": True}))
    return items
