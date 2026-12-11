"""Collect articles from RSS feeds, Google News queries and plain HTML listing pages."""
from __future__ import annotations

import hashlib
import logging
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, urljoin, urlunparse, parse_qsl, urlencode

import feedparser
import yaml

from .models import Article, Source
from .textnorm import (
    COPY_TERMS, HEDGE_TERMS, INTL_CITE_TERMS, contains_any, count_terms, normalize, strip_html,
)

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; SudanDailyDigest/1.0)"
TIMEOUT = 20

KEYWORD_FILTERS = {
    "sudan": ["السودان", "سوداني", "سودانيه", "الخرطوم", "ام درمان", "دارفور", "الفاشر", "كردفان",
              "بورتسودان", "الجزيره", "الدعم السريع", "البرهان", "حميدتي", "Sudan", "Sudanese",
              "Khartoum", "Omdurman", "Darfur", "El Fasher", "Kordofan", "Port Sudan", "RSF",
              "Burhan", "Hemedti"],
    "football": ["كره القدم", "مباراه", "الدوري", "منتخب", "هدف", "اهداف", "مدرب", "لاعب", "الهلال",
                 "المريخ", "كاس", "بطوله", "تعادل", "فوز", "خساره", "football", "soccer", "match",
                 "league", "goal", "coach", "striker", "CAF", "AFCON", "Hilal", "Merrikh", "FIFA"],
}


SPORTS_STRONG = ["مباراه", "الدوري", "كره القدم", "كره السله", "كره اليد", "منتخب", "رياضه", "رياضي",
                 "football", "soccer", "basketball", "league", "match", "/sport"]
OTHER_SPORTS = ["كره السله", "كره اليد", "كره الطائره", "تنس", "ملاكمه", "سباق", "basketball", "handball",
                "volleyball", "tennis", "boxing", "athletics", "cricket", "rugby", "formula 1"]


# ---------------------------------------------------------------- config
class Registry:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        raw = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        defaults = raw.get("defaults", {})
        self.sources: dict[str, Source] = {}
        for s in raw["sources"]:
            merged = {**defaults, **s}
            self.sources[merged["id"]] = Source(**merged)
        self.domain_map: dict[str, str] = raw.get("domain_map", {})
        self.default_reliability = float(defaults.get("reliability", 0.45))

    def for_category(self, category: str) -> list[Source]:
        return [s for s in self.sources.values() if category in s.categories]

    def resolve_url(self, url: str) -> str:
        if "://" in url:
            return url
        return (self.path.parent / url).resolve().as_uri()   # local fixture file

    def by_domain(self, url_or_domain: str) -> Source | None:
        host = urlparse(url_or_domain).netloc or url_or_domain
        host = host.lower().removeprefix("www.")
        for dom, sid in self.domain_map.items():
            if host == dom or host.endswith("." + dom):
                return self.sources.get(sid)
        return None


# ---------------------------------------------------------------- fetching
def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def canonical_url(url: str) -> str:
    p = urlparse(url)
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "fbclid", "ref"))]
    return urlunparse((p.scheme, p.netloc.lower().removeprefix("www."), p.path.rstrip("/"), "", urlencode(q), ""))


def _entry_time(entry, fallback: datetime) -> datetime:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return fallback


def _make_article(src: Source, title: str, summary: str, url: str, published: datetime, feed_id: str) -> Article:
    text = f"{title} {summary}"
    return Article(
        source_id=src.id, source_name=src.name, tier=src.tier, alignment=src.alignment,
        reliability=src.reliability, lang=src.lang, title=title.strip(), summary=summary[:1200],
        url=url, published=published, feed_id=feed_id,
        cites_intl=(not src.tier.startswith("intl")) and contains_any(text, INTL_CITE_TERMS),
        is_copy=contains_any(text, COPY_TERMS),
        hedges=count_terms(text, HEDGE_TERMS),
    )


