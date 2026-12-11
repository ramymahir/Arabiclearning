"""FR-04 extraction + normalization (spec §8.2)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ..collectors.base import RawItem, fetch
from .normalize import content_hash, norm_text

MIN_BODY_CHARS = 200
WINDOW_HOURS = 36
_TRACKING = ("utm_", "fbclid", "gclid", "mc_", "ref", "at_")

AR_MONTHS = {
    "يناير": 1, "كانون الثاني": 1, "فبراير": 2, "شباط": 2, "مارس": 3, "اذار": 3, "آذار": 3,
    "ابريل": 4, "أبريل": 4, "نيسان": 4, "مايو": 5, "ايار": 5, "أيار": 5, "يونيو": 6, "حزيران": 6,
    "يوليو": 7, "تموز": 7, "اغسطس": 8, "أغسطس": 8, "آب": 8, "سبتمبر": 9, "ايلول": 9, "أيلول": 9,
    "اكتوبر": 10, "أكتوبر": 10, "تشرين الأول": 10, "نوفمبر": 11, "تشرين الثاني": 11,
    "ديسمبر": 12, "كانون الأول": 12,
}
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def canonical_url(url: str, rel_canonical: str | None = None) -> str:
    p = urlparse(rel_canonical or url)
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(_TRACKING)]
    return urlunparse((p.scheme.lower(), p.netloc.lower().removeprefix("www."), p.path.rstrip("/") or "/",
                       "", urlencode(q), ""))


def parse_time(text: str) -> datetime | None:
    """ISO 8601, RFC 822, or Arabic 'D Month YYYY' with Arabic-Indic digits. Naive times are taken
    as Africa/Khartoum (UTC+2)."""
    t = text.strip().translate(_AR_DIGITS)
    for parser in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            d = parser(t)
            return (d if d.tzinfo else d.replace(tzinfo=timezone(timedelta(hours=2)))).astimezone(timezone.utc)
        except (ValueError, TypeError):
            pass
    for name, month in sorted(AR_MONTHS.items(), key=lambda kv: -len(kv[0])):
        m = re.search(rf"(\d{{1,2}})\s+{re.escape(name)}\s+(\d{{4}})", t)
        if m:
            hm = re.search(r"(\d{1,2}):(\d{2})", t)
            h, mi = (int(hm.group(1)), int(hm.group(2))) if hm else (0, 0)
            return datetime(int(m.group(2)), month, int(m.group(1)), h, mi,
                            tzinfo=timezone(timedelta(hours=2))).astimezone(timezone.utc)
    return None


def detect_language(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "und"
    arabic = sum(1 for c in letters if "؀" <= c <= "ۿ")
    return "ar" if arabic / len(letters) > 0.3 else "en"


def fetch_full_body(url: str) -> tuple[str, str | None, str | None]:
    """Article page -> (body, canonical, published_time) via trafilatura."""
    import trafilatura
    from bs4 import BeautifulSoup
    html = fetch(url)
    if not html:
        return "", None, None
    body = trafilatura.extract(html, include_comments=False, include_tables=False) or ""
    soup = BeautifulSoup(html, "html.parser")
    link = soup.find("link", rel="canonical")
    meta = soup.find("meta", attrs={"property": "article:published_time"})
    return body, (str(link["href"]) if link and link.get("href") else None), (
        str(meta["content"]) if meta and meta.get("content") else None)


def extract(item: RawItem, now: datetime, fetch_pages: bool = True) -> dict | None:
    """RawItem -> article row dict (columns of `articles`), or None if it must be dropped."""
    body, canonical, page_time = item.body, None, None
    if fetch_pages and len(body) < MIN_BODY_CHARS and item.url.startswith("http"):
        try:
            full, canonical, page_time = fetch_full_body(item.url)
            if len(full) > len(body):
                body = full
        except Exception:
            pass
    if len(body) < MIN_BODY_CHARS:
        return None
    published = item.published_at or (parse_time(page_time) if page_time else None)
    time_missing = published is None
    effective = published or now
    if effective < now - timedelta(hours=WINDOW_HOURS) or effective > now + timedelta(hours=1):
        return None
    norm = norm_text(item.title, body)
    return {
        "source_id": item.source_id, "url": item.url, "canonical_url": canonical_url(item.url, canonical),
        "title": item.title.strip(), "body_text": body, "norm_text": norm, "author": item.author,
        "published_at": published, "fetched_at": now, "language": item.language or detect_language(item.title + body),
        "image_url": item.image_url, "content_hash": content_hash(norm),
        # time_missing has no column in the v1 DDL, so it is kept in raw (see CLAUDE.md "contract gaps")
        "raw": {**item.raw, "time_missing": time_missing},
    }
