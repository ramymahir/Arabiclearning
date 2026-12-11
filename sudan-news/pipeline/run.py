"""Worker entry point.

  python -m pipeline.run init-db                 apply db/schema.sql
  python -m pipeline.run seed-sources [file]     upsert sources from pipeline/sources.yaml
  python -m pipeline.run run [--type daily|refresh|backfill] [--now ISO] [--no-llm] [--no-fetch]
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml
from sqlalchemy import Engine, text

from .db import engine, init_db
from .llm import LLM
from .steps.cluster import cluster_new
from .steps.collect import collect_all
from .steps.enrich import enrich_stories
from .steps.publish import publish_edition
from .steps.score import score_story

log = logging.getLogger("pipeline")
DEFAULT_SOURCES = Path(__file__).resolve().parent / "sources.yaml"


def seed_sources(eng: Engine, path: Path = DEFAULT_SOURCES) -> int:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    n = 0
    with eng.begin() as c:
        for s in data["sources"]:
            row = {"name": s["name"], "domain": s.get("domain"), "type": s.get("type", "website"),
                   "method": s["method"], "feed_url": s.get("feed_url"),
                   "selectors": json.dumps(s.get("selectors", {}), ensure_ascii=False),
                   "language": s.get("language", "ar"), "tier": s.get("tier", "B"),
                   "is_official": s.get("is_official", False), "active": s.get("active", True)}
            existing = c.execute(text("SELECT id FROM sources WHERE name = :name"), row).scalar()
            if existing:
                c.execute(text("""UPDATE sources SET domain=:domain, type=CAST(:type AS source_type), method=:method,
                                  feed_url=:feed_url, selectors=CAST(:selectors AS jsonb), language=:language,
                                  tier=CAST(:tier AS source_tier), is_official=:is_official, active=:active
                                  WHERE id=:id"""), {**row, "id": existing})
            else:
                c.execute(text("""INSERT INTO sources (name, domain, type, method, feed_url, selectors, language, tier, is_official, active)
                                  VALUES (:name, :domain, CAST(:type AS source_type), :method, :feed_url, CAST(:selectors AS jsonb),
                                          :language, CAST(:tier AS source_tier), :is_official, :active)"""), row)
            n += 1
    return n


def run_pipeline(eng: Engine, run_type: str = "daily", now: datetime | None = None,
                 use_llm: bool | None = None, fetch_pages: bool = True) -> dict:
    now = now or datetime.now(timezone.utc)
    t0 = time.monotonic()
    llm = LLM(engine=eng, enabled=use_llm, run_type=run_type)
    articles = collect_all(eng, now, run_type, fetch_pages=fetch_pages)
    touched = cluster_new(eng, articles)
    enriched = enrich_stories(eng, touched, llm)
    for sid, enr in enriched.items():
        score_story(eng, sid, enr, llm, now)
    day, ids = publish_edition(eng, now)
    summary = {"run_type": run_type, "articles": len(articles), "stories_touched": len(touched),
               "edition": day, "edition_size": len(ids), "llm_calls": llm.calls,
               "llm_cost_usd": round(llm.spent_usd, 4), "seconds": round(time.monotonic() - t0, 1)}
    with eng.begin() as c:
        c.execute(text("INSERT INTO pipeline_runs (run_type, step, started_at, finished_at, status, items, cost_usd) "
                       "VALUES (:rt, 'run', :st, now(), 'ok', :n, :cost)"),
                  {"rt": run_type, "st": now, "n": len(ids), "cost": summary["llm_cost_usd"]})
    log.info("run complete: %s", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    s = sub.add_parser("seed-sources")
    s.add_argument("file", nargs="?", default=str(DEFAULT_SOURCES))
    r = sub.add_parser("run")
    r.add_argument("--type", default="daily", choices=["daily", "refresh", "backfill"])
    r.add_argument("--now")
    r.add_argument("--no-llm", action="store_true")
    r.add_argument("--no-fetch", action="store_true", help="do not fetch article pages (feed text only)")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    eng = engine()
    if a.cmd == "init-db":
        init_db()
    elif a.cmd == "seed-sources":
        print(f"{seed_sources(eng, Path(a.file))} sources upserted")
    else:
        now = datetime.fromisoformat(a.now) if a.now else None
        print(json.dumps(run_pipeline(eng, a.type, now, False if a.no_llm else None, not a.no_fetch), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
