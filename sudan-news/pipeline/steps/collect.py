"""Run every active source (concurrency 8), extract + normalize, log one pipeline_runs row per
source. One failing source never blocks the edition (NFR-03)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import Engine, text

from ..collectors.base import RawItem
from ..collectors.html import collect_html
from ..collectors.rss import collect_rss
from .extract import extract
from .normalize import contains_any

log = logging.getLogger(__name__)
CONCURRENCY = 8

SUDAN_KEYWORDS = ["السودان", "سوداني", "سودانيه", "الخرطوم", "ام درمان", "دارفور", "الفاشر", "كردفان",
                  "بورتسودان", "الدعم السريع", "البرهان", "حميدتي", "Sudan", "Sudanese", "Khartoum",
                  "Darfur", "El Fasher", "Kordofan", "Port Sudan", "RSF", "Burhan", "Hemedti"]


def active_sources(eng: Engine) -> list[dict]:
    with eng.connect() as c:
        rows = c.execute(text("SELECT id, name, domain, type, method, feed_url, selectors, language, tier, is_official "
                              "FROM sources WHERE active AND type = 'website' ORDER BY id")).mappings().all()
    return [dict(r) for r in rows]


def _collect_one(source: dict) -> list[RawItem]:
    if source["method"] == "rss":
        return collect_rss(source)
    if source["method"] == "html":
        return collect_html(source)
    raise NotImplementedError(f"method {source['method']} (playwright/api arrive with FR-03 fallback / v2)")


def collect_all(eng: Engine, now: datetime, run_type: str, fetch_pages: bool = True) -> list[dict]:
    sources = active_sources(eng)

    def run(source: dict) -> tuple[dict, list[dict], str | None, datetime]:
        started = datetime.now(now.tzinfo)
        try:
            raw = _collect_one(source)
            sel = source.get("selectors") or {}
            if sel.get("keyword_filter") == "sudan":
                raw = [r for r in raw if contains_any(f"{r.title} {r.body} {r.url}", SUDAN_KEYWORDS)]
            rows = [a for a in (extract(r, now, fetch_pages) for r in raw) if a]
            return source, rows, None, started
        except Exception as e:   # isolate failures per source
            log.warning("source %s failed: %s", source["name"], e)
            return source, [], f"{type(e).__name__}: {e}"[:500], started

    articles: list[dict] = []
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
        results = list(ex.map(run, sources))
    with eng.begin() as c:
        for source, rows, err, started in results:
            c.execute(text("INSERT INTO pipeline_runs (run_type, step, source_id, started_at, finished_at, status, items, error) "
                           "VALUES (:rt, 'collect', :sid, :st, now(), :status, :n, :err)"),
                      {"rt": run_type, "sid": source["id"], "st": started, "status": "error" if err else "ok",
                       "n": len(rows), "err": err})
            for r in rows:
                r["source_name"], r["tier"] = source["name"], source["tier"]
            articles.extend(rows)
    return articles