def _google_news_source(reg: Registry, feed_src: Source, entry) -> Source:
    """Re-attribute a Google News item to the real publisher."""
    if feed_src.force_source:
        return feed_src
    src_info = entry.get("source") or {}
    href, title = src_info.get("href", ""), src_info.get("title", "") or "Unknown"
    known = reg.by_domain(href) if href else None
    if known:
        return known
    host = (urlparse(href).netloc or title).lower().removeprefix("www.")
    return Source(id=f"web:{host}", name=title, type="web", lang=feed_src.lang, tier="local",
                  alignment="unknown", reliability=reg.default_reliability)


def fetch_source(reg: Registry, src: Source, now: datetime) -> list[Article]:
    url = reg.resolve_url(src.url)
    data = _get(url)
    out: list[Article] = []
    if src.type == "html":
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(data, "html.parser")
        seen = set()
        for a in soup.select(src.selector or "a"):
            title, href = a.get_text(" ", strip=True), a.get("href")
            if not href or len(title) < 15 or href in seen:
                continue
            seen.add(href)
            out.append(_make_article(src, title, "", urljoin(src.url, href), now, src.id))
        return out

    feed = feedparser.parse(data)
    for e in feed.entries:
        title = strip_html(e.get("title", ""))
        summary = strip_html(e.get("summary", "") or e.get("description", ""))
        link = e.get("link", "")
        item_src = src
        if src.type == "google_news":
            item_src = _google_news_source(reg, src, e)
            suffix = f" - {(e.get('source') or {}).get('title', '')}"
            if suffix.strip(" -") and title.endswith(suffix):
                title = title[: -len(suffix)]
            if summary.startswith(title[:30]):
                summary = ""          # GN summaries just repeat the headline
        if not title:
            continue
        out.append(_make_article(item_src, title, summary, link, _entry_time(e, now), src.id))
    return out


def collect(reg: Registry, category: str, hours: int = 24, now: datetime | None = None,
            workers: int = 12) -> tuple[list[Article], dict[str, str]]:
    """Fetch every source for a category. Returns (articles, per-source status)."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    sources = reg.for_category(category)
    status: dict[str, str] = {}

    def run(src: Source):
        try:
            items = fetch_source(reg, src, now)
            status[src.id] = f"ok ({len(items)})"
            return src, items
        except Exception as exc:  # network / parse errors must not kill the daily run
            status[src.id] = f"error: {type(exc).__name__}: {exc}"[:200]
            log.warning("source %s failed: %s", src.id, exc)
            return src, []

    articles: list[Article] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for src, items in ex.map(run, sources):
            kw = KEYWORD_FILTERS.get(src.filter or "")
            for a in items:
                if not (since <= a.published <= now + timedelta(hours=1)):
                    continue
                if kw and not contains_any(f"{a.title} {a.summary}", kw):
                    continue
                text = f"{a.title} {a.summary}"
                if category == "news" and "sports" in src.categories and (
                        contains_any(a.title, SPORTS_STRONG) or "/sport" in a.url):
                    continue                      # mixed outlet: sports items go to the sports agent
                if category == "sports":
                    if contains_any(a.title, OTHER_SPORTS):
                        continue                  # football focus
                    if "news" in src.categories and not contains_any(text, KEYWORD_FILTERS["football"]):
                        continue                  # mixed outlet: keep football items only
                articles.append(a)
    return exact_dedupe(articles), status


def exact_dedupe(articles: list[Article]) -> list[Article]:
    """Drop the same URL, or the same outlet publishing the same headline twice."""
    seen: set[str] = set()
    out = []
    for a in sorted(articles, key=lambda a: a.published):
        keys = {canonical_url(a.url), hashlib.md5(f"{a.source_id}|{normalize(a.title)}".encode()).hexdigest()}
        if keys & seen:
            continue
        seen |= keys
        out.append(a)
    return out
