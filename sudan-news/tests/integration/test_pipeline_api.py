"""End-to-end: fixture feeds -> Postgres -> edition -> API responses (spec §13 integration layer)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

FIX = Path(__file__).resolve().parent.parent / "fixtures"
NOW = datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc)      # 06:00 Khartoum, edition 2026-12-11


def _seed(eng, tmp_path, extra=None):
    from pipeline.run import seed_sources
    data = yaml.safe_load((FIX / "sources.test.yaml").read_text(encoding="utf-8"))
    for s in data["sources"] + (extra or []):
        s["feed_url"] = str(FIX / s["feed_url"])
    if extra:
        data["sources"] += extra
    p = tmp_path / "sources.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return seed_sources(eng, p)


@pytest.fixture(scope="module")
def pipeline_run(db_url, tmp_path_factory):
    from pipeline.db import engine
    from pipeline.run import run_pipeline
    eng = engine(db_url)
    _seed(eng, tmp_path_factory.mktemp("seed"))
    summary = run_pipeline(eng, "daily", NOW, use_llm=False, fetch_pages=False)
    return eng, summary


def _story(eng, like):
    with eng.connect() as c:
        return c.execute(text("SELECT * FROM stories WHERE headline_ar LIKE :l"), {"l": like}).mappings().one()


def test_collection_filters_and_failures(pipeline_run):
    eng, summary = pipeline_run
    with eng.connect() as c:
        titles = [r[0] for r in c.execute(text("SELECT title FROM articles"))]
        failed = c.execute(text("SELECT s.name, r.error FROM pipeline_runs r JOIN sources s ON s.id = r.source_id "
                                "WHERE r.status = 'error'")).all()
    assert summary["articles"] == 7
    assert not any("فرنسا" in t for t in titles)            # keyword filter on international feed
    assert not any("خارج النافذة" in t for t in titles)     # 36 h window
    assert not any(t == "خبر قصير" for t in titles)         # body < 200 chars
    assert [f[0] for f in failed] == ["مصدر معطل"]           # failure isolated + logged


def test_convoy_story_dedup_and_syndication(pipeline_run):
    eng, _ = pipeline_run
    s = _story(eng, "%الفاشر%")
    assert s["source_count"] == 4
    assert s["independent_source_count"] == 3                # Alrakoba republished Sudan Tribune's text
    assert s["credibility_label"] == "well_corroborated"
    assert float(s["credibility_score"]) == pytest.approx(91.67, abs=0.01)   # (18.75+20+10+10+10)/75
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM stories")).scalar() == 3
        assert c.execute(text("SELECT count(*) FROM story_scores WHERE story_id = :s"), {"s": s["id"]}).scalar() == 5


def test_single_source_rumour_capped(pipeline_run):
    eng, _ = pipeline_run
    s = _story(eng, "%وزير المالية%")
    assert s["independent_source_count"] == 1
    assert float(s["credibility_score"]) == 59 and s["credibility_label"] == "unverified"
    assert s["category"] == "politics"                       # "صحة الأنباء" must not read as health


def test_edition_ranked(pipeline_run):
    eng, summary = pipeline_run
    with eng.connect() as c:
        ids = c.execute(text("SELECT story_ids FROM editions WHERE edition_date = '2026-12-11'")).scalar_one()
    assert summary["edition_size"] == 3 and ids[0] == _story(eng, "%الفاشر%")["id"]


def test_api_contract_shapes(pipeline_run):
    from fastapi.testclient import TestClient

    from api.app.main import app
    client = TestClient(app)
    ed = client.get("/v1/editions/2026-12-11")
    assert ed.status_code == 200 and ed.headers["cache-control"].startswith("public")
    first = ed.json()["stories"][0]
    assert first["rank"] == 1 and first["sources"] == {"total": 4, "independent": 3}
    assert first["credibility"]["label"] == "well_corroborated"

    d = client.get(f"/v1/stories/{first['id']}").json()
    assert len(d["sources"]["items"]) == 4 and d["first_source"]["name"] == "سودان تربيون"
    assert {b["criterion"] for b in d["credibility"]["breakdown"]} == {"corroboration", "source_reliability", "time",
                                                                       "attribution", "language"}
    assert all(b["reason"] for b in d["credibility"]["breakdown"])

    rumour = next(s for s in ed.json()["stories"] if s["sources"]["independent"] == 1)
    assert client.get(f"/v1/stories/{rumour['id']}").json()["credibility"]["capped"] is True

    page1 = client.get("/v1/stories", params={"limit": 2}).json()
    page2 = client.get("/v1/stories", params={"limit": 2, "cursor": page1["next_cursor"]}).json()
    assert len(page1["items"]) == 2 and len(page2["items"]) == 1 and page2["next_cursor"] is None
    assert len(client.get("/v1/stories", params={"min_score": 80}).json()["items"]) == 2

    nf = client.get("/v1/stories/999999")
    assert nf.status_code == 404 and nf.headers["content-type"] == "application/problem+json"
    assert client.get("/v1/stories", params={"limit": 99}).status_code == 400
    assert client.get("/v1/editions/2020-01-01").status_code == 404
    assert client.get("/readyz").status_code == 200


def test_rerun_is_idempotent_and_refresh_joins_story(pipeline_run, tmp_path):
    from pipeline.run import run_pipeline
    eng, _ = pipeline_run
    again = run_pipeline(eng, "refresh", NOW, use_llm=False, fetch_pages=False)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM articles")).scalar() == 7
    assert again["stories_touched"] == 0
    # FR-15: a new source reporting the convoy joins the existing story and its score is recomputed
    _seed(eng, tmp_path, extra=[{"name": "بي بي سي عربي", "domain": "bbc.com", "method": "rss",
                                 "feed_url": "feeds/bbc_refresh.xml", "tier": "A"}])
    later = NOW.replace(hour=7)
    run_pipeline(eng, "refresh", later, use_llm=False, fetch_pages=False)
    s = _story(eng, "%الفاشر%")
    assert s["source_count"] == 5 and s["independent_source_count"] == 4
    assert float(s["credibility_score"]) == 100.0 and s["score_updated_at"] == later
